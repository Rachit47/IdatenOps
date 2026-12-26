from contextlib import contextmanager
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from idatenops.agent.composition import (
    MySQLActivitySummaryLoader,
    build_policy_question,
    build_proposal_graph_dependencies,
)
from idatenops.agent.models import LeadIntent
from idatenops.infrastructure.settings import AppSettings


class FakeMappings:
    def __init__(self, rows):
        self._rows = rows

    def all(self):
        return self._rows


class FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def mappings(self):
        return FakeMappings(self._rows)


class FakeSession:
    def __init__(self, rows):
        self.rows = rows
        self.calls = []

    def execute(self, statement, parameters):
        self.calls.append((statement, parameters))
        selected = set(parameters["activity_ids"])
        return FakeResult([row for row in self.rows if row["lead_activity_id"] in selected])


@contextmanager
def session_scope(session):
    yield session


def activity_row(activity_id, *, note="Buyer asked for details"):
    return {
        "lead_activity_id": activity_id,
        "lead_id": 77,
        "activity_type": "buyer_enquiry",
        "direction": "inbound",
        "occurred_at": datetime(2026, 11, 2, 8, 0, tzinfo=timezone.utc),
        "summary_text": "Buyer asked about a vehicle",
        "unstructured_note": note,
    }


def test_activity_summary_loader_reads_only_selected_rows_and_marks_them_as_evidence():
    session = FakeSession([activity_row(701), activity_row(702)])
    loader = MySQLActivitySummaryLoader(lambda: session_scope(session))

    result = loader.load_summary(lead_id=77, activity_ids=(702,))

    assert "Activity ID: 702" in result
    assert "Buyer asked about a vehicle" in result
    assert "Activity ID: 701" not in result
    assert session.calls[0][1] == {"lead_id": 77, "activity_ids": (702,)}


def test_activity_summary_loader_rejects_activity_from_another_lead_or_missing_id():
    session = FakeSession([activity_row(701)])
    loader = MySQLActivitySummaryLoader(lambda: session_scope(session))

    with pytest.raises(ValueError, match="do not belong"):
        loader.load_summary(lead_id=77, activity_ids=(701, 702))


def test_activity_summary_loader_rejects_duplicate_or_invalid_ids():
    loader = MySQLActivitySummaryLoader(lambda: session_scope(FakeSession([])))

    with pytest.raises(ValueError, match="unique"):
        loader.load_summary(lead_id=77, activity_ids=(701, 701))
    with pytest.raises(ValueError, match="positive"):
        loader.load_summary(lead_id=77, activity_ids=(True,))


def test_activity_summary_loader_caps_the_total_prompt_evidence():
    session = FakeSession([activity_row(701, note="x" * 5000)])
    loader = MySQLActivitySummaryLoader(lambda: session_scope(session))

    result = loader.load_summary(lead_id=77, activity_ids=(701,))

    assert len(result) <= loader.MAX_SUMMARY_CHARS


def test_policy_question_uses_typed_intent_not_untrusted_activity_text():
    test_drive_question, test_drive_date = build_policy_question(
        lead_id=77, intent=LeadIntent.TEST_DRIVE, activity_ids=(701,)
    )
    follow_up_question, _ = build_policy_question(
        lead_id=77, intent=LeadIntent.FOLLOW_UP, activity_ids=(702,)
    )

    assert "test-drive" in test_drive_question
    assert "follow-up" in follow_up_question
    assert test_drive_date == datetime.now(timezone.utc).date()

    with pytest.raises(ValueError, match="Human-review"):
        build_policy_question(
            lead_id=77, intent=LeadIntent.HUMAN_REVIEW, activity_ids=(703,)
        )


def test_composition_wires_existing_policy_context_and_proposal_adapters():
    retriever = object()
    policy_runtime = SimpleNamespace(retriever=retriever)
    settings = AppSettings(
        app_env="local",
        enable_dev_endpoints=True,
        enable_mcp=True,
        proposal_ttl_minutes=90,
    )
    scope = lambda: session_scope(FakeSession([]))
    llm = object()

    dependencies = build_proposal_graph_dependencies(
        policy_runtime=policy_runtime,
        settings=settings,
        session_scope_factory=scope,
        llm_provider=llm,
    )

    assert dependencies.policy_retriever is retriever
    assert dependencies.llm_provider is llm
    assert dependencies.proposal_store is not None
    assert dependencies.context_provider is not None
    assert dependencies.activity_summary_loader is not None
    assert dependencies.policy_question_builder is build_policy_question
    expiry = dependencies.proposal_store._expires_at_provider()
    assert 89 * 60 <= (expiry - datetime.now(timezone.utc)).total_seconds() <= 90 * 60
