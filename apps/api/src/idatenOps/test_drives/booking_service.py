"""Shared transactional execution service for every test-drive booking path.

Manual operator bookings and human-approved Savitar proposals call the same
method. Callers own the transaction; this service never commits an existing
transaction and never sends customer communications.
"""
from __future__ import annotations

from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import inspect
import json
from typing import Any, ContextManager, Literal
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from idatenops.test_drives.booking_snapshot_repository import (
    load_booking_eligibility_snapshot,
)
from idatenops.test_drives.test_drive_booking_eligibility import (
    BookingBlockerCode,
    BookingPolicy,
    EligibilityBlocker,
    TestDriveEligibilityResult,
    evaluate_test_drive_eligibility,
)

SessionScopeFactory = Callable[[], ContextManager[Session]]
BookingOrigin = Literal["operator", "approved_agent_proposal"]


class BookingExecutionError(RuntimeError):
    """Base error for a booking that could not be created."""


class BookingNotFound(BookingExecutionError):
    """A lead, vehicle, salesperson or slot does not exist."""


class BookingNotEligible(BookingExecutionError):
    """Current deterministic rules block the requested booking."""

    def __init__(self, result: TestDriveEligibilityResult) -> None:
        self.result = result
        self.reason_code = (
            result.blockers[0].code.value if result.blockers else "booking_not_eligible"
        )
        self.blockers = tuple(blocker.code.value for blocker in result.blockers)
        super().__init__(self.reason_code)


class BookingIdempotencyConflict(BookingExecutionError):
    """An idempotency key was reused for a different booking request."""


class BookingDatabaseFailure(BookingExecutionError):
    """MySQL could not complete the booking transaction."""


@dataclass(frozen=True, slots=True)
class BookingResult:
    booking_id: int
    booking_code: str | None
    booking_status: str
    booking_origin: str
    replayed: bool = False


def _default_session_scope() -> ContextManager[Session]:
    from idatenops.infrastructure.database import get_db_session

    return contextmanager(get_db_session)()


