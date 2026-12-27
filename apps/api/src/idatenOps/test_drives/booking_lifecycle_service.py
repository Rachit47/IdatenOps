"""Full test-drive lifecycle service (preserves booking_service.py untouched).

Enforces critical safety invariants from the SDD:
- Vehicle stays unavailable after checkout until staff records its actual return.
- Overdue returns raise alerts without automatically releasing the vehicle.
- Ended appointments without an outcome are flagged unresolved; NO automatic no-show.
- Customer confirmation stays 'not_recorded' until explicitly recorded.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Protocol
from uuid import uuid4

from idatenops.audit.audit_service import AuditService
from idatenops.infrastructure.errors import (
    ConflictError,
    NotFoundError,
    ValidationAppError,
)
from idatenops.tenancy.tenant_context import TenantContext
from idatenops.test_drives.booking_lifecycle_models import (
    BookingLifecycleView,
    BookingStatus,
    ConfirmationStatus,
    TestDriveSlotCreate,
    TestDriveSlotView,
)


class BookingLifecycleRepository(Protocol):
    def create_slot(self, *, tenant_id: int, slot_code: str, data: TestDriveSlotCreate) -> TestDriveSlotView: ...
    def list_slots(self, *, tenant_id: int, location_id: int | None = None) -> list[TestDriveSlotView]: ...
    def get_booking(self, *, tenant_id: int, booking_id: int) -> BookingLifecycleView | None: ...
    def update_booking_fields(
        self, *, tenant_id: int, booking_id: int, updates: dict[str, object]
    ) -> BookingLifecycleView: ...
    def list_bookings(self, *, tenant_id: int, status: BookingStatus | None = None) -> list[BookingLifecycleView]: ...


def _utc(dt: datetime) -> datetime:
    if dt.tzinfo is None or dt.utcoffset() is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def compute_alerts(booking: BookingLifecycleView, *, now_utc: datetime) -> BookingLifecycleView:
    now = _utc(now_utc)
    slot_end = _utc(booking.slot_ends_at_utc)
    return_overdue = (
        booking.booking_status is BookingStatus.CHECKED_OUT
        and booking.actual_return_at_utc is None
        and now > slot_end
    )
    outcome_unresolved = (
        booking.booking_status is BookingStatus.SCHEDULED
        and now > slot_end
    )
    return booking.model_copy(
        update={
            "return_overdue": return_overdue,
            "outcome_unresolved": outcome_unresolved,
        }
    )


class TestDriveLifecycleService:
    """Manage slots, confirmation, checkout, return, cancel, completion, and explicit no-show."""

    __test__ = False

    def __init__(
        self,
        repo: BookingLifecycleRepository,
        *,
        audit_service: AuditService | None = None,
    ) -> None:
        self._repo = repo
        self._audit = audit_service

    def create_slot(self, ctx: TenantContext, data: TestDriveSlotCreate) -> TestDriveSlotView:
        ctx.assert_location_access(data.location_id)
        start = _utc(data.starts_at_utc)
        end = _utc(data.ends_at_utc)
        if end <= start:
            raise ValidationAppError("Slot end time must be after start time.")
        code = f"SLOT-{uuid4().hex[:10].upper()}"
        slot = self._repo.create_slot(tenant_id=ctx.tenant_id, slot_code=code, data=data)
        if self._audit:
            self._audit.record(
                ctx=ctx,
                action_name="test_drive_slot_created",
                target_type="test_drive_slot",
                target_id=slot.test_drive_slot_id,
                after_state={"slot_code": slot.slot_code, "location_id": data.location_id},
            )
        return slot

    def _get(self, ctx: TenantContext, booking_id: int) -> BookingLifecycleView:
        booking = self._repo.get_booking(tenant_id=ctx.tenant_id, booking_id=booking_id)
        if booking is None:
            raise NotFoundError("Test-drive booking not found.")
        ctx.assert_record_tenant(booking.tenant_id)
        ctx.assert_location_access(booking.location_id)
        return booking

    def record_confirmation(
        self, ctx: TenantContext, *, booking_id: int, status: ConfirmationStatus
    ) -> BookingLifecycleView:
        booking = self._get(ctx, booking_id)
        if booking.booking_status is not BookingStatus.SCHEDULED:
            raise ConflictError("Confirmation can only be recorded for scheduled bookings.")
        updated = self._repo.update_booking_fields(
            tenant_id=ctx.tenant_id,
            booking_id=booking_id,
            updates={"customer_confirmation_status": status.value},
            expected_status=BookingStatus.SCHEDULED,
        )
        if self._audit:
            self._audit.record(
                ctx=ctx,
                action_name="test_drive_confirmation_recorded",
                target_type="test_drive_booking",
                target_id=booking_id,
                after_state={"customer_confirmation_status": status.value},
            )
        return updated

    def check_out(
        self, ctx: TenantContext, *, booking_id: int, now_utc: datetime | None = None
    ) -> BookingLifecycleView:
        booking = self._get(ctx, booking_id)
        if booking.booking_status is not BookingStatus.SCHEDULED:
            raise ConflictError("Only scheduled bookings can be checked out.")
        now = _utc(now_utc or datetime.now(timezone.utc))
        updated = self._repo.update_booking_fields(
            tenant_id=ctx.tenant_id,
            booking_id=booking_id,
            updates={
                "booking_status": BookingStatus.CHECKED_OUT.value,
                "checked_out_at_utc": now,
            },
            expected_status=BookingStatus.SCHEDULED,
        )
        if self._audit:
            self._audit.record(
                ctx=ctx,
                action_name="test_drive_vehicle_checked_out",
                target_type="test_drive_booking",
                target_id=booking_id,
                after_state={"booking_status": BookingStatus.CHECKED_OUT.value},
            )
        return updated

    def record_return(
        self, ctx: TenantContext, *, booking_id: int, now_utc: datetime | None = None
    ) -> BookingLifecycleView:
        booking = self._get(ctx, booking_id)
        if booking.booking_status is not BookingStatus.CHECKED_OUT or booking.checked_out_at_utc is None:
            raise ConflictError("Return can only be recorded for a checked-out vehicle.")
        now = _utc(now_utc or datetime.now(timezone.utc))
        if now < _utc(booking.checked_out_at_utc):
            raise ValidationAppError("Return timestamp cannot precede checkout timestamp.")
        updated = self._repo.update_booking_fields(
            tenant_id=ctx.tenant_id,
            booking_id=booking_id,
            updates={
                "booking_status": BookingStatus.RETURNED.value,
                "actual_return_at_utc": now,
            },
            expected_status=BookingStatus.CHECKED_OUT,
        )
        if self._audit:
            self._audit.record(
                ctx=ctx,
                action_name="test_drive_vehicle_returned",
                target_type="test_drive_booking",
                target_id=booking_id,
                after_state={"booking_status": BookingStatus.RETURNED.value},
            )
        return updated

    def complete(
        self,
        ctx: TenantContext,
        *,
        booking_id: int,
        completion_outcome: str,
        outcome_note: str | None = None,
        now_utc: datetime | None = None,
    ) -> BookingLifecycleView:
        booking = self._get(ctx, booking_id)
        if booking.booking_status is not BookingStatus.RETURNED:
            raise ConflictError(
                "A booking cannot be completed until the vehicle's actual return is recorded.",
                error_code="return_required_before_completion",
            )
        if not completion_outcome.strip():
            raise ValidationAppError("completion_outcome is required.")
        now = _utc(now_utc or datetime.now(timezone.utc))
        updated = self._repo.update_booking_fields(
            tenant_id=ctx.tenant_id,
            booking_id=booking_id,
            updates={
                "booking_status": BookingStatus.COMPLETED.value,
                "completion_outcome": completion_outcome.strip(),
                "outcome_note": outcome_note.strip() if outcome_note else None,
                "completed_at_utc": now,
            },
            expected_status=BookingStatus.RETURNED,
        )
        if self._audit:
            self._audit.record(
                ctx=ctx,
                action_name="test_drive_completed",
                target_type="test_drive_booking",
                target_id=booking_id,
                after_state={"booking_status": "completed", "completion_outcome": completion_outcome.strip()},
            )
        return updated

    def cancel(
        self,
        ctx: TenantContext,
        *,
        booking_id: int,
        reason: str,
        now_utc: datetime | None = None,
    ) -> BookingLifecycleView:
        booking = self._get(ctx, booking_id)
        if booking.booking_status is not BookingStatus.SCHEDULED:
            raise ConflictError("Only scheduled bookings can be cancelled before checkout.")
        if not reason.strip():
            raise ValidationAppError("A cancellation reason is required.")
        now = _utc(now_utc or datetime.now(timezone.utc))
        updated = self._repo.update_booking_fields(
            tenant_id=ctx.tenant_id,
            booking_id=booking_id,
            updates={
                "booking_status": BookingStatus.CANCELLED.value,
                "cancelled_at_utc": now,
                "cancellation_reason": reason.strip(),
            },
            expected_status=BookingStatus.SCHEDULED,
        )
        if self._audit:
            self._audit.record(
                ctx=ctx,
                action_name="test_drive_cancelled",
                target_type="test_drive_booking",
                target_id=booking_id,
                after_state={"booking_status": "cancelled", "reason": reason.strip()},
            )
        return updated

    def mark_no_show(
        self,
        ctx: TenantContext,
        *,
        booking_id: int,
        now_utc: datetime | None = None,
    ) -> BookingLifecycleView:
        """Explicit human action ONLY after the appointment slot has ended."""
        if not ctx.actor.is_human:
            raise ValidationAppError("No-show must be recorded explicitly by staff, never automatically.")
        booking = self._get(ctx, booking_id)
        if booking.booking_status is not BookingStatus.SCHEDULED:
            raise ConflictError("Only scheduled bookings can be marked as no-show.")
        now = _utc(now_utc or datetime.now(timezone.utc))
        if now <= _utc(booking.slot_ends_at_utc):
            raise ValidationAppError(
                "A booking cannot be marked no-show before the appointment slot has ended."
            )
        updated = self._repo.update_booking_fields(
            tenant_id=ctx.tenant_id,
            booking_id=booking_id,
            updates={
                "booking_status": BookingStatus.NO_SHOW.value,
                "no_show_at_utc": now,
            },
            expected_status=BookingStatus.SCHEDULED,
        )
        if self._audit:
            self._audit.record(
                ctx=ctx,
                action_name="test_drive_no_show_recorded",
                target_type="test_drive_booking",
                target_id=booking_id,
                after_state={"booking_status": "no_show"},
            )
        return updated

    def list_with_alerts(
        self, ctx: TenantContext, *, now_utc: datetime | None = None
    ) -> list[BookingLifecycleView]:
        now = _utc(now_utc or datetime.now(timezone.utc))
        return [
            compute_alerts(b, now_utc=now)
            for b in self._repo.list_bookings(tenant_id=ctx.tenant_id)
        ]
