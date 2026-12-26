from fastapi import FastAPI
from fastapi.testclient import TestClient

from idatenops.api import test_drive_routes
from idatenops.api.local_access import require_local_request
from idatenops.test_drives.booking_service import BookingNotEligible, BookingResult
from idatenops.test_drives.test_drive_booking_eligibility import (
    BookingBlockerCode,
    EligibilityBlocker,
    TestDriveEligibilityResult as EligibilityResult,
)
from datetime import datetime, timezone


class FakeBookingService:
    def __init__(self, result=None, error=None):
        self.result = result or BookingResult(
            booking_id=77,
            booking_code="BOOK-ABC123",
            booking_status="scheduled",
            booking_origin="operator",
            replayed=False,
        )
        self.error = error
        self.calls = []

    def create_manual_booking(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return self.result


def make_client():
    app = FastAPI()
    app.include_router(test_drive_routes.router)
    app.dependency_overrides[require_local_request] = lambda: None
    return TestClient(app)


def test_manual_booking_route_uses_fixed_actor_and_returns_created():
    fake = FakeBookingService()
    original = test_drive_routes._service
    test_drive_routes._service = fake
    try:
        response = make_client().post(
            "/api/test-drive-bookings",
            headers={"Idempotency-Key": "manual-request-0001"},
            json={
                "lead_id": 10,
                "listing_id": 20,
                "salesperson_id": 30,
                "slot_id": 40,
                "intent_activity_id": 55,
            },
        )
    finally:
        test_drive_routes._service = original

    assert response.status_code == 201
    assert response.json()["booking_id"] == 77
    assert fake.calls[0]["actor_label"] == "local_operator"
    assert "actor_label" not in response.request.content.decode("utf-8")


def test_manual_booking_route_returns_ok_for_idempotent_replay():
    fake = FakeBookingService(result=BookingResult(
        booking_id=77,
        booking_code="BOOK-ABC123",
        booking_status="scheduled",
        booking_origin="operator",
        replayed=True,
    ))
    original = test_drive_routes._service
    test_drive_routes._service = fake
    try:
        response = make_client().post(
            "/api/test-drive-bookings",
            headers={"Idempotency-Key": "manual-request-0001"},
            json={
                "lead_id": 10,
                "listing_id": 20,
                "salesperson_id": 30,
                "slot_id": 40,
                "intent_activity_id": 55,
            },
        )
    finally:
        test_drive_routes._service = original

    assert response.status_code == 200
    assert response.json()["replayed"] is True


def test_manual_booking_route_rejects_extra_actor_field():
    fake = FakeBookingService()
    original = test_drive_routes._service
    test_drive_routes._service = fake
    try:
        response = make_client().post(
            "/api/test-drive-bookings",
            headers={"Idempotency-Key": "manual-request-0001"},
            json={
                "lead_id": 10,
                "listing_id": 20,
                "salesperson_id": 30,
                "slot_id": 40,
                "intent_activity_id": 55,
                "actor_label": "admin",
            },
        )
    finally:
        test_drive_routes._service = original

    assert response.status_code == 422
    assert fake.calls == []


def test_manual_booking_route_requires_idempotency_header():
    response = make_client().post(
        "/api/test-drive-bookings",
        json={
            "lead_id": 10,
            "listing_id": 20,
            "salesperson_id": 30,
            "slot_id": 40,
            "intent_activity_id": 55,
        },
    )
    assert response.status_code == 422


def test_manual_booking_route_returns_clear_blocker_code_and_message():
    result = EligibilityResult(
        eligible=False,
        blockers=(EligibilityBlocker(
            code=BookingBlockerCode.VEHICLE_NOT_INSPECTED,
            message="The vehicle must have a passed inspection.",
        ),),
        matched_request_activity_id=55,
        checked_at_utc=datetime(2026, 11, 2, tzinfo=timezone.utc),
        reservation_created=False,
    )
    fake = FakeBookingService(error=BookingNotEligible(result))
    original = test_drive_routes._service
    test_drive_routes._service = fake
    try:
        response = make_client().post(
            "/api/test-drive-bookings",
            headers={"Idempotency-Key": "manual-request-0001"},
            json={
                "lead_id": 10,
                "listing_id": 20,
                "salesperson_id": 30,
                "slot_id": 40,
                "intent_activity_id": 55,
            },
        )
    finally:
        test_drive_routes._service = original

    assert response.status_code == 409
    assert response.json()["detail"]["reason_code"] == "vehicle_not_inspected"
    assert response.json()["detail"]["blockers"][0]["message"] == (
        "The vehicle must have a passed inspection."
    )
