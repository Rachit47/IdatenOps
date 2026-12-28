"""Shared inventory service enforcing booking guards, ageing, and public projections."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Protocol

from idatenops.audit.audit_service import AuditService
from idatenops.infrastructure.errors import (
    ConflictError,
    NotFoundError,
    ValidationAppError,
)
from idatenops.inventory.inventory_models import (
    ALLOWED_LISTING_TRANSITIONS,
    InventorySearchParams,
    PublicVehicleListing,
    VehicleListingCreate,
    VehicleListingView,
    VehicleMediaRecord,
    VehicleModelCreate,
)
from idatenops.tenancy.tenant_context import TenantContext
from idatenops.test_drives.test_drive_booking_eligibility import (
    InspectionStatus,
    ListingStatus,
)


class InventoryRepository(Protocol):
    def create_model(self, data: VehicleModelCreate) -> int: ...
    def create_listing(self, *, tenant_id: int, data: VehicleListingCreate) -> VehicleListingView: ...
    def get_listing(self, *, tenant_id: int, listing_id: int) -> VehicleListingView | None: ...
    def search_listings(self, *, tenant_id: int, params: InventorySearchParams) -> tuple[list[VehicleListingView], int]: ...
    def update_listing_status(
        self,
        *,
        tenant_id: int,
        listing_id: int,
        new_status: ListingStatus,
        sold_at_utc: datetime | None = None,
    ) -> VehicleListingView: ...
    def update_inspection_status(
        self, *, tenant_id: int, listing_id: int, new_status: InspectionStatus
    ) -> VehicleListingView: ...
    def update_publication_status(
        self, *, tenant_id: int, listing_id: int, is_published: bool
    ) -> VehicleListingView: ...
    def list_media(self, *, tenant_id: int, listing_id: int, public_only: bool = False) -> list[VehicleMediaRecord]: ...
    def has_active_checkout(self, *, tenant_id: int, listing_id: int) -> bool: ...


def compute_age_days(acquired_at: date | None, *, today: date | None = None) -> int | None:
    if acquired_at is None:
        return None
    ref = today or date.today()
    return max(0, (ref - acquired_at).days)


def to_public_listing(
    item: VehicleListingView,
    *,
    photo_keys: tuple[str, ...] = (),
) -> PublicVehicleListing:
    return PublicVehicleListing(
        listing_id=item.listing_id,
        stock_number=item.stock_number,
        location_id=item.location_id,
        make=item.make,
        model_name=item.model_name,
        variant=item.variant,
        fuel_type=item.fuel_type,
        transmission=item.transmission,
        body_type=item.body_type,
        registration_year=item.registration_year,
        odometer_km=item.odometer_km,
        asking_price=item.asking_price,
        condition_grade=item.condition_grade,
        inspection_status=item.inspection_status,
        listing_status=item.listing_status,
        is_test_drive_ready=(
            item.listing_status is ListingStatus.AVAILABLE
            and item.inspection_status is InspectionStatus.PASSED
        ),
        photo_keys=photo_keys,
    )


class InventoryService:
    """Single inventory source of truth for Workspace, Customer Portal, Owner, and Savitar."""

    def __init__(
        self,
        repo: InventoryRepository,
        *,
        audit_service: AuditService | None = None,
    ) -> None:
        self._repo = repo
        self._audit = audit_service

    def create_model(self, ctx: TenantContext, data: VehicleModelCreate) -> int:
        return self._repo.create_model(data)

    def create_listing(self, ctx: TenantContext, data: VehicleListingCreate) -> VehicleListingView:
        ctx.assert_location_access(data.location_id)
        checker = getattr(self._repo, "location_exists", None)
        if checker is not None and not checker(
            tenant_id=ctx.tenant_id, location_id=data.location_id
        ):
            raise NotFoundError("Retail location not found in this dealership.")
        try:
            created = self._repo.create_listing(tenant_id=ctx.tenant_id, data=data)
        except ValueError as exc:
            raise NotFoundError("Retail location not found in this dealership.") from exc
        if self._audit:
            self._audit.record(
                ctx=ctx,
                action_name="vehicle_listing_created",
                target_type="vehicle_listing",
                target_id=created.listing_id,
                after_state={"stock_number": created.stock_number, "asking_price": str(created.asking_price)},
            )
        return created

    def get_listing(self, ctx: TenantContext, listing_id: int) -> VehicleListingView:
        item = self._repo.get_listing(tenant_id=ctx.tenant_id, listing_id=listing_id)
        if item is None:
            raise NotFoundError("Vehicle listing not found.")
        ctx.assert_record_tenant(item.tenant_id)
        age = compute_age_days(item.acquired_at)
        return item.model_copy(update={"age_days": age})

    def search_internal(
        self, ctx: TenantContext, params: InventorySearchParams
    ) -> tuple[list[VehicleListingView], int]:
        items, total = self._repo.search_listings(tenant_id=ctx.tenant_id, params=params)
        today = date.today()
        return [i.model_copy(update={"age_days": compute_age_days(i.acquired_at, today=today)}) for i in items], total

    def search_public(
        self, *, tenant_id: int, params: InventorySearchParams
    ) -> tuple[list[PublicVehicleListing], int]:
        """Return ONLY published, available vehicles for customer browsing — zero draft/internal stock."""
        public_params = params.model_copy(
            update={"listing_status": ListingStatus.AVAILABLE, "is_published_only": True}
        )
        items, total = self._repo.search_listings(tenant_id=tenant_id, params=public_params)
        batch_loader = getattr(self._repo, "list_media_for_listings", None)
        if batch_loader is not None and items:
            media_by_listing = batch_loader(
                tenant_id=tenant_id,
                listing_ids=[item.listing_id for item in items],
                public_only=True,
            )
        else:
            media_by_listing = None
        public_items: list[PublicVehicleListing] = []
        for item in items:
            media = (
                media_by_listing.get(item.listing_id, [])
                if media_by_listing is not None
                else self._repo.list_media(tenant_id=tenant_id, listing_id=item.listing_id, public_only=True)
            )
            photos = tuple(m.storage_key for m in media if m.media_type == "photo")
            public_items.append(to_public_listing(item, photo_keys=photos))
        return public_items, total

    def transition_status(
        self,
        ctx: TenantContext,
        *,
        listing_id: int,
        new_status: ListingStatus,
    ) -> VehicleListingView:
        item = self.get_listing(ctx, listing_id)
        if new_status is item.listing_status:
            return item
        if new_status not in ALLOWED_LISTING_TRANSITIONS[item.listing_status]:
            raise ValidationAppError(
                f"Cannot change vehicle status from '{item.listing_status.value}' to '{new_status.value}'."
            )
        if new_status in {
            ListingStatus.AVAILABLE,
            ListingStatus.SOLD,
            ListingStatus.WITHDRAWN,
        } and self._repo.has_active_checkout(
            tenant_id=ctx.tenant_id, listing_id=listing_id
        ):
            raise ConflictError(
                "Vehicle has an active checkout and cannot change status until return is recorded.",
                error_code="vehicle_checked_out",
            )
        sold_at = datetime.now(timezone.utc) if new_status is ListingStatus.SOLD else None
        updated = self._repo.update_listing_status(
            tenant_id=ctx.tenant_id,
            listing_id=listing_id,
            new_status=new_status,
            sold_at_utc=sold_at,
            expected_status=item.listing_status,
        )
        if self._audit:
            self._audit.record(
                ctx=ctx,
                action_name="vehicle_status_changed",
                target_type="vehicle_listing",
                target_id=listing_id,
                before_state={"listing_status": item.listing_status.value},
                after_state={"listing_status": new_status.value},
            )
        return updated

    def update_inspection(
        self, ctx: TenantContext, *, listing_id: int, new_status: InspectionStatus
    ) -> VehicleListingView:
        item = self.get_listing(ctx, listing_id)
        updated = self._repo.update_inspection_status(
            tenant_id=ctx.tenant_id, listing_id=listing_id, new_status=new_status
        )
        if self._audit:
            self._audit.record(
                ctx=ctx,
                action_name="vehicle_inspection_updated",
                target_type="vehicle_listing",
                target_id=listing_id,
                before_state={"inspection_status": item.inspection_status.value},
                after_state={"inspection_status": new_status.value},
            )
        return updated

    def set_publication(
        self, ctx: TenantContext, *, listing_id: int, is_published: bool
    ) -> VehicleListingView:
        item = self.get_listing(ctx, listing_id)
        if is_published == item.is_published:
            return item
        if is_published:
            if item.listing_status is not ListingStatus.AVAILABLE:
                raise ValidationAppError(
                    "Only available vehicles can be published to the buyer portal."
                )
            if item.inspection_status is not InspectionStatus.PASSED:
                raise ValidationAppError(
                    "Vehicle must pass showroom inspection before it can be published to the buyer portal."
                )
        updated = self._repo.update_publication_status(
            tenant_id=ctx.tenant_id, listing_id=listing_id, is_published=is_published
        )
        if self._audit:
            self._audit.record(
                ctx=ctx,
                action_name="vehicle_publication_updated",
                target_type="vehicle_listing",
                target_id=listing_id,
                before_state={"is_published": item.is_published},
                after_state={"is_published": is_published},
            )
        return updated

    def find_alternatives(
        self,
        ctx: TenantContext,
        *,
        exclude_listing_id: int | None = None,
        body_type: str | None = None,
        max_price: Decimal | None = None,
        limit: int = 5,
    ) -> list[VehicleListingView]:
        """Return available, inspection-passed alternative vehicles."""
        items, _ = self._repo.search_listings(
            tenant_id=ctx.tenant_id,
            params=InventorySearchParams(
                body_type=body_type,
                max_price=max_price,
                listing_status=ListingStatus.AVAILABLE,
                inspection_status=InspectionStatus.PASSED,
                page=1,
                page_size=min(max(limit + 1, 1), 25),
            ),
        )
        filtered = [i for i in items if i.listing_id != exclude_listing_id]
        return filtered[:limit]
