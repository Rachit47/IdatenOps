"""Unit and MySQL dialect tests for deterministic BI BusinessReportsService."""

from __future__ import annotations

from sqlalchemy.dialects import mysql

from idatenops.auth.auth_models import AuthenticatedActor, IdentityType
from idatenops.reports.business_reports_models import InventoryAgeingBuckets
from idatenops.reports.business_reports_repository import (
    INVENTORY_METRICS_SQL,
    LEAD_METRICS_SQL,
    PENDING_PROPOSALS_SQL,
    STAFF_PERFORMANCE_SQL,
    TASK_METRICS_SQL,
    TEST_DRIVE_METRICS_SQL,
)
from idatenops.reports.business_reports_service import BusinessReportsService
from idatenops.tenancy.tenant_context import TenantContext


def _ctx() -> TenantContext:
    return TenantContext(
        tenant_id=5,
        actor=AuthenticatedActor(
            user_id=1, tenant_id=5, identity_type=IdentityType.DEALERSHIP_OWNER,
            email="o@dealer.test", display_name="Owner",
        ),
    )


def test_bi_metrics_match_known_dataset_and_handle_zero_denominators():
    class FakeReportsRepo:
        def __init__(self, payload):
            self.payload = payload

        def fetch_raw_metrics(self, *, tenant_id, now_utc):
            assert tenant_id == 5
            return self.payload

    svc = BusinessReportsService(
        FakeReportsRepo({
            "total_leads": 20,
            "new_leads": 5,
            "overdue_leads": 3,
            "won_leads": 4,
            "avg_lead_response_minutes": 42.5,
            "total_tasks": 10,
            "completed_tasks": 7,
            "test_drives_booked": 8,
            "test_drives_completed": 6,
            "stock_available": 10,
            "stock_reserved": 2,
            "stock_sold": 4,
            "stock_withdrawn": 1,
            "inventory_ageing": InventoryAgeingBuckets(
                days_0_to_30=5, days_31_to_60=3, days_61_to_90=1, days_over_90=1
            ),
            "pending_proposals": 2,
        })
    )
    snap = svc.get_snapshot(_ctx())
    assert snap.lead_conversion_rate == 0.2
    assert snap.follow_up_completion_rate == 0.7
    assert snap.test_drive_completion_rate == 0.75
    assert snap.vehicle_turnover_rate == 0.25  # 4 / (10+2+4)
    assert snap.avg_lead_response_minutes == 42.5
    assert snap.inventory_ageing.days_over_90 == 1

    # Zero-denominator safety
    empty = BusinessReportsService(FakeReportsRepo({})).get_snapshot(_ctx())
    assert empty.lead_conversion_rate == 0.0
    assert empty.follow_up_completion_rate == 0.0
    assert empty.test_drive_completion_rate == 0.0
    assert empty.vehicle_turnover_rate == 0.0


def test_all_bi_sql_queries_compile_for_mysql_dialect_and_scope_tenant_id():
    dialect = mysql.dialect()
    for stmt in (
        LEAD_METRICS_SQL,
        TASK_METRICS_SQL,
        TEST_DRIVE_METRICS_SQL,
        INVENTORY_METRICS_SQL,
        PENDING_PROPOSALS_SQL,
        STAFF_PERFORMANCE_SQL,
    ):
        compiled = str(stmt.compile(dialect=dialect))
        assert "tenant_id" in compiled
        assert "SELECT" in compiled.upper()
