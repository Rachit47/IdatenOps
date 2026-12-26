"""Local-only HTTP API for manual test-drive booking."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, Field

from idatenops.api.local_access import require_local_request
from idatenops.test_drives.booking_service import (
    BookingDatabaseFailure,
    BookingExecutionError,
    BookingIdempotencyConflict,
    BookingNotEligible,
    BookingNotFound,
    BookingResult,
    TestDriveBookingService,
)

router = APIRouter(prefix="/api/test-drive-bookings", tags=["Test-drive bookings"])
_service = TestDriveBookingService()


class ManualBookingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    lead_id: int = Field(gt=0)
    listing_id: int = Field(gt=0)
    salesperson_id: int = Field(gt=0)
    slot_id: int = Field(gt=0)
    intent_activity_id: int = Field(gt=0)


class ManualBookingResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    booking_id: int
    booking_code: str | None
    booking_status: str
    booking_origin: str
    replayed: bool


def _response(result: BookingResult) -> ManualBookingResponse:
    return ManualBookingResponse(
        booking_id=result.booking_id,
        booking_code=result.booking_code,
        booking_status=result.booking_status,
        booking_origin=result.booking_origin,
        replayed=result.replayed,
    )


@router.post(
    "",
    response_model=ManualBookingResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_local_request)],
    summary="Create a manual test-drive booking",
)
def create_manual_test_drive_booking(
    body: ManualBookingRequest,
    response: Response,
    idempotency_key: Annotated[
        str,
        Header(alias="Idempotency-Key", min_length=1, max_length=128),
    ],
) -> ManualBookingResponse:
    """Create a booking after fresh checks inside a MySQL transaction.

    The actor is fixed by the local MVP. It is never accepted from the client.
    Production authentication and operator roles remain a Phase 9 task.
    """
    try:
        result = _service.create_manual_booking(
            lead_id=body.lead_id,
            listing_id=body.listing_id,
            salesperson_id=body.salesperson_id,
            slot_id=body.slot_id,
            intent_activity_id=body.intent_activity_id,
            idempotency_key=idempotency_key,
            actor_label="local_operator",
        )
    except BookingNotFound as exc:
        raise HTTPException(status_code=404, detail="A required booking resource was not found.") from exc
    except BookingNotEligible as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "The booking is not eligible under current business rules.",
                "reason_code": exc.reason_code,
                "blockers": [
                    {"code": item.code.value, "message": item.message}
                    for item in exc.result.blockers
                ],
            },
        ) from exc
    except BookingIdempotencyConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except BookingDatabaseFailure as exc:
        raise HTTPException(
            status_code=503,
            detail="The booking transaction did not complete. No success was confirmed.",
        ) from exc
    except (BookingExecutionError, ValueError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    if result.replayed:
        response.status_code = status.HTTP_200_OK
    return _response(result)
