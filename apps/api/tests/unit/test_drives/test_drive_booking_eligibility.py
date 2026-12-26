from datetime import datetime, timedelta, timezone

import pytest

from idatenops.leads.lead_models import (
    ActivityDirection,
    ActivityType,
    ContactPermission,
    LeadActivityEvidence,
)
from idatenops.test_drives.test_drive_booking_eligibility import (
    BookingBlockerCode,
    BookingEligibilitySnapshot,
    InspectionStatus,
    ListingSnapshot,
    ListingStatus,
    SalespersonSnapshot,
    SlotSnapshot,
    SlotStatus,
    evaluate_test_drive_eligibility,
)

NOW = datetime(2026, 11, 2, 9, 0, tzinfo=timezone.utc)


def valid_snapshot(**updates):
    values = {
        "lead_id": 10,
        "lead_location_id": 1,
        "lead_stage": "qualified",
        "contact_permission": ContactPermission.PERMITTED,
        "activities": (
            LeadActivityEvidence(
                activity_id=55,
                lead_id=10,
                activity_type=ActivityType.TEST_DRIVE_REQUESTED,
                direction=ActivityDirection.INBOUND,
                occurred_at_utc=NOW - timedelta(hours=1),
            ),
        ),
        "listing": ListingSnapshot(
            listing_id=20,
            location_id=1,
            listing_status=ListingStatus.AVAILABLE,
            inspection_status=InspectionStatus.PASSED,
        ),
        "salesperson": SalespersonSnapshot(
            team_member_id=30,
            location_id=1,
            is_active=True,
            is_test_drive_eligible=True,
        ),
        "slot": SlotSnapshot(
            test_drive_slot_id=40,
            location_id=1,
            starts_at_utc=NOW + timedelta(days=1),
            ends_at_utc=NOW + timedelta(days=1, minutes=30),
            status=SlotStatus.OPEN,
            turnaround_buffer_minutes=15,
        ),
    }
    values.update(updates)
    return BookingEligibilitySnapshot(**values)


def blocker_codes(result):
    return {item.code for item in result.blockers}


def test_valid_snapshot_is_eligible_but_does_not_reserve_a_slot():
    result = evaluate_test_drive_eligibility(valid_snapshot(), now_utc=NOW)
    assert result.eligible is True
    assert result.matched_request_activity_id == 55
    assert result.reservation_created is False


def test_unknown_contact_permission_blocks_booking():
    result = evaluate_test_drive_eligibility(
        valid_snapshot(contact_permission=ContactPermission.UNKNOWN),
        now_utc=NOW,
    )
    assert BookingBlockerCode.CONTACT_PERMISSION_UNKNOWN in blocker_codes(result)


def test_withdrawn_latest_request_blocks_booking():
    request = valid_snapshot().activities[0]
    withdrawn = request.model_copy(
        update={
            "activity_id": 56,
            "activity_type": ActivityType.TEST_DRIVE_REQUEST_WITHDRAWN,
            "occurred_at_utc": NOW - timedelta(minutes=5),
        }
    )
    result = evaluate_test_drive_eligibility(
        valid_snapshot(activities=(request, withdrawn)),
        now_utc=NOW,
    )
    assert BookingBlockerCode.REQUEST_WITHDRAWN in blocker_codes(result)


def test_sold_at_blocks_a_listing_even_if_status_is_available():
    listing = valid_snapshot().listing.model_copy(
        update={"sold_at": NOW - timedelta(minutes=1)}
    )
    result = evaluate_test_drive_eligibility(
        valid_snapshot(listing=listing),
        now_utc=NOW,
    )
    assert BookingBlockerCode.VEHICLE_NOT_AVAILABLE in blocker_codes(result)


def test_invalid_slot_duration_is_rejected():
    slot = valid_snapshot().slot.model_copy(
        update={"ends_at_utc": NOW + timedelta(days=1, minutes=45)}
    )
    result = evaluate_test_drive_eligibility(
        valid_snapshot(slot=slot),
        now_utc=NOW,
    )
    assert BookingBlockerCode.SLOT_DURATION_INVALID in blocker_codes(result)


def test_closed_lead_is_rejected():
    result = evaluate_test_drive_eligibility(
        valid_snapshot(lead_stage="won"),
        now_utc=NOW,
    )
    assert BookingBlockerCode.LEAD_NOT_OPEN in blocker_codes(result)


def test_naive_now_is_rejected():
    with pytest.raises(ValueError, match="timezone-aware"):
        evaluate_test_drive_eligibility(valid_snapshot(), now_utc=datetime(2026, 11, 2))
