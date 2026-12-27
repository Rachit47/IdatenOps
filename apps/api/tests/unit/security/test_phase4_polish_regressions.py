"""Targeted regression tests for Phase 4 polish, DoS guards, and correctness fixes."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace

from idatenops.auth.auth_models import AuthenticatedActor, IdentityType
from idatenops.inventory.inventory_models import InventorySearchParams, VehicleListingView, VehicleMediaRecord
from idatenops.inventory.inventory_service import InventoryService
from idatenops.leads.crm_models import LeadFilterParams
from idatenops.leads.crm_repository import MySQLCRMRepository
from idatenops.owner.owner_command_centre_service import OwnerCommandCentreService
from idatenops.reports.business_reports_models import InventoryAgeingBuckets
from idatenops.reports.business_reports_service import BusinessReportsService
from idatenops.tenancy.tenant_context import TenantContext
from idatenops.test_drives.test_drive_booking_eligibility import InspectionStatus, ListingStatus


def test_crm_list_leads_escapes_like_wildcards():
    captured: list[tuple[str, dict]] = []

    class FakeResult:
        def scalar_one(self):
            return 0

        def mappings(self):
            return self

        def all(self):
            return []

    class FakeSession:
        def execute(self, stmt, params):
            captured.append((str(stmt), dict(params)))
            return FakeResult()

    MySQLCRMRepository(FakeSession()).list_leads(
        tenant_id=1,
        filters=LeadFilterParams(search=r"50%_off\now"),
        now_utc=datetime(2026, 12, 27, 12, 0, tzinfo=timezone.utc),
    )
    sql, params = captured[0]
    assert "ESCAPE" in sql
    assert params["search"] == r"%50\%\_off\\now%"


def test_inventory_search_public_batches_media_without_n_plus_one():
    batch_calls = 0

    class BatchInvRepo:
        def search_listings(self, *, tenant_id, params):
            items = [
                VehicleListingView(
                    listing_id=i, tenant_id=tenant_id, stock_number=f"S{i}", location_id=1,
                    vehicle_model_id=1, make="Honda", model_name="City",
                    registration_year=2022, odometer_km=10000, asking_price=Decimal("900000"),
                    condition_grade="good", inspection_status=InspectionStatus.PASSED,
                    listing_status=ListingStatus.AVAILABLE, is_published=True,
                )
                for i in (1, 2, 3)
            ]
            return items, 3

        def list_media_for_listings(self, *, tenant_id, listing_ids, public_only=False):
            nonlocal batch_calls
            batch_calls += 1
            assert listing_ids == [1, 2, 3]
            return {
                2: [
                    VehicleMediaRecord(
                        media_id=9, listing_id=2, media_type="photo",
                        storage_key="img/2.jpg", mime_type="image/jpeg",
                        size_bytes=123, is_public=True,
                    )
                ]
            }

        def list_media(self, **_kw):
            raise AssertionError("Must use batched list_media_for_listings")

    items, total = InventoryService(BatchInvRepo()).search_public(
        tenant_id=1, params=InventorySearchParams()
    )
    assert total == 3
    assert batch_calls == 1
    assert items[1].photo_keys == ("img/2.jpg",)


def test_owner_dashboard_fetches_overdue_returns_when_repo_supports_it():
    class ReportsRepoWithOverdue:
        def fetch_overdue_returns_count(self, *, tenant_id, now_utc):
            assert tenant_id == 7
            return 2

        def fetch_raw_metrics(self, **_kw):
            return {
                "total_leads": 1, "new_leads": 0, "overdue_leads": 0, "won_leads": 0,
                "total_tasks": 0, "completed_tasks": 0, "test_drives_booked": 0,
                "test_drives_completed": 0, "stock_available": 0, "stock_reserved": 0,
                "stock_sold": 0, "stock_withdrawn": 0, "pending_proposals": 0,
                "inventory_ageing": InventoryAgeingBuckets(
                    days_0_to_30=0, days_31_to_60=0, days_61_to_90=0, days_over_90=0
                ),
            }

    ctx = TenantContext(
        tenant_id=7,
        actor=AuthenticatedActor(
            user_id=1, tenant_id=7, identity_type=IdentityType.DEALERSHIP_OWNER,
            email="o@dealer.test", display_name="Owner",
        ),
    )
    dash = OwnerCommandCentreService(
        reports_service=BusinessReportsService(ReportsRepoWithOverdue())
    ).get_dashboard(ctx)
    alert_codes = {a.alert_code: a.count for a in dash.alerts}
    assert alert_codes["overdue_vehicle_returns"] == 2