def _positive_id(value: int, field_name: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{field_name} must be a positive integer")


def _utc_aware(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("now_utc must be timezone-aware")
    return value.astimezone(timezone.utc)


class TestDriveBookingService:
    """Execute manual and approved-agent bookings through one code path."""

    __test__ = False

    def __init__(
        self,
        session_scope_factory: SessionScopeFactory | None = None,
        *,
        clock: Callable[[], datetime] | None = None,
        code_factory: Callable[[str], str] | None = None,
        snapshot_loader: Callable[..., Any] | None = None,
        policy: BookingPolicy | None = None,
    ) -> None:
        self._session_scope_factory = session_scope_factory or _default_session_scope
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._code_factory = code_factory or (
            lambda prefix: f"{prefix}-{uuid4().hex[:12].upper()}"
        )
        self._snapshot_loader = snapshot_loader or load_booking_eligibility_snapshot
        self._policy = policy or BookingPolicy()

    def create_manual_booking(
        self,
        *,
        lead_id: int,
        listing_id: int,
        salesperson_id: int,
        slot_id: int,
        intent_activity_id: int,
        idempotency_key: str,
        actor_label: str = "local_operator",
    ) -> BookingResult:
        """Create an operator booking inside a new MySQL transaction."""
        try:
            with self._session_scope_factory() as session:
                with session.begin():
                    return self.book_in_transaction(
                        session,
                        lead_id=lead_id,
                        listing_id=listing_id,
                        salesperson_id=salesperson_id,
                        slot_id=slot_id,
                        intent_activity_id=intent_activity_id,
                        booking_origin="operator",
                        source_proposal_id=None,
                        idempotency_key=idempotency_key,
                        actor_label=actor_label,
                        correlation_uuid=str(uuid4()),
                    )
        except BookingExecutionError:
            raise
        except IntegrityError as exc:
            raise BookingIdempotencyConflict(
                "A duplicate or conflicting booking blocked this request."
            ) from exc
        except SQLAlchemyError as exc:
            raise BookingDatabaseFailure(
                "MySQL could not complete the booking. No success was recorded."
            ) from exc

    def book_in_transaction(
        self,
        session: Session,
        *,
        lead_id: int,
        listing_id: int,
        salesperson_id: int,
        slot_id: int,
        intent_activity_id: int,
        booking_origin: BookingOrigin,
        source_proposal_id: int | None,
        idempotency_key: str,
        actor_label: str,
        correlation_uuid: str,
        agent_run_id: int | None = None,
        tenant_id: int | None = None,
        now_utc: datetime | None = None,
    ) -> BookingResult:
        """Validate and insert a booking without opening or committing a transaction.

        The caller must already be inside ``session.begin()``. All paths lock
        the lead first, then slot, listing and salesperson, in that exact order.
        """
        for field_name, value in (
            ("lead_id", lead_id),
            ("listing_id", listing_id),
            ("salesperson_id", salesperson_id),
            ("slot_id", slot_id),
            ("intent_activity_id", intent_activity_id),
        ):
            _positive_id(value, field_name)
        if booking_origin not in {"operator", "approved_agent_proposal"}:
            raise ValueError("Unsupported booking_origin")
        if booking_origin == "approved_agent_proposal":
            _positive_id(source_proposal_id, "source_proposal_id")
            if idempotency_key != f"proposal:{source_proposal_id}":
                raise ValueError("Agent booking idempotency key must match its proposal ID")
        elif source_proposal_id is not None:
            raise ValueError("Manual bookings cannot reference an agent proposal")
        if not isinstance(idempotency_key, str) or not idempotency_key.strip() or len(idempotency_key) > 128:
            raise ValueError("idempotency_key must contain 1 to 128 characters")
        actor = actor_label.strip() if isinstance(actor_label, str) else ""
        if not actor or len(actor) > 100:
            raise ValueError("actor_label must contain 1 to 100 characters")
        if not isinstance(correlation_uuid, str) or len(correlation_uuid) != 36:
            raise ValueError("correlation_uuid must be a UUID string")
        try:
            UUID(correlation_uuid)
        except ValueError as exc:
            raise ValueError("correlation_uuid must be a valid UUID string") from exc
        if agent_run_id is not None:
            _positive_id(agent_run_id, "agent_run_id")
        if tenant_id is not None:
            _positive_id(tenant_id, "tenant_id")

        # Do not store the caller's raw manual idempotency key.
        stored_idempotency_key = (
            hashlib.sha256(idempotency_key.strip().encode("utf-8")).hexdigest()
            if booking_origin == "operator"
            else idempotency_key
        )
        now = _utc_aware(now_utc or self._clock())

        if tenant_id is not None:
            lead = session.execute(
                text("""SELECT l.lead_id, l.tenant_id, l.location_id, l.stage, p.contact_permission
                       FROM sales_leads AS l
                       JOIN prospects AS p ON p.prospect_id = l.prospect_id
                       WHERE l.lead_id = :lead_id AND l.tenant_id = :tenant_id
                       FOR UPDATE"""),
                {"lead_id": lead_id, "tenant_id": tenant_id},
            ).mappings().first()
        else:
            lead = session.execute(
                text("""SELECT l.lead_id, l.tenant_id, l.location_id, l.stage, p.contact_permission
                       FROM sales_leads AS l
                       JOIN prospects AS p ON p.prospect_id = l.prospect_id
                       WHERE l.lead_id = :lead_id
                       FOR UPDATE"""),
                {"lead_id": lead_id},
            ).mappings().first()
        if lead is None:
            raise BookingNotFound(f"Lead {lead_id} was not found.")
        lead_tenant_id = int(lead["tenant_id"]) if lead.get("tenant_id") is not None else None
        if tenant_id is not None and lead_tenant_id != tenant_id:
            raise BookingNotFound(f"Lead {lead_id} was not found.")
        resolved_tenant_id = lead_tenant_id


        # A repeated request with the same key returns its original booking.
        if resolved_tenant_id is not None:
            existing = session.execute(
                text("""SELECT test_drive_booking_id, booking_code, booking_status,
                              booking_origin, lead_id, listing_id,
                              assigned_team_member_id, test_drive_slot_id,
                              source_proposal_id
                       FROM test_drive_bookings
                       WHERE idempotency_key = :idempotency_key
                         AND tenant_id = :tenant_id
                       FOR UPDATE"""),
                {"idempotency_key": stored_idempotency_key, "tenant_id": resolved_tenant_id},
            ).mappings().first()
        else:
            existing = session.execute(
                text("""SELECT test_drive_booking_id, booking_code, booking_status,
                              booking_origin, lead_id, listing_id,
                              assigned_team_member_id, test_drive_slot_id,
                              source_proposal_id
                       FROM test_drive_bookings
                       WHERE idempotency_key = :idempotency_key
                       FOR UPDATE"""),
                {"idempotency_key": stored_idempotency_key},
            ).mappings().first()
        if existing is not None:
            same_request = (
                int(existing["lead_id"]) == lead_id
                and int(existing["listing_id"]) == listing_id
                and int(existing["assigned_team_member_id"]) == salesperson_id
                and int(existing["test_drive_slot_id"]) == slot_id
                and existing["booking_origin"] == booking_origin
                and existing["source_proposal_id"] == source_proposal_id
            )
            if not same_request:
                raise BookingIdempotencyConflict(
                    "This idempotency key already belongs to a different booking request."
                )
            if resolved_tenant_id is not None:
                audit_row = session.execute(
                    text("""SELECT after_state FROM audit_logs
                           WHERE target_type = 'test_drive_booking'
                             AND target_id = :booking_id
                             AND tenant_id = :tenant_id
                             AND action_name = 'test_drive_booking_created'
                           ORDER BY audit_log_id DESC LIMIT 1"""),
                    {
                        "booking_id": int(existing["test_drive_booking_id"]),
                        "tenant_id": resolved_tenant_id,
                    },
                ).mappings().first()
            else:
                audit_row = session.execute(
                    text("""SELECT after_state FROM audit_logs
                           WHERE target_type = 'test_drive_booking'
                             AND target_id = :booking_id
                             AND action_name = 'test_drive_booking_created'
                           ORDER BY audit_log_id DESC LIMIT 1"""),
                    {"booking_id": int(existing["test_drive_booking_id"])},
                ).mappings().first()
            if audit_row is None:
                raise BookingIdempotencyConflict(
                    "The original booking has no matching audit record."
                )
            raw_after_state = audit_row["after_state"]
            if isinstance(raw_after_state, (bytes, bytearray)):
                raw_after_state = raw_after_state.decode("utf-8")
            try:
                after_state = (
                    json.loads(raw_after_state)
                    if isinstance(raw_after_state, str)
                    else raw_after_state
                )
            except (TypeError, ValueError, UnicodeDecodeError) as exc:
                raise BookingIdempotencyConflict(
                    "The original booking audit record is invalid."
                ) from exc
            if not isinstance(after_state, dict) or after_state.get("intent_activity_id") != intent_activity_id:
                raise BookingIdempotencyConflict(
                    "This idempotency key was reused with a different intent activity."
                )
            return BookingResult(
                booking_id=int(existing["test_drive_booking_id"]),
                booking_code=existing["booking_code"],
                booking_status=str(existing["booking_status"]),
                booking_origin=str(existing["booking_origin"]),
                replayed=True,
            )

        # Shared lock order: slot -> vehicle listing -> salesperson.
        # The lead row is locked first by both manual and proposal paths.
        if resolved_tenant_id is not None:
            locked_slot = session.execute(
                text("SELECT test_drive_slot_id FROM test_drive_slots WHERE test_drive_slot_id = :slot_id AND tenant_id = :tenant_id FOR UPDATE"),
                {"slot_id": slot_id, "tenant_id": resolved_tenant_id},
            ).first()
            if locked_slot is None:
                raise BookingNotFound(f"Test-drive slot {slot_id} was not found.")

            locked_listing = session.execute(
                text("SELECT listing_id FROM vehicle_listings WHERE listing_id = :listing_id AND tenant_id = :tenant_id FOR UPDATE"),
                {"listing_id": listing_id, "tenant_id": resolved_tenant_id},
            ).first()
            if locked_listing is None:
                raise BookingNotFound(f"Vehicle listing {listing_id} was not found.")

            locked_salesperson = session.execute(
                text("SELECT team_member_id FROM team_members WHERE team_member_id = :salesperson_id AND tenant_id = :tenant_id FOR UPDATE"),
                {"salesperson_id": salesperson_id, "tenant_id": resolved_tenant_id},
            ).first()
            if locked_salesperson is None:
                raise BookingNotFound(f"Salesperson {salesperson_id} was not found.")

            session.execute(
                text("""SELECT lead_activity_id
                       FROM lead_activities
                       WHERE lead_id = :lead_id
                         AND tenant_id = :tenant_id
                         AND activity_type IN ('test_drive_requested', 'test_drive_request_withdrawn')
                       ORDER BY occurred_at, lead_activity_id
                       FOR UPDATE"""),
                {"lead_id": lead_id, "tenant_id": resolved_tenant_id},
            ).all()
        else:
            locked_slot = session.execute(
                text("SELECT test_drive_slot_id FROM test_drive_slots WHERE test_drive_slot_id = :slot_id FOR UPDATE"),
                {"slot_id": slot_id},
            ).first()
            if locked_slot is None:
                raise BookingNotFound(f"Test-drive slot {slot_id} was not found.")

            locked_listing = session.execute(
                text("SELECT listing_id FROM vehicle_listings WHERE listing_id = :listing_id FOR UPDATE"),
                {"listing_id": listing_id},
            ).first()
            if locked_listing is None:
                raise BookingNotFound(f"Vehicle listing {listing_id} was not found.")

            locked_salesperson = session.execute(
                text("SELECT team_member_id FROM team_members WHERE team_member_id = :salesperson_id FOR UPDATE"),
                {"salesperson_id": salesperson_id},
            ).first()
            if locked_salesperson is None:
                raise BookingNotFound(f"Salesperson {salesperson_id} was not found.")

            session.execute(
                text("""SELECT lead_activity_id
                       FROM lead_activities
                       WHERE lead_id = :lead_id
                         AND activity_type IN ('test_drive_requested', 'test_drive_request_withdrawn')
                       ORDER BY occurred_at, lead_activity_id
                       FOR UPDATE"""),
                {"lead_id": lead_id},
            ).all()

        loader_kwargs: dict[str, object] = {
            "lead_id": lead_id,
            "listing_id": listing_id,
            "salesperson_id": salesperson_id,
            "slot_id": slot_id,
        }
        try:
            sig = inspect.signature(self._snapshot_loader)
            if "tenant_id" in sig.parameters:
                loader_kwargs["tenant_id"] = resolved_tenant_id
        except (TypeError, ValueError):
            pass

        try:
            snapshot = self._snapshot_loader(session, **loader_kwargs)
        except LookupError as exc:
            raise BookingNotFound(str(exc)) from exc

        result = evaluate_test_drive_eligibility(
            snapshot,
            now_utc=now,
            policy=self._policy,
        )
        if not result.eligible:
            raise BookingNotEligible(result)
        if result.matched_request_activity_id != intent_activity_id:
            raise BookingNotEligible(
                result.model_copy(
                    update={
                        "eligible": False,
                        "blockers": result.blockers + (
                            EligibilityBlocker(
                                code=BookingBlockerCode.MISSING_INBOUND_REQUEST,
                                message=(
                                    "The supplied intent activity is not the latest "
                                    "valid test-drive request."
                                ),
                            ),
                        ),
                    }
                )
            )

        booking_code = self._code_factory("BOOK")
        insert_result = session.execute(
            text("""INSERT INTO test_drive_bookings (
                    tenant_id, booking_code, location_id, lead_id, listing_id,
                    assigned_team_member_id, test_drive_slot_id, source_proposal_id,
                    booking_origin, booking_status, customer_confirmation_status,
                    idempotency_key
                ) VALUES (
                    :tenant_id, :booking_code, :location_id, :lead_id, :listing_id,
                    :salesperson_id, :slot_id, :source_proposal_id,
                    :booking_origin, 'scheduled', 'not_recorded', :idempotency_key
                )"""),
            {
                "tenant_id": resolved_tenant_id,
                "booking_code": booking_code,
                "location_id": int(lead["location_id"]),
                "lead_id": lead_id,
                "listing_id": listing_id,
                "salesperson_id": salesperson_id,
                "slot_id": slot_id,
                "source_proposal_id": source_proposal_id,
                "booking_origin": booking_origin,
                "idempotency_key": stored_idempotency_key,
            },
        )
        booking_id = getattr(insert_result, "lastrowid", None)
        if isinstance(booking_id, bool) or not isinstance(booking_id, int) or booking_id <= 0:
            raise BookingExecutionError("MySQL did not return a valid booking ID.")

        self._insert_booking_audit(
            session,
            tenant_id=resolved_tenant_id,
            booking_id=booking_id,
            lead_id=lead_id,
            listing_id=listing_id,
            salesperson_id=salesperson_id,
            slot_id=slot_id,
            booking_origin=booking_origin,
            source_proposal_id=source_proposal_id,
            intent_activity_id=intent_activity_id,
            actor_label=actor,
            correlation_uuid=correlation_uuid,
            agent_run_id=agent_run_id,
        )

        return BookingResult(
            booking_id=booking_id,
            booking_code=booking_code,
            booking_status="scheduled",
            booking_origin=booking_origin,
            replayed=False,
        )

    @staticmethod
    def _insert_booking_audit(
        session: Session,
        *,
        tenant_id: int | None = None,
        booking_id: int,
        lead_id: int,
        listing_id: int,
        salesperson_id: int,
        slot_id: int,
        booking_origin: str,
        source_proposal_id: int | None,
        intent_activity_id: int,
        actor_label: str,
        correlation_uuid: str,
        agent_run_id: int | None,
    ) -> None:
        session.execute(
            text("""INSERT INTO audit_logs (
                    tenant_id, agent_run_id, actor_type, actor_label, action_name,
                    target_type, target_id, action_outcome, after_state,
                    correlation_uuid
                ) VALUES (
                    :tenant_id, :agent_run_id, 'operator', :actor_label, 'test_drive_booking_created',
                    'test_drive_booking', :booking_id, 'success', :after_state,
                    :correlation_uuid
                )"""),
            {
                "tenant_id": tenant_id,
                "agent_run_id": agent_run_id,
                "actor_label": actor_label,
                "booking_id": booking_id,
                "after_state": json.dumps(
                    {
                        "lead_id": lead_id,
                        "listing_id": listing_id,
                        "salesperson_id": salesperson_id,
                        "slot_id": slot_id,
                        "booking_origin": booking_origin,
                        "source_proposal_id": source_proposal_id,
                        "intent_activity_id": intent_activity_id,
                    },
                    separators=(",", ":"),
                ),
                "correlation_uuid": correlation_uuid,
            },
        )
