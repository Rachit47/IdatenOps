from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy.exc import SQLAlchemyError

from idatenops.leads.lead_models import (
    ActivityDirection,
    ActivityType,
    ContactPermission,
    LeadActivityEvidence,
)
from idatenops.test_drives.booking_service import (
    BookingDatabaseFailure,
    BookingIdempotencyConflict,
    BookingNotEligible,
    BookingResult,
    TestDriveBookingService,
)
from idatenops.test_drives.test_drive_booking_eligibility import (
    BookingEligibilitySnapshot,
    InspectionStatus,
    ListingSnapshot,
    ListingStatus,
    SalespersonSnapshot,
    SlotSnapshot,
    SlotStatus,
)

NOW = datetime(2026, 11, 2, 9, 0, tzinfo=timezone.utc)


class Result:
    def __init__(self, *, row=None, mappings_row=None, lastrowid=None, rows=None):
        self.row = row
        self.mapping_row = mappings_row
        self.lastrowid = lastrowid
        self.rows = rows or []

    def mappings(self):
        return self

    def first(self):
        return self.mapping_row if self.mapping_row is not None else self.row

    def all(self):
        return self.rows


class FakeSession:
    def __init__(self, *, existing=None, fail_on=None):
        self.existing = existing
        self.fail_on = fail_on
        self.calls = []

    def execute(self, statement, params=None):
        sql = str(statement)
        self.calls.append((sql, params or {}))
        if self.fail_on and self.fail_on in sql:
            raise SQLAlchemyError("simulated database failure")
        if "WHERE idempotency_key" in sql:
            return Result(mappings_row=self.existing)
        if "FROM audit_logs" in sql:
            return Result(mappings_row={"after_state": '{"intent_activity_id":55}'})
        if "FROM sales_leads AS l" in sql:
            return Result(mappings_row={
                "lead_id": 10,
                "location_id": 1,
                "stage": "qualified",
                "contact_permission": "permitted",
            })
        if "FROM test_drive_slots WHERE" in sql:
            return Result(row=(40,))
        if "FROM vehicle_listings WHERE" in sql:
            return Result(row=(20,))
        if "FROM team_members WHERE" in sql:
            return Result(row=(30,))
        if "INSERT INTO test_drive_bookings" in sql:
            return Result(lastrowid=77)
        return Result(rows=[])


def valid_snapshot():
    return BookingEligibilitySnapshot(
        lead_id=10,
        lead_location_id=1,
        lead_stage="qualified",
        contact_permission=ContactPermission.PERMITTED,
        activities=(LeadActivityEvidence(
            activity_id=55,
            lead_id=10,
            activity_type=ActivityType.TEST_DRIVE_REQUESTED,
            direction=ActivityDirection.INBOUND,
            occurred_at_utc=NOW - timedelta(hours=1),
        ),),
        listing=ListingSnapshot(
            listing_id=20,
            location_id=1,
            listing_status=ListingStatus.AVAILABLE,
            inspection_status=InspectionStatus.PASSED,
        ),
        salesperson=SalespersonSnapshot(
            team_member_id=30,
            location_id=1,
            is_active=True,
            is_test_drive_eligible=True,
        ),
        slot=SlotSnapshot(
            test_drive_slot_id=40,
            location_id=1,
            starts_at_utc=NOW + timedelta(days=1),
            ends_at_utc=NOW + timedelta(days=1, minutes=30),
            status=SlotStatus.OPEN,
            turnaround_buffer_minutes=15,
        ),
    )


def service(snapshot=None):
    return TestDriveBookingService(
        clock=lambda: NOW,
        code_factory=lambda prefix: f"{prefix}-FIXED",
        snapshot_loader=lambda *args, **kwargs: snapshot or valid_snapshot(),
    )


def book(session, **overrides):
    args = {
        "lead_id": 10,
        "listing_id": 20,
        "salesperson_id": 30,
        "slot_id": 40,
        "intent_activity_id": 55,
        "booking_origin": "operator",
        "source_proposal_id": None,
        "idempotency_key": "manual-request-0001",
        "actor_label": "local_operator",
        "correlation_uuid": "9d8f0b20-8f0a-4c83-8fb7-09e2db4a24f3",
        "now_utc": NOW,
    }
    args.update(overrides)
    return service().book_in_transaction(session, **args)


