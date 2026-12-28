"""Parameterized MySQL 8 repository for tenant-scoped vehicle inventory."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import bindparam, text
from sqlalchemy.orm import Session

from idatenops.infrastructure.errors import ConflictError
from idatenops.inventory.inventory_models import (
    InventorySearchParams,
    VehicleListingCreate,
    VehicleListingView,
    VehicleMediaRecord,
    VehicleModelCreate,
)
from idatenops.test_drives.test_drive_booking_eligibility import (
    InspectionStatus,
    ListingStatus,
)

INSERT_MODEL_SQL = text(
    """
    INSERT INTO vehicle_models (
        make, model_name, variant, model_year, fuel_type, transmission, body_type
    ) VALUES (
        :make, :model_name, :variant, :model_year, :fuel_type, :transmission, :body_type
    )
    """
)

INSERT_LISTING_SQL = text(
    """
    INSERT INTO vehicle_listings (
        tenant_id, stock_number, location_id, vehicle_model_id,
        registration_year, odometer_km, asking_price, condition_grade,
        inspection_status, listing_status, is_published, public_summary,
        acquired_at, listed_at
    ) VALUES (
        :tenant_id, :stock_number, :location_id, :vehicle_model_id,
        :registration_year, :odometer_km, :asking_price, :condition_grade,
        :inspection_status, 'available', :is_published, :public_summary,
        :acquired_at, :listed_at
    )
    """
)

GET_LISTING_SQL = text(
    """
    SELECT vl.*, vm.make, vm.model_name, vm.variant, vm.fuel_type, vm.transmission, vm.body_type
    FROM vehicle_listings vl
    JOIN vehicle_models vm ON vm.vehicle_model_id = vl.vehicle_model_id
    WHERE vl.tenant_id = :tenant_id AND vl.listing_id = :listing_id
    """
)

UPDATE_LISTING_STATUS_SQL = text(
    """
    UPDATE vehicle_listings
    SET listing_status = :new_status, sold_at = :sold_at
    WHERE tenant_id = :tenant_id AND listing_id = :listing_id
    """
)

UPDATE_INSPECTION_STATUS_SQL = text(
    """
    UPDATE vehicle_listings
    SET inspection_status = :new_status
    WHERE tenant_id = :tenant_id AND listing_id = :listing_id
    """
)

UPDATE_PUBLICATION_STATUS_SQL = text(
    """
    UPDATE vehicle_listings
    SET is_published = :is_published
    WHERE tenant_id = :tenant_id AND listing_id = :listing_id
    """
)

LIST_MEDIA_SQL = text(
    """
    SELECT * FROM vehicle_media
    WHERE tenant_id = :tenant_id AND listing_id = :listing_id
      AND (:public_only = 0 OR is_public = TRUE)
    ORDER BY sort_order ASC, media_id ASC
    """
)

ACTIVE_CHECKOUT_SQL = text(
    """
    SELECT test_drive_booking_id FROM test_drive_bookings
    WHERE tenant_id = :tenant_id
      AND listing_id = :listing_id
      AND booking_status = 'checked_out'
      AND actual_return_at_utc IS NULL
    LIMIT 1
    """
)


def _row_to_listing(r: Any) -> VehicleListingView:
    sold_at = r.get("sold_at")
    if sold_at is not None and sold_at.tzinfo is None:
        sold_at = sold_at.replace(tzinfo=timezone.utc)
    return VehicleListingView(
        listing_id=int(r["listing_id"]),
        tenant_id=int(r["tenant_id"]),
        stock_number=str(r["stock_number"]),
        location_id=int(r["location_id"]),
        vehicle_model_id=int(r["vehicle_model_id"]),
        make=str(r["make"]),
        model_name=str(r["model_name"]),
        variant=str(r.get("variant") or ""),
        fuel_type=r.get("fuel_type"),
        transmission=r.get("transmission"),
        body_type=r.get("body_type"),
        registration_year=int(r["registration_year"]),
        odometer_km=int(r["odometer_km"]),
        asking_price=Decimal(str(r["asking_price"])),
        condition_grade=str(r["condition_grade"]),
        inspection_status=InspectionStatus(r["inspection_status"]),
        listing_status=ListingStatus(r["listing_status"]),
        is_published=bool(r.get("is_published", False)),
        public_summary=r.get("public_summary"),
        acquired_at=r.get("acquired_at"),
        listed_at=r.get("listed_at"),
        sold_at_utc=sold_at,
    )


class MySQLInventoryRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def create_model(self, data: VehicleModelCreate) -> int:
        res = self._session.execute(INSERT_MODEL_SQL, data.model_dump())
        return int(res.lastrowid)

    def location_exists(self, *, tenant_id: int, location_id: int) -> bool:
        row = self._session.execute(
            text(
                "SELECT 1 FROM retail_locations WHERE location_id = :loc AND tenant_id = :tid"
            ),
            {"loc": location_id, "tid": tenant_id},
        ).first()
        return row is not None

    def create_listing(
        self, *, tenant_id: int, data: VehicleListingCreate
    ) -> VehicleListingView:
        if not self.location_exists(tenant_id=tenant_id, location_id=data.location_id):
            raise ValueError("Location does not belong to this dealership.")
        params = data.model_dump()
        params["inspection_status"] = data.inspection_status.value
        res = self._session.execute(
            INSERT_LISTING_SQL, {"tenant_id": tenant_id, **params}
        )
        created = self.get_listing(tenant_id=tenant_id, listing_id=int(res.lastrowid))
        if created is None:
            raise RuntimeError("Inserted listing could not be reloaded.")
        return created

    def get_listing(self, *, tenant_id: int, listing_id: int) -> VehicleListingView | None:
        row = self._session.execute(
            GET_LISTING_SQL, {"tenant_id": tenant_id, "listing_id": listing_id}
        ).mappings().first()
        return _row_to_listing(row) if row else None

    def search_listings(
        self, *, tenant_id: int, params: InventorySearchParams
    ) -> tuple[list[VehicleListingView], int]:
        clauses = ["vl.tenant_id = :tenant_id"]
        sql_params: dict[str, Any] = {"tenant_id": tenant_id}
        if params.location_id is not None:
            clauses.append("vl.location_id = :location_id")
            sql_params["location_id"] = params.location_id
        if params.make:
            clauses.append("LOWER(vm.make) = LOWER(:make)")
            sql_params["make"] = params.make.strip()
        if params.body_type:
            clauses.append("LOWER(vm.body_type) = LOWER(:body_type)")
            sql_params["body_type"] = params.body_type.strip()
        if params.fuel_type:
            clauses.append("LOWER(vm.fuel_type) = LOWER(:fuel_type)")
            sql_params["fuel_type"] = params.fuel_type.strip()
        if params.transmission:
            clauses.append("LOWER(vm.transmission) = LOWER(:transmission)")
            sql_params["transmission"] = params.transmission.strip()
        if params.min_price is not None:
            clauses.append("vl.asking_price >= :min_price")
            sql_params["min_price"] = params.min_price
        if params.max_price is not None:
            clauses.append("vl.asking_price <= :max_price")
            sql_params["max_price"] = params.max_price
        if params.listing_status is not None:
            clauses.append("vl.listing_status = :listing_status")
            sql_params["listing_status"] = params.listing_status.value
        if params.inspection_status is not None:
            clauses.append("vl.inspection_status = :inspection_status")
            sql_params["inspection_status"] = params.inspection_status.value
        if params.is_published_only:
            clauses.append("vl.is_published = TRUE")

        where_sql = " AND ".join(clauses)
        total = int(
            self._session.execute(
                text(
                    f"SELECT COUNT(*) FROM vehicle_listings vl "
                    f"JOIN vehicle_models vm ON vm.vehicle_model_id = vl.vehicle_model_id "
                    f"WHERE {where_sql}"
                ),
                sql_params,
            ).scalar_one()
        )
        offset = (params.page - 1) * params.page_size
        rows = self._session.execute(
            text(
                f"SELECT vl.*, vm.make, vm.model_name, vm.variant, vm.fuel_type, vm.transmission, vm.body_type "
                f"FROM vehicle_listings vl "
                f"JOIN vehicle_models vm ON vm.vehicle_model_id = vl.vehicle_model_id "
                f"WHERE {where_sql} "
                f"ORDER BY vl.created_at DESC, vl.listing_id DESC LIMIT :limit OFFSET :offset"
            ),
            {**sql_params, "limit": params.page_size, "offset": offset},
        ).mappings().all()
        return [_row_to_listing(r) for r in rows], total

    def update_listing_status(
        self,
        *,
        tenant_id: int,
        listing_id: int,
        new_status: ListingStatus,
        sold_at_utc: datetime | None = None,
        expected_status: ListingStatus | None = None,
    ) -> VehicleListingView:
        sold_naive = (
            sold_at_utc.astimezone(timezone.utc).replace(tzinfo=None)
            if sold_at_utc and sold_at_utc.tzinfo
            else sold_at_utc
        )
        params: dict[str, Any] = {
            "tenant_id": tenant_id,
            "listing_id": listing_id,
            "new_status": new_status.value,
            "sold_at": sold_naive,
        }
        if expected_status is not None:
            params["expected_status"] = expected_status.value
            res = self._session.execute(
                text(
                    "UPDATE vehicle_listings "
                    "SET listing_status = :new_status, sold_at = :sold_at "
                    "WHERE tenant_id = :tenant_id AND listing_id = :listing_id "
                    "AND listing_status = :expected_status"
                ),
                params,
            )
            if (res.rowcount or 0) != 1:
                raise ConflictError(
                    "Listing status changed concurrently; please refresh and retry.",
                    error_code="listing_state_conflict",
                )
        else:
            self._session.execute(UPDATE_LISTING_STATUS_SQL, params)
        updated = self.get_listing(tenant_id=tenant_id, listing_id=listing_id)
        if updated is None:
            raise RuntimeError("Updated listing could not be reloaded.")
        return updated

    def update_inspection_status(
        self, *, tenant_id: int, listing_id: int, new_status: InspectionStatus
    ) -> VehicleListingView:
        self._session.execute(
            UPDATE_INSPECTION_STATUS_SQL,
            {"tenant_id": tenant_id, "listing_id": listing_id, "new_status": new_status.value},
        )
        updated = self.get_listing(tenant_id=tenant_id, listing_id=listing_id)
        if updated is None:
            raise RuntimeError("Updated listing could not be reloaded.")
        return updated

    def update_publication_status(
        self, *, tenant_id: int, listing_id: int, is_published: bool
    ) -> VehicleListingView:
        self._session.execute(
            UPDATE_PUBLICATION_STATUS_SQL,
            {"tenant_id": tenant_id, "listing_id": listing_id, "is_published": bool(is_published)},
        )
        updated = self.get_listing(tenant_id=tenant_id, listing_id=listing_id)
        if updated is None:
            raise RuntimeError("Updated listing could not be reloaded.")
        return updated

    def list_media(
        self, *, tenant_id: int, listing_id: int, public_only: bool = False
    ) -> list[VehicleMediaRecord]:
        rows = self._session.execute(
            LIST_MEDIA_SQL,
            {"tenant_id": tenant_id, "listing_id": listing_id, "public_only": 1 if public_only else 0},
        ).mappings().all()
        return [
            VehicleMediaRecord(
                media_id=int(r["media_id"]),
                listing_id=int(r["listing_id"]),
                media_type=str(r["media_type"]),
                storage_key=str(r["storage_key"]),
                mime_type=str(r["mime_type"]),
                size_bytes=int(r["size_bytes"]),
                is_public=bool(r["is_public"]),
                caption=r.get("caption"),
            )
            for r in rows
        ]

    def list_media_for_listings(
        self,
        *,
        tenant_id: int,
        listing_ids: list[int],
        public_only: bool = False,
    ) -> dict[int, list[VehicleMediaRecord]]:
        if not listing_ids:
            return {}
        stmt = text(
            """
            SELECT * FROM vehicle_media
            WHERE tenant_id = :tenant_id
              AND listing_id IN :listing_ids
              AND (:public_only = 0 OR is_public = TRUE)
            ORDER BY listing_id ASC, sort_order ASC, media_id ASC
            """
        ).bindparams(bindparam("listing_ids", expanding=True))
        rows = self._session.execute(
            stmt,
            {
                "tenant_id": tenant_id,
                "listing_ids": tuple(listing_ids),
                "public_only": 1 if public_only else 0,
            },
        ).mappings().all()
        grouped: dict[int, list[VehicleMediaRecord]] = {}
        for r in rows:
            lid = int(r["listing_id"])
            grouped.setdefault(lid, []).append(
                VehicleMediaRecord(
                    media_id=int(r["media_id"]),
                    listing_id=lid,
                    media_type=str(r["media_type"]),
                    storage_key=str(r["storage_key"]),
                    mime_type=str(r["mime_type"]),
                    size_bytes=int(r["size_bytes"]),
                    is_public=bool(r["is_public"]),
                    caption=r.get("caption"),
                )
            )
        return grouped

    def has_active_checkout(self, *, tenant_id: int, listing_id: int) -> bool:
        return (
            self._session.execute(
                ACTIVE_CHECKOUT_SQL, {"tenant_id": tenant_id, "listing_id": listing_id}
            ).first()
            is not None
        )
