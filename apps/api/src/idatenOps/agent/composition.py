"""Build the concrete application dependencies used by Agent Savitar.

This module is the composition root for the proposal path. It connects the
existing MySQL context provider, activity evidence loader, policy retriever,
Ollama adapter and pending-proposal store. It does not add business rules or
execute approved actions.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from typing import Callable, ContextManager

from sqlalchemy import bindparam, text
from sqlalchemy.orm import Session

from idatenops.agent.models import LeadIntent
from idatenops.agent.proposal_graph import ProposalGraphDependencies
from idatenops.agent.proposal_repository import MySQLProposalDraftStore
from idatenops.infrastructure.llm_provider import LLMProvider, OllamaProvider
from idatenops.infrastructure.settings import AppSettings, get_settings
from idatenops.knowledge.runtime import PolicyKnowledgeRuntime
from idatenops.leads.proposal_context_provider import MySQLProposalContextProvider


SessionScopeFactory = Callable[[], ContextManager[Session]]


_ACTIVITY_SUMMARY_QUERY = text(
    """
    SELECT lead_activity_id, lead_id, activity_type, direction,
           occurred_at, summary_text, unstructured_note
    FROM lead_activities
    WHERE lead_id = :lead_id
      AND lead_activity_id IN :activity_ids
    ORDER BY occurred_at ASC, lead_activity_id ASC
    """
).bindparams(bindparam("activity_ids", expanding=True))


class MySQLActivitySummaryLoader:
    """Load only the selected activity rows for a bounded model prompt.

    The returned text is untrusted evidence. It is never used as a source of
    IDs, permissions, inventory status or booking eligibility.
    """

    MAX_ACTIVITY_IDS = 20
    MAX_SUMMARY_CHARS = 6_000
    MAX_NOTE_CHARS_PER_ACTIVITY = 1_000

    def __init__(self, session_scope_factory: SessionScopeFactory) -> None:
        self._session_scope_factory = session_scope_factory

    def load_summary(self, *, lead_id: int, activity_ids: tuple[int, ...]) -> str:
        if isinstance(lead_id, bool) or not isinstance(lead_id, int) or lead_id <= 0:
            raise ValueError("lead_id must be a positive integer")
        if not activity_ids or len(activity_ids) > self.MAX_ACTIVITY_IDS:
            raise ValueError("activity_ids must contain between 1 and 20 IDs")
        if any(
            isinstance(value, bool) or not isinstance(value, int) or value <= 0
            for value in activity_ids
        ):
            raise ValueError("activity_ids must contain positive integers")
        if len(activity_ids) != len(set(activity_ids)):
            raise ValueError("activity_ids must be unique")

        with self._session_scope_factory() as session:
            rows = session.execute(
                _ACTIVITY_SUMMARY_QUERY,
                {"lead_id": lead_id, "activity_ids": activity_ids},
            ).mappings().all()

        by_id = {int(row["lead_activity_id"]): row for row in rows}
        if (
            len(rows) != len(activity_ids)
            or len(by_id) != len(activity_ids)
            or set(by_id) != set(activity_ids)
            or any(int(row["lead_id"]) != lead_id for row in rows)
        ):
            raise ValueError("One or more selected activities do not belong to this lead")

        blocks: list[str] = []
        for activity_id in activity_ids:
            row = by_id[activity_id]
            summary = str(row["summary_text"] or "")[:1_000]
            note_value = row["unstructured_note"]
            note = str(note_value)[: self.MAX_NOTE_CHARS_PER_ACTIVITY] if note_value else ""
            occurred_at = row["occurred_at"]
            blocks.append(
                "\n".join(
                    (
                        f"Activity ID: {activity_id}",
                        f"Type: {row['activity_type']}",
                        f"Direction: {row['direction']}",
                        f"Occurred at: {occurred_at.isoformat() if hasattr(occurred_at, 'isoformat') else str(occurred_at)}",
                        f"Recorded summary: {summary}",
                        f"Recorded note: {note}",
                    )
                )
            )

        combined = "\n\n".join(blocks)
        return combined[: self.MAX_SUMMARY_CHARS]


def build_policy_question(
    *, lead_id: int, intent: LeadIntent, activity_ids: tuple[int, ...]
) -> tuple[str, date]:
    """Build a fixed policy search query from typed intent, not free text."""
    if (
        isinstance(lead_id, bool)
        or not isinstance(lead_id, int)
        or lead_id <= 0
        or not activity_ids
        or any(isinstance(value, bool) or not isinstance(value, int) or value <= 0 for value in activity_ids)
    ):
        raise ValueError("A valid lead and supporting activity IDs are required")
    if intent is LeadIntent.TEST_DRIVE:
        question = (
            "Approved dealership procedure for test-drive requests, vehicle and "
            "salesperson eligibility, appointment slot booking, and buyer confirmation."
        )
    elif intent is LeadIntent.FOLLOW_UP:
        question = (
            "Approved dealership procedure for internal follow-up task creation, "
            "follow-up timing, assignment, and contact-permission limits."
        )
    else:
        raise ValueError("Human-review intent cannot create an action proposal")
    return question, datetime.now(timezone.utc).date()


def _default_session_scope() -> ContextManager[Session]:
    """Adapt the FastAPI DB generator for service-owned short sessions."""
    from idatenops.infrastructure.database import get_db_session

    return contextmanager(get_db_session)()


def build_proposal_graph_dependencies(
    *,
    policy_runtime: PolicyKnowledgeRuntime,
    settings: AppSettings | None = None,
    session_scope_factory: SessionScopeFactory | None = None,
    llm_provider: LLMProvider | None = None,
) -> ProposalGraphDependencies:
    """Wire concrete adapters for one Agent Savitar graph.

    Every adapter opens its own short SQLAlchemy Session. No request Session is
    shared with LangGraph worker threads. The proposal expiry is configurable;
    it does not change the approved MySQL schema.
    """
    app_settings = settings or get_settings()
    if (
        isinstance(app_settings.proposal_ttl_minutes, bool)
        or not isinstance(app_settings.proposal_ttl_minutes, int)
        or not 15 <= app_settings.proposal_ttl_minutes <= 10080
    ):
        raise ValueError("proposal_ttl_minutes must be between 15 and 10080")
    open_session = session_scope_factory or _default_session_scope
    provider = llm_provider or OllamaProvider()
    context_provider = MySQLProposalContextProvider(open_session)
    activity_loader = MySQLActivitySummaryLoader(open_session)
    proposal_store = MySQLProposalDraftStore(
        open_session,
        expires_at_provider=lambda: datetime.now(timezone.utc)
        + timedelta(minutes=app_settings.proposal_ttl_minutes),
    )
    return ProposalGraphDependencies(
        context_provider=context_provider,
        activity_summary_loader=activity_loader,
        llm_provider=provider,
        proposal_store=proposal_store,
        policy_retriever=policy_runtime.retriever,
        policy_question_builder=build_policy_question,
    )
