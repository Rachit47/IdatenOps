"""Customer portal service enforcing self-only isolation and shared domain reuse."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Protocol
from uuid import uuid4

from idatenops.audit.audit_service import AuditService
from idatenops.auth.auth_models import IdentityType
from idatenops.customer_portal.customer_portal_models import (
    CustomerDocumentView,
    CustomerEnquiryRequest,
    CustomerPreferencesUpdate,
    CustomerProfileView,
    DocumentVerificationStatus,
    NotificationView,
    SupportConversationView,
    SupportMessageView,
)
from idatenops.infrastructure.errors import (
    AuthorizationError,
    NotFoundError,
    ValidationAppError,
)
from idatenops.inventory.inventory_models import InventorySearchParams, PublicVehicleListing
from idatenops.inventory.inventory_service import InventoryService
from idatenops.leads.crm_models import LeadCreate, LeadRecordView
from idatenops.leads.crm_service import CRMService
from idatenops.tenancy.tenant_context import TenantContext

ALLOWED_DOC_EXTENSIONS = frozenset({".pdf", ".png", ".jpg", ".jpeg"})
ALLOWED_DOC_MIMES = frozenset({"application/pdf", "image/png", "image/jpeg"})
MAX_CUSTOMER_DOC_BYTES = 10 * 1024 * 1024
MAX_COMPARE_VEHICLES = 4


class CustomerPortalRepository(Protocol):
    def get_profile(self, *, tenant_id: int, user_id: int) -> CustomerProfileView | None: ...
    def update_preferences(
        self, *, tenant_id: int, prospect_id: int, updates: CustomerPreferencesUpdate
    ) -> CustomerProfileView: ...
    def save_vehicle(self, *, tenant_id: int, user_id: int, listing_id: int) -> None: ...
    def remove_saved_vehicle(self, *, tenant_id: int, user_id: int, listing_id: int) -> None: ...
    def list_saved_vehicle_ids(self, *, tenant_id: int, user_id: int) -> list[int]: ...
    def list_customer_enquiries(self, *, tenant_id: int, prospect_id: int) -> list[dict]: ...
    def store_document_metadata(
        self,
        *,
        tenant_id: int,
        user_id: int,
        prospect_id: int,
        document_type: str,
        original_filename: str,
        storage_key: str,
        mime_type: str,
        size_bytes: int,
        content_sha256: str,
    ) -> CustomerDocumentView: ...
    def list_documents(self, *, tenant_id: int, user_id: int) -> list[CustomerDocumentView]: ...
    def list_notifications(self, *, tenant_id: int, user_id: int) -> list[NotificationView]: ...
    def mark_notification_read(self, *, tenant_id: int, user_id: int, notification_id: int) -> bool: ...
    def create_support_conversation(
        self, *, tenant_id: int, customer_user_id: int, subject: str, body: str
    ) -> tuple[SupportConversationView, SupportMessageView]: ...
    def get_support_conversation(
        self, *, tenant_id: int, conversation_id: int
    ) -> SupportConversationView | None: ...
    def add_support_message(
        self, *, tenant_id: int, conversation_id: int, sender_type: str, sender_id: str, body: str
    ) -> SupportMessageView: ...
    def escalate_conversation(self, *, tenant_id: int, conversation_id: int) -> SupportConversationView: ...


def validate_customer_upload(
    *,
    filename: str,
    mime_type: str,
    content: bytes,
    max_bytes: int = MAX_CUSTOMER_DOC_BYTES,
) -> tuple[str, str, str]:
    """Validate file safety and return (safe_basename, storage_key, sha256)."""
    if not filename or not filename.strip():
        raise ValidationAppError("Filename is required.")
    if (
        Path(filename).name != filename
        or "/" in filename
        or "\\" in filename
        or ".." in filename
    ):
        raise ValidationAppError("Invalid filename; path segments are not allowed.")
    suffix = Path(filename).suffix.lower()
    if suffix not in ALLOWED_DOC_EXTENSIONS:
        raise ValidationAppError(f"Unsupported file type '{suffix}'. Allowed: PDF, PNG, JPG.")
    normalized_mime = mime_type.strip().lower()
    if normalized_mime not in ALLOWED_DOC_MIMES:
        raise ValidationAppError(f"Unsupported MIME type '{normalized_mime}'.")
    if not content:
        raise ValidationAppError("Uploaded file is empty.")
    if len(content) > max_bytes:
        raise ValidationAppError(f"File exceeds maximum allowed size ({max_bytes} bytes).")

    # Verify magic bytes match extension and declared MIME type.
    if suffix == ".pdf":
        if normalized_mime != "application/pdf" or not content.startswith(b"%PDF-"):
            raise ValidationAppError("Uploaded PDF content does not match its declared type.")
    elif suffix == ".png":
        if normalized_mime != "image/png" or not content.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValidationAppError("Uploaded PNG content does not match its declared type.")
    elif suffix in {".jpg", ".jpeg"}:
        if normalized_mime != "image/jpeg" or not content.startswith(b"\xff\xd8\xff"):
            raise ValidationAppError("Uploaded JPEG content does not match its declared type.")

    digest = hashlib.sha256(content).hexdigest()
    storage_key = f"customer_docs/{uuid4().hex}{suffix}"
    return filename.strip(), storage_key, digest


def _require_customer(ctx: TenantContext) -> int:
    if ctx.actor.identity_type is not IdentityType.CUSTOMER or ctx.actor.linked_prospect_id is None:
        raise AuthorizationError("Customer portal requires an authenticated linked customer.")
    return ctx.actor.linked_prospect_id


class CustomerPortalService:
    """Customer-safe facade over the same inventory, CRM, and comms domain services."""

    def __init__(
        self,
        repo: CustomerPortalRepository,
        *,
        inventory_service: InventoryService,
        crm_service: CRMService,
        audit_service: AuditService | None = None,
    ) -> None:
        self._repo = repo
        self._inventory = inventory_service
        self._crm = crm_service
        self._audit = audit_service

    def get_profile(self, ctx: TenantContext) -> CustomerProfileView:
        _require_customer(ctx)
        profile = self._repo.get_profile(tenant_id=ctx.tenant_id, user_id=ctx.actor.user_id)
        if profile is None:
            raise NotFoundError("Customer profile not found.")
        ctx.assert_customer_self(profile.user_id, profile.prospect_id)
        return profile

    def update_preferences(
        self, ctx: TenantContext, updates: CustomerPreferencesUpdate
    ) -> CustomerProfileView:
        prospect_id = _require_customer(ctx)
        profile = self._repo.update_preferences(
            tenant_id=ctx.tenant_id, prospect_id=prospect_id, updates=updates
        )
        if self._audit:
            self._audit.record(
                ctx=ctx,
                action_name="customer_preferences_updated",
                target_type="prospect",
                target_id=prospect_id,
                after_state=updates.model_dump(exclude_none=True),
            )
        return profile

    def browse_vehicles(
        self, ctx: TenantContext, params: InventorySearchParams
    ) -> tuple[list[PublicVehicleListing], int]:
        """Browse ONLY published available vehicles (same InventoryService)."""
        _require_customer(ctx)
        return self._inventory.search_public(tenant_id=ctx.tenant_id, params=params)

    def _load_public_catalog_index(
        self, tenant_id: int, *, max_pages: int = 10
    ) -> dict[int, PublicVehicleListing]:
        by_id: dict[int, PublicVehicleListing] = {}
        page = 1
        while page <= max_pages:
            items, total = self._inventory.search_public(
                tenant_id=tenant_id,
                params=InventorySearchParams(page=page, page_size=100),
            )
            for item in items:
                by_id[item.listing_id] = item
            if not items or len(by_id) >= total:
                break
            page += 1
        return by_id

    def save_vehicle(self, ctx: TenantContext, *, listing_id: int) -> None:
        _require_customer(ctx)
        by_id = self._load_public_catalog_index(ctx.tenant_id)
        if listing_id not in by_id:
            raise NotFoundError("Vehicle is not available for saving.")
        self._repo.save_vehicle(tenant_id=ctx.tenant_id, user_id=ctx.actor.user_id, listing_id=listing_id)

    def compare_vehicles(
        self, ctx: TenantContext, *, listing_ids: list[int]
    ) -> list[PublicVehicleListing]:
        _require_customer(ctx)
        unique_ids = list(dict.fromkeys(listing_ids))
        if not 2 <= len(unique_ids) <= MAX_COMPARE_VEHICLES:
            raise ValidationAppError(f"Select between 2 and {MAX_COMPARE_VEHICLES} vehicles to compare.")
        by_id = self._load_public_catalog_index(ctx.tenant_id)
        return [by_id[lid] for lid in unique_ids if lid in by_id]

    def submit_enquiry(
        self, ctx: TenantContext, req: CustomerEnquiryRequest
    ) -> LeadRecordView:
        """Create a real CRM lead using the shared CRMService (zero duplicate DB)."""
        prospect_id = _require_customer(ctx)
        lead = self._crm.create_lead(
            ctx,
            LeadCreate(
                prospect_id=prospect_id,
                location_id=req.location_id,
                lead_source="customer_portal",
                primary_listing_id=req.listing_id,
            ),
            allow_duplicate=True,
        )
        return lead

    def list_my_enquiries(self, ctx: TenantContext) -> list[dict]:
        """Return customer-safe enquiry summaries (never internal notes/scores/traces)."""
        prospect_id = _require_customer(ctx)
        rows = self._repo.list_customer_enquiries(tenant_id=ctx.tenant_id, prospect_id=prospect_id)
        allowed_keys = {"lead_id", "lead_code", "stage", "primary_listing_id", "created_at_utc"}
        return [{k: v for k, v in row.items() if k in allowed_keys} for row in rows]

    def upload_document(
        self,
        ctx: TenantContext,
        *,
        document_type: str,
        filename: str,
        mime_type: str,
        content: bytes,
    ) -> CustomerDocumentView:
        prospect_id = _require_customer(ctx)
        safe_name, storage_key, sha256 = validate_customer_upload(
            filename=filename, mime_type=mime_type, content=content
        )
        doc = self._repo.store_document_metadata(
            tenant_id=ctx.tenant_id,
            user_id=ctx.actor.user_id,
            prospect_id=prospect_id,
            document_type=document_type.strip(),
            original_filename=safe_name,
            storage_key=storage_key,
            mime_type=mime_type.strip().lower(),
            size_bytes=len(content),
            content_sha256=sha256,
        )
        if self._audit:
            self._audit.record(
                ctx=ctx,
                action_name="customer_document_uploaded",
                target_type="customer_document",
                target_id=doc.document_id,
                after_state={"document_type": doc.document_type, "size_bytes": doc.size_bytes},
            )
        return doc

    def list_my_documents(self, ctx: TenantContext) -> list[CustomerDocumentView]:
        _require_customer(ctx)
        return self._repo.list_documents(tenant_id=ctx.tenant_id, user_id=ctx.actor.user_id)

    def list_my_notifications(self, ctx: TenantContext) -> list[NotificationView]:
        _require_customer(ctx)
        return self._repo.list_notifications(tenant_id=ctx.tenant_id, user_id=ctx.actor.user_id)

    def start_support_conversation(
        self, ctx: TenantContext, *, subject: str, body: str
    ) -> tuple[SupportConversationView, SupportMessageView]:
        _require_customer(ctx)
        return self._repo.create_support_conversation(
            tenant_id=ctx.tenant_id,
            customer_user_id=ctx.actor.user_id,
            subject=subject.strip(),
            body=body.strip(),
        )

    def reply_to_conversation(
        self, ctx: TenantContext, *, conversation_id: int, body: str
    ) -> SupportMessageView:
        _require_customer(ctx)
        conv = self._repo.get_support_conversation(
            tenant_id=ctx.tenant_id, conversation_id=conversation_id
        )
        if conv is None:
            raise NotFoundError("Support conversation not found.")
        ctx.assert_customer_self(conv.customer_user_id)
        return self._repo.add_support_message(
            tenant_id=ctx.tenant_id,
            conversation_id=conversation_id,
            sender_type="customer",
            sender_id=str(ctx.actor.user_id),
            body=body.strip(),
        )

    def escalate_support(
        self, ctx: TenantContext, *, conversation_id: int
    ) -> SupportConversationView:
        _require_customer(ctx)
        conv = self._repo.get_support_conversation(
            tenant_id=ctx.tenant_id, conversation_id=conversation_id
        )
        if conv is None:
            raise NotFoundError("Support conversation not found.")
        ctx.assert_customer_self(conv.customer_user_id)
        return self._repo.escalate_conversation(
            tenant_id=ctx.tenant_id, conversation_id=conversation_id
        )
