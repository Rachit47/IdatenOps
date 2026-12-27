"""MySQL persistence adapter for pending Agent Savitar proposals.

This adapter maps to the existing action_proposals table. It creates only a
pending proposal. It never approves, rejects, books, assigns, or contacts anyone.
"""
from __future__ import annotations
import json
import logging
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Callable, ContextManager
from uuid import NAMESPACE_URL, UUID, uuid5
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session
from idatenops.agent.proposal_models import ActionProposalDraft

logger = logging.getLogger(__name__)

class ProposalPersistenceError(RuntimeError):
    """Safe failure raised when a pending proposal cannot be stored."""

class ProposalIdempotencyConflict(ProposalPersistenceError):
    """An idempotency key already exists for a different proposal payload."""

SessionScopeFactory = Callable[[], ContextManager[Session]]
ExpiryProvider = Callable[[], datetime]

def _default_session_scope() -> ContextManager[Session]:
    from idatenops.infrastructure.database import get_db_session
    return contextmanager(get_db_session)()

def _to_mysql_utc(value: datetime, *, field_name: str) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} must be timezone-aware")
    return value.astimezone(timezone.utc).replace(tzinfo=None)

def _decode_json(value):
    if value is None:
        return None
    if isinstance(value, (dict, list)):
        return value
    if isinstance(value, (bytes, bytearray)):
        value = value.decode("utf-8")
    if isinstance(value, str):
        return json.loads(value)
    return value

