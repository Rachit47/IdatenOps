"""Inventory models separating internal records from public customer views."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from idatenops.test_drives.test_drive_booking_eligibility import (
    InspectionStatus,
    ListingStatus,
)

ALLOWED_LISTING_TRANSITIONS: dict[ListingStatus, frozenset[ListingStatus]] = {
    ListingStatus.AVAILABLE: frozenset({ListingStatus.RESERVED, ListingStatus.SOLD, ListingStatus.WITHDRAWN}),
    ListingStatus.RESERVED: frozenset({ListingStatus.AVAILABLE, ListingStatus.SOLD, ListingStatus.WITHDRAWN}),
    ListingStatus.SOLD: frozenset(),
    ListingStatus.WITHDRAWN: frozenset({ListingStatus.AVAILABLE}),
}


class VehicleModelCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    make: str = Field(min_length=1, max_length=80)
    model_name: str = Field(min_length=1, max_length=100)
    variant: str = Field(default="", max_length=120)
    model_year: int | None = Field(default=None, ge=1980, le=2035)
    fuel_type: str | None = Field(default=None, max_length=24)
    transmission: str | None = Field(default=None, max_length=24)
    body_type: str | None = Field(default=None, max_length=32)


class VehicleListingCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stock_number: str = Field(min_length=2, max_length=32)
    location_id: int = Field(gt=0)
    vehicle_model_id: int = Field(gt=0)
    registration_year: int = Field(ge=1980, le=2035)
    odometer_km: int = Field(default=0, ge=0)
    asking_price: Decimal = Field(gt=0)
    condition_grade: str = Field(default="needs_review", max_length=24)
    inspection_status: InspectionStatus = InspectionStatus.NOT_STARTED
    is_published: bool = False
    public_summary: str | None = Field(default=None, max_length=600)
    acquired_at: date | None = None
    listed_at: date | None = None


class VehicleListingView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    listing_id: int
    tenant_id: int
    stock_number: str
    location_id: int
    vehicle_model_id: int
    make: str
    model_name: str
    variant: str = ""
    fuel_type: str | None = None
    transmission: str | None = None
    body_type: str | None = None
    registration_year: int
    odometer_km: int
    asking_price: Decimal
    condition_grade: str
    inspection_status: InspectionStatus
    listing_status: ListingStatus
    is_published: bool = False
    public_summary: str | None = None
    acquired_at: date | None = None
    listed_at: date | None = None
    sold_at_utc: datetime | None = None
    age_days: int | None = None


class PublicVehicleListing(BaseModel):
    """Customer-safe vehicle projection — hides internal acquisition/margin fields."""

    model_config = ConfigDict(extra="forbid")

    listing_id: int
    stock_number: str
    location_id: int
    make: str
    model_name: str
    variant: str = ""
    fuel_type: str | None = None
    transmission: str | None = None
    body_type: str | None = None
    registration_year: int
    odometer_km: int
    asking_price: Decimal
    condition_grade: str
    inspection_status: InspectionStatus
    listing_status: ListingStatus
    is_test_drive_ready: bool
    photo_keys: tuple[str, ...] = ()


class InventorySearchParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    location_id: int | None = Field(default=None, gt=0)
    make: str | None = Field(default=None, max_length=80)
    body_type: str | None = Field(default=None, max_length=32)
    fuel_type: str | None = Field(default=None, max_length=24)
    transmission: str | None = Field(default=None, max_length=24)
    min_price: Decimal | None = Field(default=None, ge=0)
    max_price: Decimal | None = Field(default=None, ge=0)
    listing_status: ListingStatus | None = None
    inspection_status: InspectionStatus | None = None
    is_published_only: bool = False
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=25, ge=1, le=100)


class VehicleMediaRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    media_id: int
    listing_id: int
    media_type: str
    storage_key: str
    mime_type: str
    size_bytes: int
    is_public: bool
    caption: str | None = None
