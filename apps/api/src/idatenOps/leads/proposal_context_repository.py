"""Read-only MySQL queries for trusted Agent Savitar proposal context."""
from __future__ import annotations

from sqlalchemy import bindparam, text
from sqlalchemy.orm import Session


LEAD_PROPOSAL_FACTS_QUERY = text("""
SELECT
    l.lead_id,
    l.tenant_id,
    l.location_id,
    l.assigned_team_member_id,
    l.primary_listing_id,
    l.stage,
    COALESCE(l.requested_budget_min, p.budget_min) AS requested_budget_min,
    COALESCE(l.requested_budget_max, p.budget_max) AS requested_budget_max,
    COALESCE(l.requested_make, p.preferred_make) AS preferred_make,
    COALESCE(l.requested_model, p.preferred_model) AS preferred_model,
    COALESCE(l.requested_body_type, p.preferred_body_type) AS preferred_body_type,
    COALESCE(l.requested_fuel_type, p.preferred_fuel_type) AS preferred_fuel_type,
    COALESCE(l.requested_transmission, p.preferred_transmission) AS preferred_transmission,
    p.contact_permission
FROM sales_leads AS l
JOIN prospects AS p
  ON p.prospect_id = l.prospect_id AND p.tenant_id = l.tenant_id
JOIN retail_locations AS rl
  ON rl.location_id = l.location_id AND rl.tenant_id = l.tenant_id
WHERE l.lead_id = :lead_id
  AND (:tenant_id IS NULL OR l.tenant_id = :tenant_id)
  AND rl.is_active = TRUE
""")

ACTIVITY_IDS_QUERY = text("""
SELECT lead_activity_id, direction, activity_type, occurred_at
FROM lead_activities
WHERE lead_id = :lead_id
  AND (:tenant_id IS NULL OR tenant_id = :tenant_id)
ORDER BY occurred_at DESC, lead_activity_id DESC
""")


OPEN_FOLLOW_UP_TASKS_QUERY = text("""
SELECT follow_up_task_id
FROM follow_up_tasks
WHERE lead_id = :lead_id
  AND (:tenant_id IS NULL OR tenant_id = :tenant_id)
  AND task_status IN ('open', 'in_progress')
ORDER BY due_at, follow_up_task_id
""")

ELIGIBLE_ASSIGNEES_QUERY = text("""
SELECT tm.team_member_id
FROM team_members AS tm
WHERE tm.location_id = :location_id
  AND (:tenant_id IS NULL OR tm.tenant_id = :tenant_id)
  AND tm.is_active = TRUE
ORDER BY tm.team_member_id
""")

ELIGIBLE_LISTINGS_QUERY = text("""
SELECT vl.listing_id
FROM vehicle_listings AS vl
JOIN vehicle_models AS vm ON vm.vehicle_model_id = vl.vehicle_model_id
WHERE vl.location_id = :location_id
  AND (:tenant_id IS NULL OR vl.tenant_id = :tenant_id)
  AND vl.listing_status = 'available'
  AND vl.inspection_status = 'passed'
  AND vl.sold_at IS NULL
  AND (:budget_min IS NULL OR vl.asking_price >= :budget_min)
  AND (:budget_max IS NULL OR vl.asking_price <= :budget_max)
  AND (:preferred_make IS NULL OR vm.make = :preferred_make)
  AND (:preferred_model IS NULL OR vm.model_name = :preferred_model)
  AND (:preferred_body_type IS NULL OR vm.body_type = :preferred_body_type)
  AND (:preferred_fuel_type IS NULL OR vm.fuel_type = :preferred_fuel_type)
  AND (:preferred_transmission IS NULL OR vm.transmission = :preferred_transmission)
ORDER BY vl.listing_id
""")

ELIGIBLE_SALESPERSONS_QUERY = text("""
SELECT team_member_id
FROM team_members
WHERE location_id = :location_id
  AND (:tenant_id IS NULL OR tenant_id = :tenant_id)
  AND is_active = TRUE
  AND is_test_drive_eligible = TRUE
ORDER BY team_member_id
""")

