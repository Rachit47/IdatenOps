"""Versioned /api/v1 routes for customer portal, communications, policies, memory, and audit."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from idatenops.agent.savitar_memory_repository import MySQLSavitarMemoryRepository
from idatenops.agent.savitar_memory_store import (
    MemoryEntryView,
    MemoryScope,
    SavitarMemoryStore,
)
from idatenops.audit.audit_service import (
    AuditRecordView,
    AuditService,
    MySQLAuditRepository,
)
from idatenops.communications.communication_models import (
    DeliveryRecord,
    DispatchMessageRequest,
)
from idatenops.communications.communication_providers import (
    build_default_channel_providers,
)
from idatenops.communications.communication_repository import MySQLCommunicationRepository
from idatenops.communications.communication_service import CommunicationService
from idatenops.customer_portal.customer_portal_models import (
    CustomerEnquiryRequest,
    CustomerPreferencesUpdate,
    CustomerProfileView,
    NotificationView,
    SupportConversationView,
    SupportMessageView,
)
from idatenops.customer_portal.customer_portal_repository import MySQLCustomerPortalRepository
from idatenops.customer_portal.customer_portal_service import CustomerPortalService
from idatenops.infrastructure.database import get_db_session
from idatenops.inventory.inventory_models import (
    InventorySearchParams,
    PublicVehicleListing,
)
from idatenops.inventory.inventory_repository import MySQLInventoryRepository
from idatenops.inventory.inventory_service import InventoryService
from idatenops.knowledge.policy_lifecycle_repository import MySQLPolicyLifecycleRepository
from idatenops.knowledge.policy_lifecycle_service import (
    IngestionJobView,
    PolicyAudience,
    PolicyLifecycleService,
    PolicyStatus,
    PolicyVersionView,
)
from idatenops.leads.crm_models import LeadRecordView
from idatenops.leads.crm_repository import MySQLCRMRepository
from idatenops.leads.crm_service import CRMService
from idatenops.tenancy.tenant_context import TenantContext
from idatenops.tenancy.tenant_dependencies import (
    require_customer_context,
    require_permission,
)

router = APIRouter(prefix="/api/v1", tags=["Customer Portal, Comms, Policies & Audit (v1)"])


def get_portal_service(session: Annotated[Session, Depends(get_db_session)]) -> CustomerPortalService:
    audit = AuditService(MySQLAuditRepository(session))
    return CustomerPortalService(
        MySQLCustomerPortalRepository(session),
        inventory_service=InventoryService(MySQLInventoryRepository(session), audit_service=audit),
        crm_service=CRMService(MySQLCRMRepository(session), audit_service=audit),
        audit_service=audit,
    )


def get_comm_service(session: Annotated[Session, Depends(get_db_session)]) -> CommunicationService:
    return CommunicationService(
        MySQLCommunicationRepository(session),
        build_default_channel_providers(),
        audit_service=AuditService(MySQLAuditRepository(session)),
    )


def get_policy_lifecycle_service(session: Annotated[Session, Depends(get_db_session)]) -> PolicyLifecycleService:
    return PolicyLifecycleService(
        MySQLPolicyLifecycleRepository(session),
        audit_service=AuditService(MySQLAuditRepository(session)),
    )


def get_audit_service(session: Annotated[Session, Depends(get_db_session)]) -> AuditService:
    return AuditService(MySQLAuditRepository(session))


def get_memory_store(session: Annotated[Session, Depends(get_db_session)]) -> SavitarMemoryStore:
    return SavitarMemoryStore(MySQLSavitarMemoryRepository(session))


class CompareVehiclesRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    listing_ids: list[int] = Field(min_length=2, max_length=4)


class SupportStartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    subject: str = Field(min_length=2, max_length=200)
    body: str = Field(min_length=2, max_length=2000)


class SupportReplyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    body: str = Field(min_length=1, max_length=2000)


class OptOutRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    prospect_id: int = Field(gt=0)
    channel: str = Field(pattern="^(whatsapp_business|email|sms|in_app|all)$")
    reason: str | None = Field(default=None, max_length=200)


class PolicyStatusUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: PolicyStatus


class MemoryUpsertRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    memory_key: str = Field(min_length=1, max_length=100)
    memory_value: dict[str, Any]


# --- Customer Portal (strictly self-only) ---
@router.get("/customer/profile", response_model=CustomerProfileView)
def customer_get_profile(
    ctx: Annotated[TenantContext, Depends(require_customer_context)],
    service: Annotated[CustomerPortalService, Depends(get_portal_service)],
) -> CustomerProfileView:
    return service.get_profile(ctx)


@router.patch("/customer/preferences", response_model=CustomerProfileView)
def customer_update_preferences(
    body: CustomerPreferencesUpdate,
    ctx: Annotated[TenantContext, Depends(require_customer_context)],
    session: Annotated[Session, Depends(get_db_session)],
    service: Annotated[CustomerPortalService, Depends(get_portal_service)],
) -> CustomerProfileView:
    updated = service.update_preferences(ctx, body)
    session.commit()
    return updated


@router.get("/customer/vehicles", response_model=list[PublicVehicleListing])
def customer_browse_vehicles(
    ctx: Annotated[TenantContext, Depends(require_customer_context)],
    service: Annotated[CustomerPortalService, Depends(get_portal_service)],
    body_type: Annotated[str | None, Query(max_length=32)] = None,
    make: Annotated[str | None, Query(max_length=80)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=50)] = 20,
) -> list[PublicVehicleListing]:
    items, _ = service.browse_vehicles(
        ctx, InventorySearchParams(body_type=body_type, make=make, page=page, page_size=page_size)
    )
    return items


@router.post("/customer/vehicles/compare", response_model=list[PublicVehicleListing])
def customer_compare_vehicles(
    body: CompareVehiclesRequest,
    ctx: Annotated[TenantContext, Depends(require_customer_context)],
    service: Annotated[CustomerPortalService, Depends(get_portal_service)],
) -> list[PublicVehicleListing]:
    return service.compare_vehicles(ctx, listing_ids=body.listing_ids)


@router.post("/customer/enquiries", response_model=LeadRecordView, status_code=status.HTTP_201_CREATED)
def customer_submit_enquiry(
    body: CustomerEnquiryRequest,
    ctx: Annotated[TenantContext, Depends(require_customer_context)],
    session: Annotated[Session, Depends(get_db_session)],
    service: Annotated[CustomerPortalService, Depends(get_portal_service)],
) -> LeadRecordView:
    lead = service.submit_enquiry(ctx, body)
    session.commit()
    return lead


@router.get("/customer/enquiries")
def customer_list_enquiries(
    ctx: Annotated[TenantContext, Depends(require_customer_context)],
    service: Annotated[CustomerPortalService, Depends(get_portal_service)],
) -> list[dict]:
    return service.list_my_enquiries(ctx)


@router.get("/customer/notifications", response_model=list[NotificationView])
def customer_list_notifications(
    ctx: Annotated[TenantContext, Depends(require_customer_context)],
    service: Annotated[CustomerPortalService, Depends(get_portal_service)],
) -> list[NotificationView]:
    return service.list_my_notifications(ctx)


@router.post("/customer/support", status_code=status.HTTP_201_CREATED)
def customer_start_support(
    body: SupportStartRequest,
    ctx: Annotated[TenantContext, Depends(require_customer_context)],
    session: Annotated[Session, Depends(get_db_session)],
    service: Annotated[CustomerPortalService, Depends(get_portal_service)],
) -> dict[str, object]:
    conv, msg = service.start_support_conversation(ctx, subject=body.subject, body=body.body)
    session.commit()
    return {"conversation": conv, "message": msg}


@router.post("/customer/support/{conversation_id}/reply", response_model=SupportMessageView)
def customer_reply_support(
    conversation_id: Annotated[int, Path(gt=0)],
    body: SupportReplyRequest,
    ctx: Annotated[TenantContext, Depends(require_customer_context)],
    session: Annotated[Session, Depends(get_db_session)],
    service: Annotated[CustomerPortalService, Depends(get_portal_service)],
) -> SupportMessageView:
    msg = service.reply_to_conversation(ctx, conversation_id=conversation_id, body=body.body)
    session.commit()
    return msg


@router.post("/customer/support/{conversation_id}/escalate", response_model=SupportConversationView)
def customer_escalate_support(
    conversation_id: Annotated[int, Path(gt=0)],
    ctx: Annotated[TenantContext, Depends(require_customer_context)],
    session: Annotated[Session, Depends(get_db_session)],
    service: Annotated[CustomerPortalService, Depends(get_portal_service)],
) -> SupportConversationView:
    conv = service.escalate_support(ctx, conversation_id=conversation_id)
    session.commit()
    return conv


# --- Controlled Communications ---
@router.post("/communications/dispatch", response_model=DeliveryRecord)
def dispatch_communication(
    body: DispatchMessageRequest,
    ctx: Annotated[TenantContext, Depends(require_permission("comms.send"))],
    session: Annotated[Session, Depends(get_db_session)],
    service: Annotated[CommunicationService, Depends(get_comm_service)],
) -> DeliveryRecord:
    rec = service.dispatch(ctx, body)
    session.commit()
    return rec


@router.post("/communications/opt-out", status_code=status.HTTP_200_OK)
def record_opt_out(
    body: OptOutRequest,
    ctx: Annotated[TenantContext, Depends(require_permission("comms.send"))],
    session: Annotated[Session, Depends(get_db_session)],
    service: Annotated[CommunicationService, Depends(get_comm_service)],
) -> dict[str, bool]:
    service.opt_out(ctx, prospect_id=body.prospect_id, channel=body.channel, reason=body.reason)
    session.commit()
    return {"opted_out": True}


@router.get("/communications/history/{prospect_id}", response_model=list[DeliveryRecord])
def get_communication_history(
    prospect_id: Annotated[int, Path(gt=0)],
    ctx: Annotated[TenantContext, Depends(require_permission("comms.read"))],
    service: Annotated[CommunicationService, Depends(get_comm_service)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[DeliveryRecord]:
    return service.history(ctx, prospect_id=prospect_id, limit=limit)


# --- Policy Lifecycle ---
@router.get("/policies/versions", response_model=list[PolicyVersionView])
def list_policy_versions(
    ctx: Annotated[TenantContext, Depends(require_permission("policies.read"))],
    service: Annotated[PolicyLifecycleService, Depends(get_policy_lifecycle_service)],
    document_code: str | None = None,
    policy_status: PolicyStatus | None = None,
    audience: PolicyAudience | None = None,
) -> list[PolicyVersionView]:
    return service.list_versions(
        ctx, document_code=document_code, status=policy_status, audience=audience
    )


@router.patch("/policies/{policy_document_id}/status", response_model=PolicyVersionView)
def update_policy_status(
    policy_document_id: Annotated[int, Path(gt=0)],
    body: PolicyStatusUpdateRequest,
    ctx: Annotated[TenantContext, Depends(require_permission("policies.manage", human_only=True))],
    session: Annotated[Session, Depends(get_db_session)],
    service: Annotated[PolicyLifecycleService, Depends(get_policy_lifecycle_service)],
) -> PolicyVersionView:
    updated = service.transition_status(ctx, policy_document_id=policy_document_id, new_status=body.status)
    session.commit()
    return updated


@router.get("/policies/failed-ingestions", response_model=list[IngestionJobView])
def list_failed_policy_ingestions(
    ctx: Annotated[TenantContext, Depends(require_permission("policies.manage"))],
    service: Annotated[PolicyLifecycleService, Depends(get_policy_lifecycle_service)],
) -> list[IngestionJobView]:
    return service.list_failed_ingestions(ctx)


# --- Controlled Two-Level AI Memory ---
@router.put("/assistant/memory/{scope}", response_model=MemoryEntryView)
def upsert_memory_entry(
    scope: MemoryScope,
    body: MemoryUpsertRequest,
    ctx: Annotated[TenantContext, Depends(require_permission("ai.memory.write"))],
    session: Annotated[Session, Depends(get_db_session)],
    store: Annotated[SavitarMemoryStore, Depends(get_memory_store)],
) -> MemoryEntryView:
    if scope is MemoryScope.SESSION:
        entry = store.put_session_context(ctx, key=body.memory_key, value=body.memory_value)
    else:
        entry = store.put_business_context(ctx, key=body.memory_key, value=body.memory_value)
    session.commit()
    return entry


@router.get("/assistant/memory/{scope}", response_model=list[MemoryEntryView])
def list_memory_entries(
    scope: MemoryScope,
    ctx: Annotated[TenantContext, Depends(require_permission("ai.memory.read"))],
    store: Annotated[SavitarMemoryStore, Depends(get_memory_store)],
) -> list[MemoryEntryView]:
    return store.inspect_session(ctx) if scope is MemoryScope.SESSION else store.inspect_business(ctx)


@router.delete("/assistant/memory/{scope}/{memory_key}")
def delete_memory_entry(
    scope: MemoryScope,
    memory_key: str,
    ctx: Annotated[TenantContext, Depends(require_permission("ai.memory.write"))],
    session: Annotated[Session, Depends(get_db_session)],
    store: Annotated[SavitarMemoryStore, Depends(get_memory_store)],
) -> dict[str, bool]:
    deleted = store.delete_entry(ctx, scope=scope, key=memory_key)
    session.commit()
    return {"deleted": deleted}


# --- Audit Log Queries ---
@router.get("/audit/events", response_model=list[AuditRecordView])
def list_audit_events(
    ctx: Annotated[TenantContext, Depends(require_permission("audit.read"))],
    service: Annotated[AuditService, Depends(get_audit_service)],
    target_type: str | None = None,
    target_id: Annotated[int | None, Query(gt=0)] = None,
    actor_type: str | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[AuditRecordView]:
    return service.list_events(
        ctx=ctx, target_type=target_type, target_id=target_id, actor_type=actor_type, limit=limit
    )
