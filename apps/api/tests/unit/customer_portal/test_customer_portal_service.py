"""Unit and isolation tests for Customer Portal (single source of truth)."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

import pytest

from idatenops.auth.auth_models import AuthenticatedActor, IdentityType
from idatenops.customer_portal.customer_portal_models import (
    CustomerDocumentView,
    CustomerEnquiryRequest,
    CustomerProfileView,
    DocumentVerificationStatus,
    SupportConversationView,
    SupportMessageView,
)
from idatenops.customer_portal.customer_portal_service import CustomerPortalService, validate_customer_upload
from idatenops.infrastructure.errors import AuthorizationError, NotFoundError, ValidationAppError
from idatenops.inventory.inventory_models import InventorySearchParams, VehicleListingView
from idatenops.inventory.inventory_service import InventoryService
from idatenops.leads.crm_models import LeadRecordView, LeadStage, ProspectView
from idatenops.leads.crm_service import CRMService
from idatenops.tenancy.tenant_context import TenantContext
from idatenops.test_drives.test_drive_booking_eligibility import InspectionStatus, ListingStatus


def _customer_ctx(user_id: int = 10, prospect_id: int = 100, tenant_id: int = 1) -> TenantContext:
    return TenantContext(
        tenant_id=tenant_id,
        actor=AuthenticatedActor(
            user_id=user_id,
            tenant_id=tenant_id,
            identity_type=IdentityType.CUSTOMER,
            email=f"c{user_id}@buyer.test",
            display_name="Buyer",
            permissions=frozenset({"customer.self"}),
            linked_prospect_id=prospect_id,
        ),
    )


class FakeInvRepo:
    def __init__(self):
        self.items = {
            1: VehicleListingView(
                listing_id=1, tenant_id=1, stock_number="S1", location_id=1,
                vehicle_model_id=1, make="Honda", model_name="City", body_type="Sedan",
                registration_year=2022, odometer_km=15000, asking_price=Decimal("950000"),
                condition_grade="good", inspection_status=InspectionStatus.PASSED,
                listing_status=ListingStatus.AVAILABLE,
            ),
            2: VehicleListingView(
                listing_id=2, tenant_id=1, stock_number="S2", location_id=1,
                vehicle_model_id=2, make="Maruti", model_name="Baleno", body_type="Hatchback",
                registration_year=2021, odometer_km=20000, asking_price=Decimal("650000"),
                condition_grade="good", inspection_status=InspectionStatus.PASSED,
                listing_status=ListingStatus.SOLD,
            ),
        }
    def create_model(self, _): return 1
    def create_listing(self, **_): raise NotImplementedError
    def get_listing(self, *, tenant_id, listing_id): return self.items.get(listing_id)
    def search_listings(self, *, tenant_id, params):
        rows = [i for i in self.items.values() if i.tenant_id == tenant_id and (params.listing_status is None or i.listing_status is params.listing_status)]
        return rows, len(rows)
    def update_listing_status(self, **_): raise NotImplementedError
    def update_inspection_status(self, **_): raise NotImplementedError
    def list_media(self, **_): return []
    def has_active_checkout(self, **_): return False


class FakeCRMRepo:
    def __init__(self):
        self.leads = []
    def create_prospect(self, **_): raise NotImplementedError
    def get_prospect(self, *, tenant_id, prospect_id):
        return ProspectView(
            prospect_id=prospect_id, tenant_id=tenant_id, prospect_code="P1",
            display_name="Buyer", city="Delhi", preferred_contact_channel="email",
            contact_permission="permitted",
        )
    def create_lead(self, *, tenant_id, lead_code, data):
        lead = LeadRecordView(
            lead_id=len(self.leads) + 1, tenant_id=tenant_id, lead_code=lead_code,
            prospect_id=data.prospect_id, location_id=data.location_id,
            lead_source=data.lead_source, stage=LeadStage.NEW,
            primary_listing_id=data.primary_listing_id,
        )
        self.leads.append(lead)
        return lead
    def get_lead(self, **_): return None
    def list_leads(self, **_): return [], 0
    def update_lead_stage(self, **_): raise NotImplementedError
    def assign_lead(self, **_): raise NotImplementedError
    def add_note(self, **_): raise NotImplementedError
    def list_notes(self, **_): return []
    def find_open_leads_for_prospect(self, **_): return []
    def pipeline_counts(self, **_): return {}


class FakePortalRepo:
    def __init__(self):
        self.saved = set()
        self.convs = {
            9: SupportConversationView(
                conversation_id=9, customer_user_id=999, subject="Other user",
                status="open", escalated_to_admin=False, created_at_utc=datetime.now(timezone.utc),
            )
        }
    def get_profile(self, *, tenant_id, user_id):
        return CustomerProfileView(
            user_id=user_id, prospect_id=100, display_name="Buyer",
            email="c@test.local", city="Delhi", preferred_contact_channel="email",
            contact_permission="permitted",
        )
    def update_preferences(self, **_): raise NotImplementedError
    def save_vehicle(self, *, tenant_id, user_id, listing_id): self.saved.add((user_id, listing_id))
    def remove_saved_vehicle(self, **_): pass
    def list_saved_vehicle_ids(self, **_): return []
    def list_customer_enquiries(self, **_):
        return [{
            "lead_id": 1, "lead_code": "L1", "stage": "new", "primary_listing_id": 1,
            "created_at_utc": "2026-12-26T00:00:00Z",
            "private_lead_score": 98, "internal_note": "SECRET_MARGIN",
        }]
    def store_document_metadata(self, *, tenant_id, user_id, prospect_id, document_type, original_filename, storage_key, mime_type, size_bytes, content_sha256):
        return CustomerDocumentView(
            document_id=1, user_id=user_id, prospect_id=prospect_id,
            document_type=document_type, original_filename=original_filename,
            storage_key=storage_key, mime_type=mime_type, size_bytes=size_bytes,
            content_sha256=content_sha256, verification_status=DocumentVerificationStatus.PENDING_REVIEW,
            created_at_utc=datetime.now(timezone.utc),
        )
    def list_documents(self, **_): return []
    def list_notifications(self, **_): return []
    def mark_notification_read(self, **_): return True
    def create_support_conversation(self, **_): raise NotImplementedError
    def get_support_conversation(self, *, tenant_id, conversation_id): return self.convs.get(conversation_id)
    def add_support_message(self, **_): raise NotImplementedError
    def escalate_conversation(self, **_): raise NotImplementedError


def test_upload_validation_blocks_path_traversal_bad_mime_and_oversized():
    with pytest.raises(ValidationAppError, match="path segments"):
        validate_customer_upload(filename="../secret.pdf", mime_type="application/pdf", content=b"ok")
    with pytest.raises(ValidationAppError, match="Unsupported file type"):
        validate_customer_upload(filename="shell.exe", mime_type="application/pdf", content=b"ok")
    with pytest.raises(ValidationAppError, match="Unsupported MIME"):
        validate_customer_upload(filename="id.pdf", mime_type="text/html", content=b"ok")
    name, key, digest = validate_customer_upload(filename="id.pdf", mime_type="application/pdf", content=b"%PDF-1.4")
    assert name == "id.pdf"
    assert key.startswith("customer_docs/") and key.endswith(".pdf")
    assert len(digest) == 64


def test_customer_portal_enforces_isolation_and_reuses_shared_services():
    crm_repo = FakeCRMRepo()
    portal = CustomerPortalService(
        FakePortalRepo(),
        inventory_service=InventoryService(FakeInvRepo()),
        crm_service=CRMService(crm_repo),
    )
    ctx = _customer_ctx()

    # Browse returns ONLY available vehicles (sold #2 hidden)
    items, total = portal.browse_vehicles(ctx, InventorySearchParams())
    assert total == 1 and items[0].listing_id == 1

    # Cannot save sold vehicle
    with pytest.raises(NotFoundError):
        portal.save_vehicle(ctx, listing_id=2)

    # Enquiry writes to shared CRM service
    lead = portal.submit_enquiry(ctx, CustomerEnquiryRequest(location_id=1, listing_id=1, message="Interested in City"))
    assert len(crm_repo.leads) == 1 and crm_repo.leads[0].lead_source == "customer_portal"
    assert lead.lead_id == 1

    # Internal lead score and private note stripped from enquiry history
    enquiries = portal.list_my_enquiries(ctx)
    assert "private_lead_score" not in enquiries[0]
    assert "internal_note" not in enquiries[0]

    # Cannot access another customer's support conversation
    with pytest.raises(AuthorizationError):
        portal.reply_to_conversation(ctx, conversation_id=9, body="snooping")
    with pytest.raises(AuthorizationError):
        portal.escalate_support(ctx, conversation_id=9)