def test_manual_booking_inserts_booking_and_audit_inside_caller_transaction():
    session = FakeSession()
    result = book(session)
    assert result == BookingResult(
        booking_id=77,
        booking_code="BOOK-FIXED",
        booking_status="scheduled",
        booking_origin="operator",
        replayed=False,
    )
    sql = "\n".join(item[0] for item in session.calls)
    assert "INSERT INTO test_drive_bookings" in sql
    assert "INSERT INTO audit_logs" in sql
    insert_call = next(item for item in session.calls if "INSERT INTO test_drive_bookings" in item[0])
    assert insert_call[1]["booking_origin"] == "operator"
    assert insert_call[1]["source_proposal_id"] is None


def test_resource_locks_follow_the_shared_order():
    session = FakeSession()
    book(session)
    sql = [item[0] for item in session.calls]
    lead = next(i for i, q in enumerate(sql) if "FROM sales_leads AS l" in q)
    idempotency = next(i for i, q in enumerate(sql) if "WHERE idempotency_key" in q)
    slot = next(i for i, q in enumerate(sql) if "FROM test_drive_slots WHERE" in q)
    listing = next(i for i, q in enumerate(sql) if "FROM vehicle_listings WHERE" in q)
    staff = next(i for i, q in enumerate(sql) if "FROM team_members WHERE" in q)
    assert lead < idempotency < slot < listing < staff
    assert all("FOR UPDATE" in sql[index] for index in (lead, slot, listing, staff))


def test_agent_booking_requires_proposal_origin_and_matching_idempotency_key():
    session = FakeSession()
    with pytest.raises(ValueError, match="idempotency key"):
        book(
            session,
            booking_origin="approved_agent_proposal",
            source_proposal_id=91,
            idempotency_key="manual-key",
        )


def test_existing_same_idempotency_request_returns_replay_without_writes():
    session = FakeSession(existing={
        "test_drive_booking_id": 77,
        "booking_code": "BOOK-OLD",
        "booking_status": "scheduled",
        "booking_origin": "operator",
        "lead_id": 10,
        "listing_id": 20,
        "assigned_team_member_id": 30,
        "test_drive_slot_id": 40,
        "source_proposal_id": None,
    })
    result = book(session)
    assert result.replayed is True
    assert result.booking_id == 77
    assert len(session.calls) == 3


def test_reusing_idempotency_key_with_a_different_intent_activity_is_rejected():
    session = FakeSession(existing={
        "test_drive_booking_id": 77,
        "booking_code": "BOOK-OLD",
        "booking_status": "scheduled",
        "booking_origin": "operator",
        "lead_id": 10,
        "listing_id": 20,
        "assigned_team_member_id": 30,
        "test_drive_slot_id": 40,
        "source_proposal_id": None,
    })
    with pytest.raises(BookingIdempotencyConflict, match="different intent"):
        book(session, intent_activity_id=56)


def test_reusing_idempotency_key_for_different_request_is_rejected():
    session = FakeSession(existing={
        "test_drive_booking_id": 77,
        "booking_code": "BOOK-OLD",
        "booking_status": "scheduled",
        "booking_origin": "operator",
        "lead_id": 10,
        "listing_id": 999,
        "assigned_team_member_id": 30,
        "test_drive_slot_id": 40,
        "source_proposal_id": None,
    })
    with pytest.raises(BookingIdempotencyConflict):
        book(session)
    assert len(session.calls) == 2


