"""Approve or reject Savitar proposals and execute approved actions atomically.

The service is the only path from a pending agent proposal to a business write.
It uses the existing MySQL schema and repeats all important checks at decision
 time. It never sends a customer message.
"""
from __future__ import annotations

from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import json
from typing import Any, ContextManager, Literal
from uuid import uuid4

from sqlalchemy import bindparam, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from idatenops.follow_ups.follow_up_permission_rules import (
    FollowUpTaskType,
    evaluate_follow_up_permission,
)
from idatenops.leads.lead_models import ContactPermission
from idatenops.test_drives.booking_service import (
    BookingIdempotencyConflict,
    BookingNotEligible,
    BookingNotFound,
    TestDriveBookingService,
)

SessionScopeFactory = Callable[[], ContextManager[Session]]
Decision = Literal["approve", "reject"]


class ApprovalError(RuntimeError):
    """Base error safe to map to an API response."""


class ProposalNotFound(ApprovalError):
    pass


class InvalidDecision(ApprovalError):
    pass


class ActionExecutionError(ApprovalError):
    pass


class DatabaseOperationFailed(ApprovalError):
    """A database failure prevented the decision transaction from completing."""


@dataclass(frozen=True)
class DecisionResult:
    proposal_id: int
    proposal_status: str
    action_type: str
    business_record_type: str | None = None
    business_record_id: int | None = None
    reason_code: str | None = None
    replayed: bool = False


def _default_session_scope() -> ContextManager[Session]:
    from idatenops.infrastructure.database import get_db_session
    return contextmanager(get_db_session)()


