from sqlalchemy.dialects import mysql

from idatenops.test_drives.booking_snapshot_repository import (
    BOOKING_FACTS_QUERY,
    REQUEST_ACTIVITY_QUERY,
    SALESPERSON_CONFLICT_QUERY,
    UNRESOLVED_CHECKOUT_QUERY,
    VEHICLE_CONFLICT_QUERY,
)


def test_booking_queries_compile_with_mysql_dialect():
    statements = (
        BOOKING_FACTS_QUERY,
        REQUEST_ACTIVITY_QUERY,
        SALESPERSON_CONFLICT_QUERY,
        UNRESOLVED_CHECKOUT_QUERY,
        VEHICLE_CONFLICT_QUERY,
    )
    for statement in statements:
        statement.compile(dialect=mysql.dialect())


def test_snapshot_query_reads_sold_at_and_lead_stage():
    sql = str(BOOKING_FACTS_QUERY)
    assert "l.stage AS lead_stage" in sql
    assert "v.sold_at" in sql
    assert "tm.is_test_drive_eligible" in sql


def test_conflict_queries_include_turnaround_buffer():
    vehicle_sql = str(VEHICLE_CONFLICT_QUERY)
    staff_sql = str(SALESPERSON_CONFLICT_QUERY)
    assert "DATE_ADD" in vehicle_sql
    assert "DATE_ADD" in staff_sql
    assert "checked_out" in vehicle_sql


def test_activity_query_does_not_load_free_text_notes():
    sql = str(REQUEST_ACTIVITY_QUERY)
    assert "summary_text" not in sql
    assert "unstructured_note" not in sql
