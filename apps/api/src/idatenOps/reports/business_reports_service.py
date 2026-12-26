"""Deterministic BI report calculation service (never asks an LLM to do math)."""

from __future__ import annotations

from datetime import datetime, timezone

from idatenops.reports.business_reports_models import (
    BusinessReportsSnapshot,
    InventoryAgeingBuckets,
)
from idatenops.reports.business_reports_repository import BusinessReportsRepository
from idatenops.tenancy.tenant_context import TenantContext


def _safe_rate(numerator: int, denominator: int) -> float:
    if denominator <= 0:
        return 0.0
    return round(min(1.0, max(0.0, numerator / denominator)), 4)


class BusinessReportsService:
    def __init__(self, repo: BusinessReportsRepository) -> None:
        self._repo = repo

    def get_snapshot(
        self,
        ctx: TenantContext,
        *,
        now_utc: datetime | None = None,
    ) -> BusinessReportsSnapshot:
        raw = self._repo.fetch_raw_metrics(
            tenant_id=ctx.tenant_id,
            now_utc=now_utc or datetime.now(timezone.utc),
        )
        total_leads = int(raw.get("total_leads", 0))
        won_leads = int(raw.get("won_leads", 0))
        total_tasks = int(raw.get("total_tasks", 0))
        completed_tasks = int(raw.get("completed_tasks", 0))
        td_booked = int(raw.get("test_drives_booked", 0))
        td_completed = int(raw.get("test_drives_completed", 0))
        stock_avail = int(raw.get("stock_available", 0))
        stock_res = int(raw.get("stock_reserved", 0))
        stock_sold = int(raw.get("stock_sold", 0))
        stock_withdrawn = int(raw.get("stock_withdrawn", 0))
        total_active_plus_sold = stock_avail + stock_res + stock_sold

        ageing = raw.get("inventory_ageing") or InventoryAgeingBuckets(
            days_0_to_30=0, days_31_to_60=0, days_61_to_90=0, days_over_90=0
        )

        return BusinessReportsSnapshot(
            tenant_id=ctx.tenant_id,
            total_leads=total_leads,
            new_leads=int(raw.get("new_leads", 0)),
            overdue_leads=int(raw.get("overdue_leads", 0)),
            won_leads=won_leads,
            lead_conversion_rate=_safe_rate(won_leads, total_leads),
            avg_lead_response_minutes=raw.get("avg_lead_response_minutes"),
            total_tasks=total_tasks,
            completed_tasks=completed_tasks,
            follow_up_completion_rate=_safe_rate(completed_tasks, total_tasks),
            test_drives_booked=td_booked,
            test_drives_completed=td_completed,
            test_drive_completion_rate=_safe_rate(td_completed, td_booked),
            staff_performance=list(raw.get("staff_performance", [])),
            inventory_ageing=ageing,
            stock_available=stock_avail,
            stock_reserved=stock_res,
            stock_sold=stock_sold,
            stock_withdrawn=stock_withdrawn,
            vehicle_turnover_rate=_safe_rate(stock_sold, total_active_plus_sold),
            pending_proposals=int(raw.get("pending_proposals", 0)),
            daily_activity=list(raw.get("daily_activity", [])),
            monthly_activity=list(raw.get("monthly_activity", [])),
        )