class MySQLProposalDraftStore:
    """Persist pending proposals using the approved MySQL schema.

    The unique idempotency key is deterministic per run and lead. If a graph
    node is replayed, the same proposal ID is returned only when the stored
    proposal matches the new payload. A changed payload under the same key is
    treated as a conflict, not silently accepted.
    """
    def __init__(
        self,
        session_scope_factory: SessionScopeFactory | None = None,
        *,
        expires_at_provider: ExpiryProvider,
    ) -> None:
        self._session_scope_factory = session_scope_factory or _default_session_scope
        self._expires_at_provider = expires_at_provider

    def save_draft(
        self,
        *,
        agent_run_id: int,
        lead_id: int,
        run_uuid: str,
        draft: ActionProposalDraft,
        verified_policy_chunk_ids: tuple[int, ...],
    ) -> int:
        if isinstance(agent_run_id, bool) or not isinstance(agent_run_id, int) or agent_run_id <= 0:
            raise ValueError("agent_run_id must be a positive integer")
        if isinstance(lead_id, bool) or not isinstance(lead_id, int) or lead_id <= 0:
            raise ValueError("lead_id must be a positive integer")
        try:
            parsed_run_uuid = UUID(run_uuid)
        except (ValueError, TypeError, AttributeError):
            raise ValueError("run_uuid must be a valid UUID") from None

        expires_at = _to_mysql_utc(
            self._expires_at_provider(), field_name="expires_at"
        )
        now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
        if expires_at <= now_utc:
            raise ValueError("Proposal expiry must be in the future")

        idempotency_key = f"savitar:{parsed_run_uuid}:{lead_id}"
        proposal_uuid = str(uuid5(NAMESPACE_URL, idempotency_key))
        values = self._build_values(
            agent_run_id=agent_run_id,
            lead_id=lead_id,
            proposal_uuid=proposal_uuid,
            idempotency_key=idempotency_key,
            expires_at=expires_at,
            draft=draft,
            verified_policy_chunk_ids=verified_policy_chunk_ids,
        )
        try:
            return self._insert_or_get(values, run_uuid=str(parsed_run_uuid), agent_run_id=agent_run_id)
        except IntegrityError:
            # A concurrent insert may win after our initial idempotency read.
            existing = self._load_existing(idempotency_key)
            if existing is None:
                raise ProposalPersistenceError("Proposal insert conflicted with a database constraint") from None
            return self._existing_id_or_conflict(existing, values)
        except SQLAlchemyError as exc:
            logger.warning("Pending proposal persistence failed for run %s", parsed_run_uuid)
            raise ProposalPersistenceError("Could not persist the pending proposal") from exc

    @staticmethod
    def _build_values(*, agent_run_id: int, lead_id: int, proposal_uuid: str,
                      idempotency_key: str, expires_at: datetime,
                      draft: ActionProposalDraft,
                      verified_policy_chunk_ids: tuple[int, ...]) -> dict[str, object]:
        due_at = None
        if draft.task_due_at_utc is not None:
            parsed_due = datetime.fromisoformat(draft.task_due_at_utc.replace("Z", "+00:00"))
            due_at = _to_mysql_utc(parsed_due, field_name="task_due_at_utc")

        is_follow_up = draft.action_type == "create_follow_up_task"
        title = draft.task_title if is_follow_up else f"Test-drive proposal for lead {lead_id}"
        instructions = (draft.task_description or draft.rationale) if is_follow_up else draft.rationale
        evidence_refs = [
            {"type": "lead_activity", "lead_activity_id": activity_id}
            for activity_id in draft.supporting_activity_ids
        ]
        policy_citations = [
            {"policy_chunk_id": chunk_id}
            for chunk_id in verified_policy_chunk_ids
            if chunk_id in set(draft.policy_chunk_ids)
        ]
        return {
            "proposal_uuid": proposal_uuid,
            "agent_run_id": agent_run_id,
            "lead_id": lead_id,
            "action_type": draft.action_type,
            "proposed_task_type": None,
            "title": title,
            "task_instructions": instructions,
            "suggested_channel": "unknown",
            "draft_message": None,
            "proposed_assignee_team_member_id": draft.assignee_id,
            "proposed_due_at": due_at,
            "proposed_listing_id": draft.listing_id,
            "proposed_salesperson_team_member_id": draft.salesperson_id,
            "proposed_test_drive_slot_id": draft.slot_id,
            "test_drive_intent_activity_id": draft.test_drive_intent_activity_id,
            "priority": "normal",
            "evidence_refs": json.dumps(evidence_refs, separators=(",", ":")),
            "policy_citations": json.dumps(policy_citations, separators=(",", ":")),
            "proposal_status": "pending",
            "idempotency_key": idempotency_key,
            "expires_at": expires_at,
        }

    def _insert_or_get(self, values: dict[str, object], *, run_uuid: str,
                       agent_run_id: int) -> int:
        with self._session_scope_factory() as session:
            with session.begin():
                run_row = session.execute(
                    text("SELECT run_uuid, tenant_id FROM agent_runs WHERE agent_run_id = :agent_run_id FOR UPDATE"),
                    {"agent_run_id": agent_run_id},
                ).mappings().first()
                if run_row is None or str(run_row["run_uuid"]) != run_uuid:
                    raise ProposalPersistenceError("Agent run reference is invalid")
                run_tenant_id = (
                    int(run_row["tenant_id"])
                    if run_row.get("tenant_id") is not None
                    else None
                )
                if run_tenant_id is not None:
                    lead_tenant = session.execute(
                        text("SELECT tenant_id FROM sales_leads WHERE lead_id = :lead_id"),
                        {"lead_id": values["lead_id"]},
                    ).first()
                    if (
                        lead_tenant is None
                        or lead_tenant[0] is None
                        or int(lead_tenant[0]) != run_tenant_id
                    ):
                        raise ProposalPersistenceError("Lead does not belong to the agent run tenant")
                existing = session.execute(
                    text("""SELECT action_proposal_id, action_type, lead_id, title, task_instructions,
                                  proposed_assignee_team_member_id, proposed_due_at,
                                  proposed_listing_id, proposed_salesperson_team_member_id,
                                  proposed_test_drive_slot_id, test_drive_intent_activity_id,
                                  evidence_refs, policy_citations
                           FROM action_proposals WHERE idempotency_key = :idempotency_key FOR UPDATE"""),
                    {"idempotency_key": values["idempotency_key"]},
                ).mappings().first()
                if existing is not None:
                    return self._existing_id_or_conflict(existing, values)
                insert_values = {
                    **values,
                    "tenant_id": run_tenant_id,
                }
                result = session.execute(
                    text("""INSERT INTO action_proposals (
                        tenant_id, proposal_uuid, agent_run_id, lead_id, action_type,
                        proposed_task_type, title, task_instructions, suggested_channel,
                        draft_message, proposed_assignee_team_member_id, proposed_due_at,
                        proposed_listing_id, proposed_salesperson_team_member_id,
                        proposed_test_drive_slot_id, test_drive_intent_activity_id,
                        priority, evidence_refs, policy_citations, proposal_status,
                        idempotency_key, expires_at
                    ) VALUES (
                        :tenant_id, :proposal_uuid, :agent_run_id, :lead_id, :action_type,
                        :proposed_task_type, :title, :task_instructions, :suggested_channel,
                        :draft_message, :proposed_assignee_team_member_id, :proposed_due_at,
                        :proposed_listing_id, :proposed_salesperson_team_member_id,
                        :proposed_test_drive_slot_id, :test_drive_intent_activity_id,
                        :priority, :evidence_refs, :policy_citations, :proposal_status,
                        :idempotency_key, :expires_at
                    )"""),
                    insert_values,
                )
                proposal_id = result.lastrowid
                if isinstance(proposal_id, bool) or not isinstance(proposal_id, int) or proposal_id <= 0:
                    raise ProposalPersistenceError("MySQL did not return an action proposal ID")
                return proposal_id

    def _load_existing(self, idempotency_key: str):
        with self._session_scope_factory() as session:
            row = session.execute(
                text("""SELECT action_proposal_id, action_type, lead_id, title, task_instructions,
                              proposed_assignee_team_member_id, proposed_due_at,
                              proposed_listing_id, proposed_salesperson_team_member_id,
                              proposed_test_drive_slot_id, test_drive_intent_activity_id,
                              evidence_refs, policy_citations
                       FROM action_proposals WHERE idempotency_key = :idempotency_key"""),
                {"idempotency_key": idempotency_key},
            ).mappings().first()
            return row

    @staticmethod
    def _existing_id_or_conflict(existing, values: dict[str, object]) -> int:
        comparable = (
            "action_type", "lead_id", "title", "task_instructions",
            "proposed_assignee_team_member_id", "proposed_due_at",
            "proposed_listing_id", "proposed_salesperson_team_member_id",
            "proposed_test_drive_slot_id", "test_drive_intent_activity_id",
        )
        for key in comparable:
            if existing[key] != values[key]:
                raise ProposalIdempotencyConflict("A different proposal already uses this run idempotency key")
        for key in ("evidence_refs", "policy_citations"):
            if _decode_json(existing[key]) != _decode_json(values[key]):
                raise ProposalIdempotencyConflict("A different proposal already uses this run idempotency key")
        proposal_id = existing["action_proposal_id"]
        if isinstance(proposal_id, bool) or not isinstance(proposal_id, int) or proposal_id <= 0:
            raise ProposalPersistenceError("Stored action proposal ID is invalid")
        return proposal_id
