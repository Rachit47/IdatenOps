"""Unit tests for TestDriveLifecycleService."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from idatenops.auth.auth_models import AuthenticatedActor, IdentityType
from idatenops.infrastructure.errors import ConflictError, ValidationAppError
from idatenops.tenancy.tenant_context import TenantContext
from idatenops.test_drives.booking_lifecycle_models import (
    BookingLifecycleView,
    BookingStatus,
    ConfirmationStatus,
)
from idatenops.test_drives.booking_lifecycle_service import TestDriveLifecycleService


def _ctx(identity_type: IdentityType = IdentityType.DEALERSHIP_OWNER, agent_code: str | None = None) -> TenantContext:
    return TenantContext(
        tenant_id=10,
        actor=AuthenticatedActor(
            user_id=1, tenant_id=10, identity_type=identity_type,
            email="u@dealer.test", display_name="User", acting_agent_code=agent_code,
        ),
    )


def test_test_drive_lifecycle_return_hold_and_explicit_no_show():
    slot_end = datetime(2026, 12, 26, 10, 30, tzinfo=timezone.utc)

    class FakeLifecycleRepo:
        def __init__(self):
            self.bookings = {
                1: BookingLifecycleView(
                    test_drive_booking_id=1, tenant_id=10, booking_code="BOOK-1",
                    location_id=1, lead_id=1, listing_id=1, assigned_team_member_id=1,
                    test_drive_slot_id=1, slot_ends_at_utc=slot_end,
                    booking_status=BookingStatus.SCHEDULED,
                    customer_confirmation_status=ConfirmationStatus.NOT_RECORDED,
                )
            }
        def create_slot(self, **_kw): raise NotImplementedError
        def list_slots(self, **_kw): return []
        def get_booking(self, *, tenant_id, booking_id):
            b = self.bookings.get(booking_id)
            return b if b and b.tenant_id == tenant_id else None
        def update_booking_fields(self, *, tenant_id, booking_id, updates, expected_status=None):
            b = BookingLifecycleView.model_validate({**self.bookings[booking_id].model_dump(), **updates})
            self.bookings[booking_id] = b
            return b
        def list_bookings(self, *, tenant_id, status=None): return list(self.bookings.values())

    svc = TestDriveLifecycleService(FakeLifecycleRepo())
    ctx = _ctx()

    alerts = svc.list_with_alerts(ctx, now_utc=slot_end + timedelta(minutes=10))
    assert alerts[0].booking_status is BookingStatus.SCHEDULED
    assert alerts[0].outcome_unresolved is True

    with pytest.raises(ValidationAppError, match="before the appointment slot"):
        svc.mark_no_show(ctx, booking_id=1, now_utc=slot_end - timedelta(minutes=1))
    with pytest.raises(ValidationAppError, match="explicitly by staff"):
        svc.mark_no_show(
            _ctx(identity_type=IdentityType.AI_AGENT, agent_code="savitar_ops"),
            booking_id=1,
            now_utc=slot_end + timedelta(minutes=15),
        )

    svc.record_confirmation(ctx, booking_id=1, status=ConfirmationStatus.CONFIRMED)
    out = svc.check_out(ctx, booking_id=1, now_utc=slot_end - timedelta(minutes=25))
    assert out.booking_status is BookingStatus.CHECKED_OUT
    assert svc.list_with_alerts(ctx, now_utc=slot_end + timedelta(minutes=5))[0].return_overdue is True
    with pytest.raises(ConflictError, match="actual return"):
        svc.complete(ctx, booking_id=1, completion_outcome="interested", now_utc=slot_end)
    ret = svc.record_return(ctx, booking_id=1, now_utc=slot_end + timedelta(minutes=10))
    assert ret.booking_status is BookingStatus.RETURNED
    done = svc.complete(ctx, booking_id=1, completion_outcome="interested", now_utc=slot_end + timedelta(minutes=15))
    assert done.booking_status is BookingStatus.COMPLETED
