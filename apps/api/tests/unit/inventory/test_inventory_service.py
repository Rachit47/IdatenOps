"""Unit tests for InventoryService."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest

from idatenops.auth.auth_models import AuthenticatedActor, IdentityType
from idatenops.infrastructure.errors import ConflictError, ValidationAppError
from idatenops.inventory.inventory_models import (
    InventorySearchParams,
    VehicleListingView,
    VehicleMediaRecord,
)
from idatenops.inventory.inventory_service import InventoryService
from idatenops.tenancy.tenant_context import TenantContext
from idatenops.test_drives.test_drive_booking_eligibility import InspectionStatus, ListingStatus


def test_inventory_public_projection_and_checkout_guard():
    class FakeInvRepo:
        def __init__(self):
            self.items = {
                1: VehicleListingView(
                    listing_id=1, tenant_id=10, stock_number="STK-1", location_id=1,
                    vehicle_model_id=1, make="Hyundai", model_name="Creta", body_type="SUV",
                    registration_year=2022, odometer_km=25000, asking_price=Decimal("1250000"),
                    condition_grade="excellent", inspection_status=InspectionStatus.PASSED,
                    listing_status=ListingStatus.RESERVED, acquired_at=date.today() - timedelta(days=30),
                ),
                2: VehicleListingView(
                    listing_id=2, tenant_id=10, stock_number="STK-2", location_id=1,
                    vehicle_model_id=2, make="Tata", model_name="Nexon", body_type="SUV",
                    registration_year=2023, odometer_km=12000, asking_price=Decimal("1100000"),
                    condition_grade="excellent", inspection_status=InspectionStatus.PASSED,
                    listing_status=ListingStatus.AVAILABLE, acquired_at=date.today() - timedelta(days=10),
                ),
            }
            self.checked_out = {1}

        def create_model(self, _d): return 1
        def create_listing(self, *, tenant_id, data): raise NotImplementedError
        def get_listing(self, *, tenant_id, listing_id):
            i = self.items.get(listing_id)
            return i if i and i.tenant_id == tenant_id else None
        def search_listings(self, *, tenant_id, params):
            res = [
                i for i in self.items.values()
                if i.tenant_id == tenant_id
                and (params.listing_status is None or i.listing_status is params.listing_status)
                and (params.body_type is None or i.body_type == params.body_type)
            ]
            return res, len(res)
        def update_listing_status(self, *, tenant_id, listing_id, new_status, sold_at_utc=None, expected_status=None):
            i = self.items[listing_id].model_copy(update={"listing_status": new_status, "sold_at_utc": sold_at_utc})
            self.items[listing_id] = i
            return i
        def update_inspection_status(self, *, tenant_id, listing_id, new_status):
            i = self.items[listing_id].model_copy(update={"inspection_status": new_status})
            self.items[listing_id] = i
            return i
        def update_publication_status(self, *, tenant_id, listing_id, is_published):
            i = self.items[listing_id].model_copy(update={"is_published": is_published})
            self.items[listing_id] = i
            return i
        def list_media(self, *, tenant_id, listing_id, public_only=False):
            return [VehicleMediaRecord(media_id=1, listing_id=listing_id, media_type="photo", storage_key=f"img/{listing_id}.jpg", mime_type="image/jpeg", size_bytes=100, is_public=True)]
        def has_active_checkout(self, *, tenant_id, listing_id): return listing_id in self.checked_out

    ctx = TenantContext(
        tenant_id=10,
        actor=AuthenticatedActor(
            user_id=1, tenant_id=10, identity_type=IdentityType.DEALERSHIP_OWNER,
            email="o@dealer.test", display_name="Owner",
        ),
    )
    svc = InventoryService(FakeInvRepo())
    assert svc.get_listing(ctx, 1).age_days == 30
    with pytest.raises(ConflictError, match="active checkout"):
        svc.transition_status(ctx, listing_id=1, new_status=ListingStatus.AVAILABLE)

    public, total = svc.search_public(tenant_id=10, params=InventorySearchParams())
    assert total == 1 and public[0].listing_id == 2
    assert public[0].is_test_drive_ready is True
    assert public[0].photo_keys == ("img/2.jpg",)
    assert not hasattr(public[0], "age_days")
    assert [a.listing_id for a in svc.find_alternatives(ctx, exclude_listing_id=1, body_type="SUV")] == [2]

    # Publishing guard: reserved or uninspected listings cannot be published.
    with pytest.raises(ValidationAppError, match="Only available vehicles"):
        svc.set_publication(ctx, listing_id=1, is_published=True)

    svc.update_inspection(ctx, listing_id=2, new_status=InspectionStatus.NEEDS_REVIEW)
    with pytest.raises(ValidationAppError, match="pass showroom inspection"):
        svc.set_publication(ctx, listing_id=2, is_published=True)

    svc.update_inspection(ctx, listing_id=2, new_status=InspectionStatus.PASSED)
    published = svc.set_publication(ctx, listing_id=2, is_published=True)
    assert published.is_published is True

    unpublished = svc.set_publication(ctx, listing_id=2, is_published=False)
    assert unpublished.is_published is False
