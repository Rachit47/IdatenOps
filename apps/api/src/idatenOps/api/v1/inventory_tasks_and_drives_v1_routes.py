"""Versioned /api/v1 routes for vehicle inventory, internal follow-up tasks, and test-drive lifecycle."""

from __future__ import annotations

from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from idatenops.audit.audit_service import AuditService, MySQLAuditRepository
from idatenops.follow_ups.follow_up_task_models import (
    FollowUpTaskCreate,
    FollowUpTaskView,
    TaskStatus,
)
from idatenops.follow_ups.follow_up_task_repository import MySQLFollowUpTaskRepository
from idatenops.follow_ups.follow_up_task_service import FollowUpTaskService
from idatenops.infrastructure.database import get_db_session
from idatenops.infrastructure.errors import ValidationAppError
from idatenops.inventory.inventory_models import (
    InventorySearchParams,
    VehicleListingCreate,
    VehicleListingView,
    VehicleModelCreate,
)
from idatenops.inventory.inventory_repository import MySQLInventoryRepository
from idatenops.inventory.inventory_service import InventoryService
from idatenops.tenancy.tenant_context import TenantContext
from idatenops.tenancy.tenant_dependencies import require_permission
from idatenops.test_drives.booking_lifecycle_models import (
    BookingLifecycleView,
    ConfirmationStatus,
    TestDriveSlotCreate,
    TestDriveSlotView,
)
from idatenops.test_drives.booking_lifecycle_repository import MySQLBookingLifecycleRepository
from idatenops.test_drives.booking_lifecycle_service import TestDriveLifecycleService
from idatenops.test_drives.test_drive_booking_eligibility import (
    InspectionStatus,
    ListingStatus,
)

router = APIRouter(prefix="/api/v1", tags=["Inventory, Tasks & Test Drives (v1)"])


def get_inventory_service(session: Annotated[Session, Depends(get_db_session)]) -> InventoryService:
    return InventoryService(
        MySQLInventoryRepository(session),
        audit_service=AuditService(MySQLAuditRepository(session)),
    )


def get_task_service(session: Annotated[Session, Depends(get_db_session)]) -> FollowUpTaskService:
    return FollowUpTaskService(
        MySQLFollowUpTaskRepository(session),
        audit_service=AuditService(MySQLAuditRepository(session)),
    )


def get_lifecycle_service(session: Annotated[Session, Depends(get_db_session)]) -> TestDriveLifecycleService:
    return TestDriveLifecycleService(
        MySQLBookingLifecycleRepository(session),
        audit_service=AuditService(MySQLAuditRepository(session)),
    )


class ListingStatusUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    listing_status: ListingStatus


class InspectionStatusUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    inspection_status: InspectionStatus


class ListingPublishUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    is_published: bool


class TaskStatusUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task_status: TaskStatus
    completion_note: str | None = Field(default=None, max_length=1000)


class ConfirmationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: ConfirmationStatus


class CancelBookingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(min_length=2, max_length=500)


class CompleteBookingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    completion_outcome: str = Field(min_length=2, max_length=32)
    outcome_note: str | None = Field(default=None, max_length=1000)


class PaginatedInventoryResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[VehicleListingView]
    total: int
    page: int
    page_size: int


@router.post("/inventory/models", status_code=status.HTTP_201_CREATED)
def create_vehicle_model(
    body: VehicleModelCreate,
    ctx: Annotated[TenantContext, Depends(require_permission("inventory.write"))],
    session: Annotated[Session, Depends(get_db_session)],
    service: Annotated[InventoryService, Depends(get_inventory_service)],
) -> dict[str, int]:
    model_id = service.create_model(ctx, body)
    session.commit()
    return {"vehicle_model_id": model_id}


@router.post("/inventory/listings", response_model=VehicleListingView, status_code=status.HTTP_201_CREATED)
def create_vehicle_listing(
    body: VehicleListingCreate,
    ctx: Annotated[TenantContext, Depends(require_permission("inventory.write"))],
    session: Annotated[Session, Depends(get_db_session)],
    service: Annotated[InventoryService, Depends(get_inventory_service)],
) -> VehicleListingView:
    created = service.create_listing(ctx, body)
    session.commit()
    return created


