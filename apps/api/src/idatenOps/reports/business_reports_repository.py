"""Parameterized MySQL 8 SQL repository for deterministic BI metrics."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Protocol

from sqlalchemy import text
from sqlalchemy.orm import Session

from idatenops.reports.business_reports_models import (
    ActivityPeriodRow,
    InventoryAgeingBuckets,
    StaffPerformanceRow,
)

# SQL statements kept module-level for easy dialect compilation tests.
LEAD_METRICS_SQL = text(
    """
    SELECT
        COUNT(*) AS total_leads,
        SUM(CASE WHEN stage = 'new' THEN 1 ELSE 0 END) AS new_leads,
        SUM(CASE WHEN next_follow_up_at < :now_utc
                 AND stage NOT IN ('won', 'lost', 'invalid') THEN 1 ELSE 0 END) AS overdue_leads,
        SUM(CASE WHEN stage = 'won' THEN 1 ELSE 0 END) AS won_leads,
        AVG(CASE WHEN last_contact_at IS NOT NULL AND last_contact_at >= created_at
                 THEN TIMESTAMPDIFF(MINUTE, created_at, last_contact_at) ELSE NULL END) AS avg_response_minutes
    FROM sales_leads
    WHERE tenant_id = :tenant_id
    """
)

TASK_METRICS_SQL = text(
    """
    SELECT
        COUNT(*) AS total_tasks,
        SUM(CASE WHEN task_status = 'completed' THEN 1 ELSE 0 END) AS completed_tasks
    FROM follow_up_tasks
    WHERE tenant_id = :tenant_id
    """
)

TEST_DRIVE_METRICS_SQL = text(
    """
    SELECT
        COUNT(*) AS booked_count,
        SUM(CASE WHEN booking_status = 'completed' THEN 1 ELSE 0 END) AS completed_count
    FROM test_drive_bookings
    WHERE tenant_id = :tenant_id
      AND booking_status <> 'cancelled'
    """
)

INVENTORY_METRICS_SQL = text(
    """
    SELECT
        SUM(CASE WHEN listing_status = 'available' THEN 1 ELSE 0 END) AS available_count,
        SUM(CASE WHEN listing_status = 'reserved' THEN 1 ELSE 0 END) AS reserved_count,
        SUM(CASE WHEN listing_status = 'sold' THEN 1 ELSE 0 END) AS sold_count,
        SUM(CASE WHEN listing_status = 'withdrawn' THEN 1 ELSE 0 END) AS withdrawn_count,
        SUM(CASE WHEN listing_status = 'available' AND acquired_at IS NOT NULL
                 AND DATEDIFF(:today, acquired_at) BETWEEN 0 AND 30 THEN 1 ELSE 0 END) AS age_0_30,
        SUM(CASE WHEN listing_status = 'available' AND acquired_at IS NOT NULL
                 AND DATEDIFF(:today, acquired_at) BETWEEN 31 AND 60 THEN 1 ELSE 0 END) AS age_31_60,
        SUM(CASE WHEN listing_status = 'available' AND acquired_at IS NOT NULL
                 AND DATEDIFF(:today, acquired_at) BETWEEN 61 AND 90 THEN 1 ELSE 0 END) AS age_61_90,
        SUM(CASE WHEN listing_status = 'available' AND acquired_at IS NOT NULL
                 AND DATEDIFF(:today, acquired_at) > 90 THEN 1 ELSE 0 END) AS age_over_90
    FROM vehicle_listings
    WHERE tenant_id = :tenant_id
    """
)

PENDING_PROPOSALS_SQL = text(
    """
    SELECT COUNT(*) AS pending_count
    FROM action_proposals
    WHERE tenant_id = :tenant_id
      AND proposal_status = 'pending'
    """
)

STAFF_PERFORMANCE_SQL = text(
    """
    SELECT
        tm.team_member_id,
        tm.display_name,
        COUNT(DISTINCT sl.lead_id) AS leads_assigned,
        COUNT(DISTINCT CASE WHEN sl.stage = 'won' THEN sl.lead_id END) AS leads_won,
        COUNT(DISTINCT CASE WHEN ft.task_status = 'completed' THEN ft.follow_up_task_id END) AS tasks_completed,
        COUNT(DISTINCT CASE WHEN tb.booking_status = 'completed' THEN tb.test_drive_booking_id END) AS test_drives_completed
    FROM team_members tm
    LEFT JOIN sales_leads sl ON sl.assigned_team_member_id = tm.team_member_id AND sl.tenant_id = :tenant_id
    LEFT JOIN follow_up_tasks ft ON ft.assigned_team_member_id = tm.team_member_id AND ft.tenant_id = :tenant_id
    LEFT JOIN test_drive_bookings tb ON tb.assigned_team_member_id = tm.team_member_id AND tb.tenant_id = :tenant_id
    WHERE tm.tenant_id = :tenant_id
    GROUP BY tm.team_member_id, tm.display_name
    ORDER BY leads_won DESC, leads_assigned DESC
    """
)


class BusinessReportsRepository(Protocol):
    def fetch_raw_metrics(self, *, tenant_id: int, now_utc: datetime) -> dict[str, Any]: ...


class MySQLBusinessReportsRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def fetch_raw_metrics(self, *, tenant_id: int, now_utc: datetime) -> dict[str, Any]:
        now_naive = now_utc.astimezone(timezone.utc).replace(tzinfo=None)
        today = now_utc.astimezone(timezone.utc).date()

        leads = self._session.execute(
            LEAD_METRICS_SQL, {"tenant_id": tenant_id, "now_utc": now_naive}
        ).mappings().first() or {}
        tasks = self._session.execute(
            TASK_METRICS_SQL, {"tenant_id": tenant_id}
        ).mappings().first() or {}
        drives = self._session.execute(
            TEST_DRIVE_METRICS_SQL, {"tenant_id": tenant_id}
        ).mappings().first() or {}
        inv = self._session.execute(
            INVENTORY_METRICS_SQL, {"tenant_id": tenant_id, "today": today}
        ).mappings().first() or {}
        pending = self._session.execute(
            PENDING_PROPOSALS_SQL, {"tenant_id": tenant_id}
        ).scalar_one()
        staff_rows = self._session.execute(
            STAFF_PERFORMANCE_SQL, {"tenant_id": tenant_id}
        ).mappings().all()

        return {
            "total_leads": int(leads.get("total_leads") or 0),
            "new_leads": int(leads.get("new_leads") or 0),
            "overdue_leads": int(leads.get("overdue_leads") or 0),
            "won_leads": int(leads.get("won_leads") or 0),
            "avg_lead_response_minutes": (
                round(float(leads["avg_response_minutes"]), 2)
                if leads.get("avg_response_minutes") is not None
                else None
            ),
            "total_tasks": int(tasks.get("total_tasks") or 0),
            "completed_tasks": int(tasks.get("completed_tasks") or 0),
            "test_drives_booked": int(drives.get("booked_count") or 0),
            "test_drives_completed": int(drives.get("completed_count") or 0),
            "stock_available": int(inv.get("available_count") or 0),
            "stock_reserved": int(inv.get("reserved_count") or 0),
            "stock_sold": int(inv.get("sold_count") or 0),
            "stock_withdrawn": int(inv.get("withdrawn_count") or 0),
            "inventory_ageing": InventoryAgeingBuckets(
                days_0_to_30=int(inv.get("age_0_30") or 0),
                days_31_to_60=int(inv.get("age_31_60") or 0),
                days_61_to_90=int(inv.get("age_61_90") or 0),
                days_over_90=int(inv.get("age_over_90") or 0),
            ),
            "pending_proposals": int(pending or 0),
            "staff_performance": [
                StaffPerformanceRow(
                    team_member_id=int(r["team_member_id"]),
                    display_name=str(r["display_name"]),
                    leads_assigned=int(r["leads_assigned"] or 0),
                    leads_won=int(r["leads_won"] or 0),
                    tasks_completed=int(r["tasks_completed"] or 0),
                    test_drives_completed=int(r["test_drives_completed"] or 0),
                )
                for r in staff_rows
            ],
            "daily_activity": [],
            "monthly_activity": [],
        }