def test_ineligible_snapshot_never_inserts_a_booking():
    bad = valid_snapshot().model_copy(
        update={"contact_permission": ContactPermission.DO_NOT_CONTACT}
    )
    session = FakeSession()
    with pytest.raises(BookingNotEligible):
        service(bad).book_in_transaction(
            session,
            lead_id=10,
            listing_id=20,
            salesperson_id=30,
            slot_id=40,
            intent_activity_id=55,
            booking_origin="operator",
            source_proposal_id=None,
            idempotency_key="manual-request-0001",
            actor_label="local_operator",
            correlation_uuid="9d8f0b20-8f0a-4c83-8fb7-09e2db4a24f3",
            now_utc=NOW,
        )
    sql = "\n".join(item[0] for item in session.calls)
    assert "INSERT INTO test_drive_bookings" not in sql
    assert "INSERT INTO audit_logs" not in sql


def test_booking_and_audit_write_failure_is_not_reported_as_success():
    session = FakeSession(fail_on="INSERT INTO audit_logs")
    with pytest.raises(SQLAlchemyError):
        book(session)
    assert "INSERT INTO test_drive_bookings" in "\n".join(item[0] for item in session.calls)


def test_manual_wrapper_rolls_back_when_database_write_fails():
    session = FakeSession(fail_on="INSERT INTO test_drive_bookings")
    state = {"committed": False}

    class TransactionSession(FakeSession):
        @contextmanager
        def begin(self):
            try:
                yield self
            except Exception:
                raise
            else:
                state["committed"] = True

    transaction_session = TransactionSession(fail_on="INSERT INTO test_drive_bookings")
    svc = TestDriveBookingService(
        session_scope_factory=lambda: scope_for(transaction_session),
        clock=lambda: NOW,
        snapshot_loader=lambda *args, **kwargs: valid_snapshot(),
    )
    with pytest.raises(BookingDatabaseFailure):
        svc.create_manual_booking(
            lead_id=10,
            listing_id=20,
            salesperson_id=30,
            slot_id=40,
            intent_activity_id=55,
            idempotency_key="manual-request-0001",
        )
    assert state["committed"] is False


@contextmanager
def scope_for(session):
    with session.begin():
        yield session


def test_manual_wrapper_commits_after_booking_and_audit_succeed():
    state = {"committed": False}

    class TransactionSession(FakeSession):
        @contextmanager
        def begin(self):
            yield self
            state["committed"] = True

    transaction_session = TransactionSession()

    @contextmanager
    def scope():
        yield transaction_session

    svc = TestDriveBookingService(
        session_scope_factory=scope,
        clock=lambda: NOW,
        code_factory=lambda prefix: f"{prefix}-FIXED",
        snapshot_loader=lambda *args, **kwargs: valid_snapshot(),
    )
    result = svc.create_manual_booking(
        lead_id=10,
        listing_id=20,
        salesperson_id=30,
        slot_id=40,
        intent_activity_id=55,
        idempotency_key="manual-request-0001",
    )
    assert result.booking_id == 77
    assert state["committed"] is True


def test_shared_service_sql_compiles_with_mysql_dialect():
    from sqlalchemy import text as sql_text
    from sqlalchemy.dialects import mysql

    session = FakeSession()
    book(session)
    for sql, _params in session.calls:
        sql_text(sql).compile(dialect=mysql.dialect())


def test_manual_wrapper_rolls_back_booking_when_audit_insert_fails():
    state = {"committed": False}

    class TransactionSession(FakeSession):
        @contextmanager
        def begin(self):
            try:
                yield self
            except Exception:
                raise
            else:
                state["committed"] = True

    transaction_session = TransactionSession(fail_on="INSERT INTO audit_logs")

    @contextmanager
    def scope():
        yield transaction_session

    svc = TestDriveBookingService(
        session_scope_factory=scope,
        clock=lambda: NOW,
        code_factory=lambda prefix: f"{prefix}-FIXED",
        snapshot_loader=lambda *args, **kwargs: valid_snapshot(),
    )
    with pytest.raises(BookingDatabaseFailure):
        svc.create_manual_booking(
            lead_id=10,
            listing_id=20,
            salesperson_id=30,
            slot_id=40,
            intent_activity_id=55,
            idempotency_key="manual-request-0001",
        )
    sql = "\n".join(item[0] for item in transaction_session.calls)
    assert "INSERT INTO test_drive_bookings" in sql
    assert "INSERT INTO audit_logs" in sql
    assert state["committed"] is False