@router.get("/inventory/listings", response_model=PaginatedInventoryResponse)
def list_inventory_listings(
    ctx: Annotated[TenantContext, Depends(require_permission("inventory.read"))],
    service: Annotated[InventoryService, Depends(get_inventory_service)],
    location_id: Annotated[int | None, Query(gt=0)] = None,
    make: Annotated[str | None, Query(max_length=80)] = None,
    body_type: Annotated[str | None, Query(max_length=32)] = None,
    listing_status: ListingStatus | None = None,
    inspection_status: InspectionStatus | None = None,
    min_price: Annotated[Decimal | None, Query(ge=0)] = None,
    max_price: Annotated[Decimal | None, Query(ge=0)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> PaginatedInventoryResponse:
    for label, val in (("min_price", min_price), ("max_price", max_price)):
        if val is not None and not val.is_finite():
            raise ValidationAppError(f"{label} must be a finite number.")
    if min_price is not None and max_price is not None and min_price > max_price:
        raise ValidationAppError("min_price cannot exceed max_price.")
    params = InventorySearchParams(
        location_id=location_id,
        make=make,
        body_type=body_type,
        listing_status=listing_status,
        inspection_status=inspection_status,
        min_price=min_price,
        max_price=max_price,
        page=page,
        page_size=page_size,
    )
    items, total = service.search_internal(ctx, params)
    return PaginatedInventoryResponse(items=items, total=total, page=page, page_size=page_size)


@router.get("/inventory/alternatives", response_model=list[VehicleListingView])
def get_alternative_vehicles(
    ctx: Annotated[TenantContext, Depends(require_permission("inventory.read"))],
    service: Annotated[InventoryService, Depends(get_inventory_service)],
    exclude_listing_id: Annotated[int | None, Query(gt=0)] = None,
    body_type: Annotated[str | None, Query(max_length=32)] = None,
    max_price: Annotated[Decimal | None, Query(ge=0)] = None,
    limit: Annotated[int, Query(ge=1, le=20)] = 5,
) -> list[VehicleListingView]:
    if max_price is not None and not max_price.is_finite():
        raise ValidationAppError("max_price must be a finite number.")
    return service.find_alternatives(
        ctx, exclude_listing_id=exclude_listing_id, body_type=body_type, max_price=max_price, limit=limit
    )


@router.patch("/inventory/listings/{listing_id}/status", response_model=VehicleListingView)
def update_listing_status(
    listing_id: Annotated[int, Path(gt=0)],
    body: ListingStatusUpdateRequest,
    ctx: Annotated[TenantContext, Depends(require_permission("inventory.write"))],
    session: Annotated[Session, Depends(get_db_session)],
    service: Annotated[InventoryService, Depends(get_inventory_service)],
) -> VehicleListingView:
    updated = service.transition_status(ctx, listing_id=listing_id, new_status=body.listing_status)
    session.commit()
    return updated


@router.patch("/inventory/listings/{listing_id}/inspection", response_model=VehicleListingView)
def update_inspection_status(
    listing_id: Annotated[int, Path(gt=0)],
    body: InspectionStatusUpdateRequest,
    ctx: Annotated[TenantContext, Depends(require_permission("inventory.write"))],
    session: Annotated[Session, Depends(get_db_session)],
    service: Annotated[InventoryService, Depends(get_inventory_service)],
) -> VehicleListingView:
    updated = service.update_inspection(ctx, listing_id=listing_id, new_status=body.inspection_status)
    session.commit()
    return updated


@router.patch("/inventory/listings/{listing_id}/publish", response_model=VehicleListingView)
def update_publication_status(
    listing_id: Annotated[int, Path(gt=0)],
    body: ListingPublishUpdateRequest,
    ctx: Annotated[TenantContext, Depends(require_permission("inventory.write"))],
    session: Annotated[Session, Depends(get_db_session)],
    service: Annotated[InventoryService, Depends(get_inventory_service)],
) -> VehicleListingView:
    updated = service.set_publication(ctx, listing_id=listing_id, is_published=body.is_published)
    session.commit()
    return updated


@router.post("/tasks", response_model=FollowUpTaskView, status_code=status.HTTP_201_CREATED)
def create_follow_up_task(
    body: FollowUpTaskCreate,
    ctx: Annotated[TenantContext, Depends(require_permission("tasks.write"))],
    session: Annotated[Session, Depends(get_db_session)],
    service: Annotated[FollowUpTaskService, Depends(get_task_service)],
) -> FollowUpTaskView:
    created = service.create_task(ctx, body, created_origin="operator")
    session.commit()
    return created


@router.get("/tasks", response_model=list[FollowUpTaskView])
def list_follow_up_tasks(
    ctx: Annotated[TenantContext, Depends(require_permission("tasks.read"))],
    service: Annotated[FollowUpTaskService, Depends(get_task_service)],
    task_status: TaskStatus | None = None,
    assigned_team_member_id: Annotated[int | None, Query(gt=0)] = None,
    lead_id: Annotated[int | None, Query(gt=0)] = None,
    overdue_only: bool = False,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[FollowUpTaskView]:
    return service.list_tasks(
        ctx,
        task_status=task_status,
        assigned_team_member_id=assigned_team_member_id,
        lead_id=lead_id,
        overdue_only=overdue_only,
        limit=limit,
    )


@router.get("/tasks/workload")
def get_task_workload(
    ctx: Annotated[TenantContext, Depends(require_permission("tasks.read"))],
    service: Annotated[FollowUpTaskService, Depends(get_task_service)],
):
    return service.workload_summary(ctx)


@router.patch("/tasks/{task_id}/status", response_model=FollowUpTaskView)
def update_task_status(
    task_id: Annotated[int, Path(gt=0)],
    body: TaskStatusUpdateRequest,
    ctx: Annotated[TenantContext, Depends(require_permission("tasks.write"))],
    session: Annotated[Session, Depends(get_db_session)],
    service: Annotated[FollowUpTaskService, Depends(get_task_service)],
) -> FollowUpTaskView:
    updated = service.transition_status(
        ctx, task_id=task_id, new_status=body.task_status, completion_note=body.completion_note
    )
    session.commit()
    return updated


@router.post("/test-drives/slots", response_model=TestDriveSlotView, status_code=status.HTTP_201_CREATED)
def create_test_drive_slot(
    body: TestDriveSlotCreate,
    ctx: Annotated[TenantContext, Depends(require_permission("bookings.write"))],
    session: Annotated[Session, Depends(get_db_session)],
    service: Annotated[TestDriveLifecycleService, Depends(get_lifecycle_service)],
) -> TestDriveSlotView:
    created = service.create_slot(ctx, body)
    session.commit()
    return created


@router.get("/test-drives/bookings/alerts", response_model=list[BookingLifecycleView])
def list_bookings_with_alerts(
    ctx: Annotated[TenantContext, Depends(require_permission("bookings.read"))],
    service: Annotated[TestDriveLifecycleService, Depends(get_lifecycle_service)],
) -> list[BookingLifecycleView]:
    return service.list_with_alerts(ctx)


@router.post("/test-drives/bookings/{booking_id}/confirm", response_model=BookingLifecycleView)
def record_booking_confirmation(
    booking_id: Annotated[int, Path(gt=0)],
    body: ConfirmationRequest,
    ctx: Annotated[TenantContext, Depends(require_permission("bookings.lifecycle"))],
    session: Annotated[Session, Depends(get_db_session)],
    service: Annotated[TestDriveLifecycleService, Depends(get_lifecycle_service)],
) -> BookingLifecycleView:
    updated = service.record_confirmation(ctx, booking_id=booking_id, status=body.status)
    session.commit()
    return updated


@router.post("/test-drives/bookings/{booking_id}/checkout", response_model=BookingLifecycleView)
def checkout_vehicle(
    booking_id: Annotated[int, Path(gt=0)],
    ctx: Annotated[TenantContext, Depends(require_permission("bookings.lifecycle", human_only=True))],
    session: Annotated[Session, Depends(get_db_session)],
    service: Annotated[TestDriveLifecycleService, Depends(get_lifecycle_service)],
) -> BookingLifecycleView:
    updated = service.check_out(ctx, booking_id=booking_id)
    session.commit()
    return updated


@router.post("/test-drives/bookings/{booking_id}/return", response_model=BookingLifecycleView)
def return_vehicle(
    booking_id: Annotated[int, Path(gt=0)],
    ctx: Annotated[TenantContext, Depends(require_permission("bookings.lifecycle", human_only=True))],
    session: Annotated[Session, Depends(get_db_session)],
    service: Annotated[TestDriveLifecycleService, Depends(get_lifecycle_service)],
) -> BookingLifecycleView:
    updated = service.record_return(ctx, booking_id=booking_id)
    session.commit()
    return updated


@router.post("/test-drives/bookings/{booking_id}/complete", response_model=BookingLifecycleView)
def complete_booking(
    booking_id: Annotated[int, Path(gt=0)],
    body: CompleteBookingRequest,
    ctx: Annotated[TenantContext, Depends(require_permission("bookings.lifecycle", human_only=True))],
    session: Annotated[Session, Depends(get_db_session)],
    service: Annotated[TestDriveLifecycleService, Depends(get_lifecycle_service)],
) -> BookingLifecycleView:
    updated = service.complete(
        ctx,
        booking_id=booking_id,
        completion_outcome=body.completion_outcome,
        outcome_note=body.outcome_note,
    )
    session.commit()
    return updated


@router.post("/test-drives/bookings/{booking_id}/cancel", response_model=BookingLifecycleView)
def cancel_booking(
    booking_id: Annotated[int, Path(gt=0)],
    body: CancelBookingRequest,
    ctx: Annotated[TenantContext, Depends(require_permission("bookings.lifecycle"))],
    session: Annotated[Session, Depends(get_db_session)],
    service: Annotated[TestDriveLifecycleService, Depends(get_lifecycle_service)],
) -> BookingLifecycleView:
    updated = service.cancel(ctx, booking_id=booking_id, reason=body.reason)
    session.commit()
    return updated


@router.post("/test-drives/bookings/{booking_id}/no-show", response_model=BookingLifecycleView)
def mark_booking_no_show(
    booking_id: Annotated[int, Path(gt=0)],
    ctx: Annotated[TenantContext, Depends(require_permission("bookings.lifecycle", human_only=True))],
    session: Annotated[Session, Depends(get_db_session)],
    service: Annotated[TestDriveLifecycleService, Depends(get_lifecycle_service)],
) -> BookingLifecycleView:
    updated = service.mark_no_show(ctx, booking_id=booking_id)
    session.commit()
    return updated