def _utc_naive(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("The service clock must return a timezone-aware datetime")
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def _positive_id(value: int, field: str) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{field} must be a positive integer")


class ProposalApprovalService:
    """Transactional decision service for follow-up tasks and test-drive bookings."""

    def __init__(
        self,
        session_scope_factory: SessionScopeFactory | None = None,
        *,
        clock: Callable[[], datetime] | None = None,
        code_factory: Callable[[str], str] | None = None,
        booking_service: TestDriveBookingService | None = None,
    ) -> None:
        self._session_scope_factory = session_scope_factory or _default_session_scope
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._code_factory = code_factory or (
            lambda prefix: f"{prefix}-{uuid4().hex[:12].upper()}"
        )
        self._booking_service = booking_service or TestDriveBookingService(
            self._session_scope_factory,
            clock=self._clock,
            code_factory=self._code_factory,
        )

    def decide(
        self,
        *,
        proposal_id: int,
        decision: Decision,
        actor_label: str,
        decided_by_user_id: int | None = None,
        tenant_id: int | None = None,
        decision_note: str | None = None,
    ) -> DecisionResult:
        _positive_id(proposal_id, "proposal_id")
        if tenant_id is not None:
            _positive_id(tenant_id, "tenant_id")
        if decision not in {"approve", "reject"}:
            raise InvalidDecision("Decision must be approve or reject")
        actor = actor_label.strip() if isinstance(actor_label, str) else ""
        if not actor or len(actor) > 100:
            raise ValueError("actor_label must contain 1 to 100 characters")
        note = decision_note.strip() if decision_note else None
        if note is not None and len(note) > 500:
            raise ValueError("decision_note cannot exceed 500 characters")
        now = _utc_naive(self._clock())

        try:
            with self._session_scope_factory() as session:
                with session.begin():
                    # Match proposal persistence lock order: agent run first,
                    # then proposal. Filter by tenant_id before acquiring locks
                    # so callers cannot lock or probe another tenant's run.
                    if tenant_id is not None:
                        run_ref = session.execute(
                            text(
                                "SELECT agent_run_id FROM action_proposals "
                                "WHERE action_proposal_id = :proposal_id AND tenant_id = :tenant_id"
                            ),
                            {"proposal_id": proposal_id, "tenant_id": tenant_id},
                        ).first()
                    else:
                        run_ref = session.execute(
                            text("SELECT agent_run_id FROM action_proposals WHERE action_proposal_id = :proposal_id"),
                            {"proposal_id": proposal_id},
                        ).first()
                    if run_ref is None:
                        raise ProposalNotFound("Proposal does not exist")
                    run_lock = session.execute(
                        text("SELECT agent_run_id FROM agent_runs WHERE agent_run_id = :run_id FOR UPDATE"),
                        {"run_id": int(run_ref[0])},
                    ).first()
                    if run_lock is None:
                        raise ActionExecutionError("The proposal's agent run no longer exists")
                    if tenant_id is not None:
                        proposal = session.execute(
                            text("""SELECT * FROM action_proposals
                                   WHERE action_proposal_id = :proposal_id
                                     AND tenant_id = :tenant_id FOR UPDATE"""),
                            {"proposal_id": proposal_id, "tenant_id": tenant_id},
                        ).mappings().first()
                    else:
                        proposal = session.execute(
                            text("""SELECT * FROM action_proposals
                                   WHERE action_proposal_id = :proposal_id FOR UPDATE"""),
                            {"proposal_id": proposal_id},
                        ).mappings().first()
                    if proposal is None:
                        raise ProposalNotFound("Proposal does not exist")
                    if tenant_id is not None and (
                        proposal.get("tenant_id") is None
                        or int(proposal["tenant_id"]) != tenant_id
                    ):
                        raise ProposalNotFound("Proposal does not exist")

                    status = str(proposal["proposal_status"])
                    action_type = str(proposal["action_type"])
                    if status == "approved":
                        if decision == "reject":
                            raise InvalidDecision("Proposal is already approved")
                        existing = self._load_executed_record(session, proposal_id, action_type)
                        if existing is not None:
                            record_type, record_id = existing
                            return DecisionResult(
                                proposal_id, status, action_type, record_type,
                                record_id, replayed=True,
                            )
                        raise ActionExecutionError("Approved proposal has no linked business record")
                    if status != "pending":
                        raise InvalidDecision(f"Proposal is already {status}")

                    if decision == "reject":
                        self._record_decision(
                            session, proposal_id=proposal_id, status="rejected",
                            actor=actor, decided_by_user_id=decided_by_user_id,
                            note=note, now=now,
                        )
                        self._insert_audit(
                            session, proposal=proposal, actor=actor,
                            decided_by_user_id=decided_by_user_id,
                            action_name="proposal_rejected", outcome="success",
                            target_type="action_proposal", target_id=proposal_id,
                            after_state={"proposal_status": "rejected"},
                        )
                        self._insert_trace_event(
                            session, proposal=proposal, status="skipped",
                            output_summary={"lead_id": int(proposal["lead_id"]),
                                            "route": "test_drive" if action_type == "book_test_drive" else "follow_up",
                                            "status": "skipped"},
                        )
                        return DecisionResult(proposal_id, "rejected", action_type)

                    stale_reason = self._validate_and_execute(
                        session, proposal=proposal, actor=actor, note=note, now=now
                    )
                    if stale_reason is not None:
                        final_status = "expired" if stale_reason == "proposal_expired" else "stale"
                        audit_action = "proposal_expired" if final_status == "expired" else "proposal_marked_stale"
                        self._record_decision(
                            session, proposal_id=proposal_id, status=final_status,
                            actor=actor, decided_by_user_id=decided_by_user_id,
                            note=stale_reason, now=now,
                        )
                        self._insert_audit(
                            session, proposal=proposal, actor=actor,
                            decided_by_user_id=decided_by_user_id,
                            action_name=audit_action, outcome="rejected",
                            target_type="action_proposal", target_id=proposal_id,
                            after_state={"proposal_status": final_status, "reason_code": stale_reason},
                        )
                        self._insert_trace_event(
                            session, proposal=proposal, status="failed",
                            output_summary={"lead_id": int(proposal["lead_id"]),
                                            "route": "test_drive" if action_type == "book_test_drive" else "follow_up",
                                            "status": "failed", "error_code": stale_reason},
                        )
                        return DecisionResult(
                            proposal_id, final_status, action_type,
                            reason_code=stale_reason,
                        )

                    # _validate_and_execute inserts the business record and returns
                    # None only after every check and write has succeeded.
                    self._record_decision(
                        session, proposal_id=proposal_id, status="approved",
                        actor=actor, decided_by_user_id=decided_by_user_id,
                        note=note, now=now,
                    )
                    record = self._load_executed_record(session, proposal_id, action_type)
                    if record is None:
                        raise ActionExecutionError("Business record was not found after insert")
                    record_type, record_id = record
                    self._insert_audit(
                        session, proposal=proposal, actor=actor,
                        decided_by_user_id=decided_by_user_id,
                        action_name="proposal_executed", outcome="success",
                        target_type="action_proposal", target_id=proposal_id,
                        after_state={"proposal_status": "approved", "action_type": action_type},
                    )
                    # The shared booking service writes the booking audit row.
                    # Follow-up creation remains owned by this approval service.
                    if action_type == "create_follow_up_task":
                        self._insert_audit(
                            session, proposal=proposal, actor=actor,
                            decided_by_user_id=decided_by_user_id,
                            action_name="follow_up_task_created", outcome="success",
                            target_type=record_type, target_id=record_id,
                            after_state={"source_proposal_id": proposal_id, "status": "created"},
                        )
                    self._insert_trace_event(
                        session, proposal=proposal, status="succeeded",
                        output_summary={"lead_id": int(proposal["lead_id"]),
                                        "route": "test_drive" if action_type == "book_test_drive" else "follow_up",
                                        "status": "succeeded"},
                    )
                    return DecisionResult(
                        proposal_id, "approved", action_type, record_type, record_id
                    )
        except ApprovalError:
            raise
        except IntegrityError as exc:
            raise ActionExecutionError(
                "A duplicate or conflicting business record blocked this action"
            ) from exc
        except SQLAlchemyError as exc:
            raise DatabaseOperationFailed("The database could not complete the decision") from exc

    def _validate_and_execute(
        self, session: Session, *, proposal: Any, actor: str,
        note: str | None, now: datetime,
    ) -> str | None:
        if proposal["expires_at"] <= now:
            return "proposal_expired"
        proposal_tenant_id = (
            int(proposal["tenant_id"])
            if proposal.get("tenant_id") is not None
            else None
        )
        if not self._policy_evidence_is_current(
            session, proposal, now.date(), tenant_id=proposal_tenant_id
        ):
            return "policy_evidence_unavailable"

        if proposal_tenant_id is not None:
            lead = session.execute(
                text("""SELECT l.lead_id, l.tenant_id, l.location_id, l.stage, p.contact_permission
                       FROM sales_leads l JOIN prospects p ON p.prospect_id = l.prospect_id
                       WHERE l.lead_id = :lead_id AND l.tenant_id = :tenant_id FOR UPDATE"""),
                {"lead_id": proposal["lead_id"], "tenant_id": proposal_tenant_id},
            ).mappings().first()
        else:
            lead = session.execute(
                text("""SELECT l.lead_id, l.tenant_id, l.location_id, l.stage, p.contact_permission
                       FROM sales_leads l JOIN prospects p ON p.prospect_id = l.prospect_id
                       WHERE l.lead_id = :lead_id FOR UPDATE"""),
                {"lead_id": proposal["lead_id"]},
            ).mappings().first()
        if lead is None or lead["stage"] in {"won", "lost", "invalid"}:
            return "lead_not_open"
        if proposal_tenant_id is not None and (
            lead.get("tenant_id") is None or proposal_tenant_id != int(lead["tenant_id"])
        ):
            return "tenant_mismatch"

        if proposal["action_type"] == "create_follow_up_task":
            return self._execute_follow_up(
                session, proposal=proposal, lead=lead, actor=actor, note=note, now=now
            )
        if proposal["action_type"] == "book_test_drive":
            return self._execute_test_drive(
                session, proposal=proposal, lead=lead, actor=actor, note=note, now=now
            )
        return "unsupported_action_type"


    @staticmethod
    def _policy_evidence_is_current(
        session: Session,
        proposal: Any,
        as_of,
        *,
        tenant_id: int | None = None,
    ) -> bool:
        """Recheck every cited chunk against approved, effective MySQL policy rows."""
        raw = proposal["policy_citations"]
        if raw is None:
            return False
        try:
            if isinstance(raw, (bytes, bytearray)):
                raw = raw.decode("utf-8")
            citations = json.loads(raw) if isinstance(raw, str) else raw
        except (TypeError, ValueError, UnicodeDecodeError):
            return False
        if not isinstance(citations, list) or not citations:
            return False
        chunk_ids: list[int] = []
        for citation in citations:
            if not isinstance(citation, dict):
                return False
            chunk_id = citation.get("policy_chunk_id")
            if isinstance(chunk_id, bool) or not isinstance(chunk_id, int) or chunk_id <= 0:
                return False
            chunk_ids.append(chunk_id)
        if len(chunk_ids) != len(set(chunk_ids)):
            return False
        if tenant_id is not None:
            stmt = text("""SELECT pc.policy_chunk_id
                   FROM policy_chunks pc
                   JOIN policy_documents pd ON pd.policy_document_id = pc.policy_document_id
                   WHERE pc.policy_chunk_id IN :chunk_ids
                     AND pd.tenant_id = :tenant_id
                     AND LOWER(pd.status) = 'approved'
                     AND (pd.effective_from IS NULL OR pd.effective_from <= :as_of)
                     AND (pd.effective_to IS NULL OR pd.effective_to >= :as_of)
                   ORDER BY pc.policy_chunk_id
                   FOR SHARE""").bindparams(bindparam("chunk_ids", expanding=True))
            params = {"chunk_ids": tuple(chunk_ids), "tenant_id": tenant_id, "as_of": as_of}
        else:
            stmt = text("""SELECT pc.policy_chunk_id
                   FROM policy_chunks pc
                   JOIN policy_documents pd ON pd.policy_document_id = pc.policy_document_id
                   WHERE pc.policy_chunk_id IN :chunk_ids
                     AND LOWER(pd.status) = 'approved'
                     AND (pd.effective_from IS NULL OR pd.effective_from <= :as_of)
                     AND (pd.effective_to IS NULL OR pd.effective_to >= :as_of)
                   ORDER BY pc.policy_chunk_id
                   FOR SHARE""").bindparams(bindparam("chunk_ids", expanding=True))
            params = {"chunk_ids": tuple(chunk_ids), "as_of": as_of}
        rows = session.execute(stmt, params).scalars().all()
        return {int(value) for value in rows} == set(chunk_ids)

    def _execute_follow_up(
        self, session: Session, *, proposal: Any, lead: Any,
        actor: str, note: str | None, now: datetime,
    ) -> str | None:
        assignee_id = proposal["proposed_assignee_team_member_id"]
        due_at = proposal["proposed_due_at"]
        if assignee_id is None or due_at is None or due_at <= now:
            return "follow_up_details_invalid"

        raw_task_type = proposal.get("proposed_task_type")
        try:
            task_type = (
                FollowUpTaskType(raw_task_type)
                if raw_task_type
                else FollowUpTaskType.FOLLOW_UP_REVIEW
            )
            permission = evaluate_follow_up_permission(
                ContactPermission(lead["contact_permission"]),
                task_type,
            )
        except ValueError:
            return "follow_up_task_type_invalid"
        if not permission.allowed:
            return permission.reason_code

        resolved_tenant_id = (
            int(lead["tenant_id"])
            if lead.get("tenant_id") is not None
            else (int(proposal["tenant_id"]) if proposal.get("tenant_id") is not None else None)
        )
        if resolved_tenant_id is not None:
            assignee = session.execute(
                text("""SELECT team_member_id FROM team_members
                       WHERE team_member_id = :assignee_id AND location_id = :location_id
                         AND tenant_id = :tenant_id
                         AND is_active = TRUE FOR UPDATE"""),
                {
                    "assignee_id": assignee_id,
                    "location_id": lead["location_id"],
                    "tenant_id": resolved_tenant_id,
                },
            ).first()
        else:
            assignee = session.execute(
                text("""SELECT team_member_id FROM team_members
                       WHERE team_member_id = :assignee_id AND location_id = :location_id
                         AND is_active = TRUE FOR UPDATE"""),
                {"assignee_id": assignee_id, "location_id": lead["location_id"]},
            ).first()
        if assignee is None:
            return "assignee_not_eligible"

        permission_review_only = task_type is FollowUpTaskType.REVIEW_CONTACT_PERMISSION
        task_title = (
            "Review contact permission"
            if permission_review_only
            else proposal["title"]
        )
        task_instructions = (
            "Review and record the buyer's contact permission. Do not contact the buyer."
            if permission_review_only
            else proposal["task_instructions"] or "Review this lead and decide the next internal step."
        )
        session.execute(
            text("""INSERT INTO follow_up_tasks (
                tenant_id, task_code, lead_id, assigned_team_member_id, source_proposal_id,
                task_type, channel, title, task_instructions, draft_message,
                priority, task_status, due_at, created_origin, idempotency_key
            ) VALUES (
                :tenant_id, :task_code, :lead_id, :assignee_id, :proposal_id,
                'lead_follow_up', :channel, :title, :instructions, NULL,
                :priority, 'open', :due_at, 'approved_agent_proposal', :idempotency_key
            )"""),
            {
                "tenant_id": resolved_tenant_id,
                "task_code": self._code_factory("TASK"),
                "lead_id": proposal["lead_id"],
                "assignee_id": assignee_id,
                "proposal_id": proposal["action_proposal_id"],
                "channel": "unknown" if permission_review_only else (proposal["suggested_channel"] or "unknown"),
                "title": task_title,
                "instructions": task_instructions,
                "priority": proposal["priority"],
                "due_at": due_at,
                "idempotency_key": f"proposal:{proposal['action_proposal_id']}",
            },
        )
        return None

    def _execute_test_drive(
        self, session: Session, *, proposal: Any, lead: Any,
        actor: str, note: str | None, now: datetime,
    ) -> str | None:
        """Delegate every booking check and write to the shared booking service."""
        listing_id = proposal["proposed_listing_id"]
        salesperson_id = proposal["proposed_salesperson_team_member_id"]
        slot_id = proposal["proposed_test_drive_slot_id"]
        intent_activity_id = proposal["test_drive_intent_activity_id"]
        if any(value is None for value in (listing_id, salesperson_id, slot_id, intent_activity_id)):
            return "test_drive_details_invalid"

        try:
            lead_tenant_id = (
                int(lead["tenant_id"]) if lead.get("tenant_id") is not None else None
            )
            self._booking_service.book_in_transaction(
                session,
                lead_id=int(proposal["lead_id"]),
                listing_id=int(listing_id),
                salesperson_id=int(salesperson_id),
                slot_id=int(slot_id),
                intent_activity_id=int(intent_activity_id),
                booking_origin="approved_agent_proposal",
                source_proposal_id=int(proposal["action_proposal_id"]),
                idempotency_key=f"proposal:{proposal['action_proposal_id']}",
                actor_label=actor,
                correlation_uuid=str(proposal["proposal_uuid"]),
                agent_run_id=int(proposal["agent_run_id"]),
                tenant_id=lead_tenant_id,
                now_utc=now.replace(tzinfo=timezone.utc),
            )
        except BookingNotEligible as exc:
            return exc.reason_code
        except BookingNotFound:
            return "booking_resource_not_found"
        except BookingIdempotencyConflict:
            return "booking_idempotency_conflict"
        return None

    @staticmethod
    def _record_decision(
        session: Session, *, proposal_id: int, status: str,
        actor: str, note: str | None, now: datetime,
        decided_by_user_id: int | None = None,
    ) -> None:
        session.execute(
            text("""UPDATE action_proposals
                   SET proposal_status = :status, decision_at = :decision_at,
                       decided_by = :actor, decided_by_user_id = :decided_by_user_id,
                       decision_note = :note
                   WHERE action_proposal_id = :proposal_id AND proposal_status = 'pending'"""),
            {
                "status": status, "decision_at": now, "actor": actor,
                "decided_by_user_id": decided_by_user_id,
                "note": note, "proposal_id": proposal_id,
            },
        )

    @staticmethod
    def _insert_audit(
        session: Session, *, proposal: Any, actor: str,
        action_name: str, outcome: str, target_type: str, target_id: int,
        after_state: dict[str, Any],
        decided_by_user_id: int | None = None,
    ) -> None:
        actor_type = "human" if decided_by_user_id is not None else "operator"
        session.execute(
            text("""INSERT INTO audit_logs (
                tenant_id, agent_run_id, actor_type, actor_label, actor_id,
                action_name, target_type, target_id, action_outcome,
                after_state, correlation_uuid
            ) VALUES (
                :tenant_id, :agent_run_id, :actor_type, :actor, :actor_id,
                :action_name, :target_type, :target_id, :outcome,
                :after_state, :correlation_uuid
            )"""),
            {
                "tenant_id": int(proposal["tenant_id"]) if proposal.get("tenant_id") is not None else None,
                "agent_run_id": proposal["agent_run_id"],
                "actor_type": actor_type,
                "actor": actor,
                "actor_id": str(decided_by_user_id) if decided_by_user_id is not None else None,
                "action_name": action_name,
                "target_type": target_type,
                "target_id": target_id,
                "outcome": outcome,
                "after_state": json.dumps(after_state, separators=(",", ":")),
                "correlation_uuid": proposal["proposal_uuid"],
            },
        )


    @staticmethod
    def _insert_trace_event(
        session: Session, *, proposal: Any, status: str,
        output_summary: dict[str, Any],
    ) -> None:
        """Append a safe event while serializing sequence allocation per run."""
        run_id = int(proposal["agent_run_id"])
        session.execute(
            text("SELECT agent_run_id FROM agent_runs WHERE agent_run_id = :run_id FOR UPDATE"),
            {"run_id": run_id},
        ).first()
        next_sequence = session.execute(
            text("""SELECT COALESCE(MAX(event_sequence), 0) + 1
                   FROM agent_run_events WHERE agent_run_id = :run_id"""),
            {"run_id": run_id},
        ).scalar_one()
        session.execute(
            text("""INSERT INTO agent_run_events (
                agent_run_id, event_sequence, event_type, component_name,
                event_status, output_summary
            ) VALUES (
                :run_id, :sequence, 'action_execution', 'proposal_approval_service',
                :status, :output_summary
            )"""),
            {
                "run_id": run_id,
                "sequence": int(next_sequence),
                "status": status,
                "output_summary": json.dumps(output_summary, separators=(",", ":")),
            },
        )

    @staticmethod
    def _load_executed_record(
        session: Session, proposal_id: int, action_type: str
    ) -> tuple[str, int] | None:
        if action_type == "create_follow_up_task":
            row = session.execute(
                text("SELECT follow_up_task_id FROM follow_up_tasks WHERE source_proposal_id = :proposal_id"),
                {"proposal_id": proposal_id},
            ).first()
            return ("follow_up_task", int(row[0])) if row else None
        row = session.execute(
            text("SELECT test_drive_booking_id FROM test_drive_bookings WHERE source_proposal_id = :proposal_id"),
            {"proposal_id": proposal_id},
        ).first()
        return ("test_drive_booking", int(row[0])) if row else None
