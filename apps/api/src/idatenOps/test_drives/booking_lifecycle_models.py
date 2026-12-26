"""Models for test-drive slots and full appointment lifecycle management."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class BookingStatus(StrEnum):
    SCHEDULED = "scheduled"
    CHECKED_OUT = "checked_out"
    RETURNED = "returned"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    NO_SHOW = "no_show"


class ConfirmationStatus(StrEnum):
    NOT_RECORDED = "not_recorded"
    CONFIRMED = "confirmed"
    DECLINED = "declined"


class TestDriveSlotCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    location_id: int = Field(gt=0)
    starts_at_utc: datetime
    ends_at_utc: datetime
    turnaround_buffer_minutes: int = Field(default=15, ge=0, le=120)


class TestDriveSlotView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    test_drive_slot_id: int
    tenant_id: int
    slot_code: str
    location_id: int
    starts_at_utc: datetime
    ends_at_utc: datetime
    turnaround_buffer_minutes: int
    slot_status: str


class BookingLifecycleView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    test_drive_booking_id: int
    tenant_id: int
    booking_code: str
    location_id: int
    lead_id: int
    listing_id: int
    assigned_team_member_id: int
    test_drive_slot_id: int
    slot_ends_at_utc: datetime
    booking_status: BookingStatus
    customer_confirmation_status: ConfirmationStatus
    checked_out_at_utc: datetime | None = None
    actual_return_at_utc: datetime | None = None
    completed_at_utc: datetime | None = None
    cancelled_at_utc: datetime | None = None
    cancellation_reason: str | None = None
    no_show_at_utc: datetime | None = None
    completion_outcome: str | None = None
    outcome_note: str | None = None
    return_overdue: bool = False
    outcome_unresolved: bool = False
