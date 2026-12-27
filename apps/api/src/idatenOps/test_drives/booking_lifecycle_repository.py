"""Parameterized MySQL 8 repository for test-drive slots and booking lifecycle."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from idatenops.infrastructure.errors import ConflictError
from idatenops.test_drives.booking_lifecycle_models import (
    BookingLifecycleView,
    BookingStatus,
    ConfirmationStatus,
    TestDriveSlotCreate,
    TestDriveSlotView,
)

INSERT_SLOT_SQL = text(
    """
    INSERT INTO test_drive_slots (
        tenant_id, slot_code, location_id, starts_at_utc, ends_at_utc,
        turnaround_buffer_minutes, slot_status
    ) VALUES (
        :tenant_id, :slot_code, :location_id, :starts_at_utc, :ends_at_utc,
        :turnaround_buffer_minutes, 'open'
    )
    """
)

GET_BOOKING_LIFECYCLE_SQL = text(
    """
    SELECT b.*, s.ends_at_utc AS slot_ends_at_utc
    FROM test_drive_bookings b
    JOIN test_drive_slots s
      ON s.test_drive_slot_id = b.test_drive_slot_id
     AND s.tenant_id = b.tenant_id
    WHERE b.tenant_id = :tenant_id AND b.test_drive_booking_id = :booking_id
    """
)

_ALLOWED_BOOKING_UPDATE_COLUMNS = frozenset({
    "booking_status",
    "customer_confirmation_status",
    "checked_out_at_utc",
    "actual_return_at_utc",
    "completed_at_utc",
    "cancelled_at_utc",
    "cancellation_reason",
    "no_show_at_utc",
    "completion_outcome",
    "outcome_note",
})


def _utc_naive(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.astimezone(timezone.utc).replace(tzinfo=None) if dt.tzinfo else dt


def _utc_aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _row_to_booking(r: Any) -> BookingLifecycleView:
    return BookingLifecycleView(
        test_drive_booking_id=int(r["test_drive_booking_id"]),
        tenant_id=int(r["tenant_id"]),
        booking_code=str(r["booking_code"]),
        location_id=int(r["location_id"]),
        lead_id=int(r["lead_id"]),
        listing_id=int(r["listing_id"]),
        assigned_team_member_id=int(r["assigned_team_member_id"]),
        test_drive_slot_id=int(r["test_drive_slot_id"]),
        slot_ends_at_utc=_utc_aware(r["slot_ends_at_utc"]) or datetime.now(timezone.utc),
        booking_status=BookingStatus(r["booking_status"]),
        customer_confirmation_status=ConfirmationStatus(r["customer_confirmation_status"]),
        checked_out_at_utc=_utc_aware(r.get("checked_out_at_utc")),
        actual_return_at_utc=_utc_aware(r.get("actual_return_at_utc")),
        completed_at_utc=_utc_aware(r.get("completed_at_utc")),
        cancelled_at_utc=_utc_aware(r.get("cancelled_at_utc")),
        cancellation_reason=r.get("cancellation_reason"),
        no_show_at_utc=_utc_aware(r.get("no_show_at_utc")),
        completion_outcome=r.get("completion_outcome"),
        outcome_note=r.get("outcome_note"),
    )


class MySQLBookingLifecycleRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def create_slot(
        self, *, tenant_id: int, slot_code: str, data: TestDriveSlotCreate
    ) -> TestDriveSlotView:
        res = self._session.execute(
            INSERT_SLOT_SQL,
            {
                "tenant_id": tenant_id,
                "slot_code": slot_code,
                "location_id": data.location_id,
                "starts_at_utc": _utc_naive(data.starts_at_utc),
                "ends_at_utc": _utc_naive(data.ends_at_utc),
                "turnaround_buffer_minutes": data.turnaround_buffer_minutes,
            },
        )
        return TestDriveSlotView(
            test_drive_slot_id=int(res.lastrowid),
            tenant_id=tenant_id,
            slot_code=slot_code,
            location_id=data.location_id,
            starts_at_utc=data.starts_at_utc,
            ends_at_utc=data.ends_at_utc,
            turnaround_buffer_minutes=data.turnaround_buffer_minutes,
            slot_status="open",
        )

    def list_slots(
        self, *, tenant_id: int, location_id: int | None = None
    ) -> list[TestDriveSlotView]:
        clause = "tenant_id = :tenant_id"
        params: dict[str, Any] = {"tenant_id": tenant_id}
        if location_id is not None:
            clause += " AND location_id = :location_id"
            params["location_id"] = location_id
        rows = self._session.execute(
            text(f"SELECT * FROM test_drive_slots WHERE {clause} ORDER BY starts_at_utc ASC"),
            params,
        ).mappings().all()
        return [
            TestDriveSlotView(
                test_drive_slot_id=int(r["test_drive_slot_id"]),
                tenant_id=int(r["tenant_id"]),
                slot_code=str(r["slot_code"]),
                location_id=int(r["location_id"]),
                starts_at_utc=_utc_aware(r["starts_at_utc"]) or datetime.now(timezone.utc),
                ends_at_utc=_utc_aware(r["ends_at_utc"]) or datetime.now(timezone.utc),
                turnaround_buffer_minutes=int(r["turnaround_buffer_minutes"]),
                slot_status=str(r["slot_status"]),
            )
            for r in rows
        ]

    def get_booking(self, *, tenant_id: int, booking_id: int) -> BookingLifecycleView | None:
        row = self._session.execute(
            GET_BOOKING_LIFECYCLE_SQL, {"tenant_id": tenant_id, "booking_id": booking_id}
        ).mappings().first()
        return _row_to_booking(row) if row else None

    def update_booking_fields(
        self,
        *,
        tenant_id: int,
        booking_id: int,
        updates: dict[str, object],
        expected_status: BookingStatus | None = None,
    ) -> BookingLifecycleView:
        sets: list[str] = []
        params: dict[str, Any] = {"tenant_id": tenant_id, "booking_id": booking_id}
        for key, value in updates.items():
            if key not in _ALLOWED_BOOKING_UPDATE_COLUMNS:
                raise ValueError(f"Disallowed booking update column: {key}")
            sets.append(f"{key} = :{key}")
            params[key] = _utc_naive(value) if isinstance(value, datetime) else value
        if sets:
            where = "WHERE tenant_id = :tenant_id AND test_drive_booking_id = :booking_id"
            if expected_status is not None:
                where += " AND booking_status = :expected_status"
                params["expected_status"] = expected_status.value
            res = self._session.execute(
                text(f"UPDATE test_drive_bookings SET {', '.join(sets)} {where}"),
                params,
            )
            if expected_status is not None and (res.rowcount or 0) != 1:
                raise ConflictError(
                    "Booking status changed concurrently; please refresh and retry.",
                    error_code="booking_state_conflict",
                )
        updated = self.get_booking(tenant_id=tenant_id, booking_id=booking_id)
        if updated is None:
            raise RuntimeError("Updated booking could not be reloaded.")
        return updated

    def list_bookings(
        self, *, tenant_id: int, status: BookingStatus | None = None
    ) -> list[BookingLifecycleView]:
        clause = "b.tenant_id = :tenant_id"
        params: dict[str, Any] = {"tenant_id": tenant_id}
        if status is not None:
            clause += " AND b.booking_status = :status"
            params["status"] = status.value
        rows = self._session.execute(
            text(
                f"SELECT b.*, s.ends_at_utc AS slot_ends_at_utc "
                f"FROM test_drive_bookings b "
                f"JOIN test_drive_slots s "
                f"ON s.test_drive_slot_id = b.test_drive_slot_id "
                f"AND s.tenant_id = b.tenant_id "
                f"WHERE {clause} ORDER BY s.starts_at_utc DESC, b.test_drive_booking_id DESC"
            ),
            params,
        ).mappings().all()
        return [_row_to_booking(r) for r in rows]