ELIGIBLE_BOOKING_COMBINATIONS_QUERY = text("""
SELECT
    vl.listing_id,
    tm.team_member_id AS salesperson_id,
    s.test_drive_slot_id AS slot_id
FROM vehicle_listings AS vl
JOIN vehicle_models AS vm ON vm.vehicle_model_id = vl.vehicle_model_id
JOIN team_members AS tm
  ON tm.location_id = vl.location_id
 AND tm.tenant_id = vl.tenant_id
 AND tm.is_active = TRUE
 AND tm.is_test_drive_eligible = TRUE
JOIN test_drive_slots AS s
  ON s.location_id = vl.location_id
 AND s.tenant_id = vl.tenant_id
 AND s.slot_status = 'open'
 AND s.starts_at_utc > :now_utc
WHERE vl.location_id = :location_id
  AND (:tenant_id IS NULL OR vl.tenant_id = :tenant_id)
  AND vl.listing_status = 'available'
  AND vl.inspection_status = 'passed'
  AND vl.sold_at IS NULL
  AND (:budget_min IS NULL OR vl.asking_price >= :budget_min)
  AND (:budget_max IS NULL OR vl.asking_price <= :budget_max)
  AND (:preferred_make IS NULL OR vm.make = :preferred_make)
  AND (:preferred_model IS NULL OR vm.model_name = :preferred_model)
  AND (:preferred_body_type IS NULL OR vm.body_type = :preferred_body_type)
  AND (:preferred_fuel_type IS NULL OR vm.fuel_type = :preferred_fuel_type)
  AND (:preferred_transmission IS NULL OR vm.transmission = :preferred_transmission)
  AND NOT EXISTS (
      SELECT 1
      FROM test_drive_bookings AS b
      JOIN test_drive_slots AS bs
        ON bs.test_drive_slot_id = b.test_drive_slot_id
       AND bs.tenant_id = b.tenant_id
      WHERE b.listing_id = vl.listing_id
        AND b.tenant_id = vl.tenant_id
        AND b.booking_status IN ('scheduled', 'checked_out')
        AND (
            b.booking_status = 'checked_out'
            OR (
                bs.starts_at_utc < DATE_ADD(s.ends_at_utc, INTERVAL s.turnaround_buffer_minutes MINUTE)
                AND DATE_ADD(bs.ends_at_utc, INTERVAL bs.turnaround_buffer_minutes MINUTE) > s.starts_at_utc
            )
        )
  )
  AND NOT EXISTS (
      SELECT 1
      FROM test_drive_bookings AS b
      JOIN test_drive_slots AS bs
        ON bs.test_drive_slot_id = b.test_drive_slot_id
       AND bs.tenant_id = b.tenant_id
      WHERE b.assigned_team_member_id = tm.team_member_id
        AND b.tenant_id = vl.tenant_id
        AND b.booking_status IN ('scheduled', 'checked_out')
        AND (
            b.booking_status = 'checked_out'
            OR (
                bs.starts_at_utc < DATE_ADD(s.ends_at_utc, INTERVAL s.turnaround_buffer_minutes MINUTE)
                AND DATE_ADD(bs.ends_at_utc, INTERVAL bs.turnaround_buffer_minutes MINUTE) > s.starts_at_utc
            )
        )
  )
ORDER BY s.starts_at_utc, vl.listing_id, tm.team_member_id
""")


def load_lead_proposal_facts(
    session: Session, *, lead_id: int, tenant_id: int | None = None
):
    """Load the lead and prospect facts needed for a proposal decision."""
    return session.execute(
        LEAD_PROPOSAL_FACTS_QUERY,
        {"lead_id": lead_id, "tenant_id": tenant_id},
    ).mappings().first()


def load_recorded_activity_ids(
    session: Session, *, lead_id: int, tenant_id: int | None = None
):
    """Load ordered activity metadata without exposing free-text notes."""
    return session.execute(
        ACTIVITY_IDS_QUERY,
        {"lead_id": lead_id, "tenant_id": tenant_id},
    ).mappings().all()


def load_supporting_activities(
    session: Session,
    *,
    lead_id: int,
    activity_ids: tuple[int, ...],
    tenant_id: int | None = None,
):
    """Load only requested activity metadata using an expanding IN parameter."""
    query = text("""
        SELECT lead_activity_id, direction, activity_type, occurred_at
        FROM lead_activities
        WHERE lead_id = :lead_id
          AND (:tenant_id IS NULL OR tenant_id = :tenant_id)
          AND lead_activity_id IN :activity_ids
        ORDER BY occurred_at DESC, lead_activity_id DESC
    """).bindparams(bindparam("activity_ids", expanding=True))
    return session.execute(
        query,
        {"lead_id": lead_id, "activity_ids": activity_ids, "tenant_id": tenant_id},
    ).mappings().all()


def load_open_follow_up_task_ids(
    session: Session, *, lead_id: int, tenant_id: int | None = None
) -> tuple[int, ...]:
    rows = session.execute(
        OPEN_FOLLOW_UP_TASKS_QUERY,
        {"lead_id": lead_id, "tenant_id": tenant_id},
    ).scalars().all()
    return tuple(int(value) for value in rows)


def load_eligible_assignee_ids(
    session: Session, *, location_id: int, tenant_id: int | None = None
) -> tuple[int, ...]:
    rows = session.execute(
        ELIGIBLE_ASSIGNEES_QUERY,
        {"location_id": location_id, "tenant_id": tenant_id},
    ).scalars().all()
    return tuple(int(value) for value in rows)


def _listing_params(lead: dict) -> dict:
    return {
        "location_id": lead["location_id"],
        "tenant_id": lead.get("tenant_id"),
        "budget_min": lead["requested_budget_min"],
        "budget_max": lead["requested_budget_max"],
        "preferred_make": lead["preferred_make"],
        "preferred_model": lead["preferred_model"],
        "preferred_body_type": lead["preferred_body_type"],
        "preferred_fuel_type": lead["preferred_fuel_type"],
        "preferred_transmission": lead["preferred_transmission"],
    }


def load_eligible_listing_ids(session: Session, *, lead: dict) -> tuple[int, ...]:
    rows = session.execute(ELIGIBLE_LISTINGS_QUERY, _listing_params(lead)).scalars().all()
    return tuple(int(value) for value in rows)


def load_eligible_salesperson_ids(
    session: Session, *, location_id: int, tenant_id: int | None = None
) -> tuple[int, ...]:
    rows = session.execute(
        ELIGIBLE_SALESPERSONS_QUERY,
        {"location_id": location_id, "tenant_id": tenant_id},
    ).scalars().all()
    return tuple(int(value) for value in rows)


def load_eligible_booking_combinations(
    session: Session, *, lead: dict, now_utc_naive
) -> tuple[tuple[int, int, int], ...]:
    rows = session.execute(
        ELIGIBLE_BOOKING_COMBINATIONS_QUERY,
        {**_listing_params(lead), "now_utc": now_utc_naive},
    ).mappings().all()
    return tuple(
        (int(row["listing_id"]), int(row["salesperson_id"]), int(row["slot_id"]))
        for row in rows
    )
