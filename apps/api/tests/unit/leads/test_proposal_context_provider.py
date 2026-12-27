from contextlib import contextmanager
from datetime import datetime, timezone

import pytest

from idatenops.agent.models import LeadIntent
from idatenops.leads import proposal_context_provider as provider_module
from idatenops.leads.proposal_context_provider import (
    MySQLProposalContextProvider,
    ProposalContextUnavailable,
)


NOW = datetime(2026, 11, 2, 9, 0, tzinfo=timezone.utc)


class DummySession:
    pass


@contextmanager
def session_scope():
    yield DummySession()


def install_repository_fakes(monkeypatch, *, stage="qualified", contact_permission="permitted",
                              activities=None, selected=None, combinations=None):
    lead = {
        "lead_id": 12,
        "location_id": 3,
        "assigned_team_member_id": 8,
        "primary_listing_id": 21,
        "stage": stage,
        "requested_budget_min": 100000,
        "requested_budget_max": 500000,
        "preferred_make": "Honda",
        "preferred_model": "City",
        "preferred_body_type": "sedan",
        "preferred_fuel_type": "petrol",
        "preferred_transmission": "automatic",
        "contact_permission": contact_permission,
    }
    activity_rows = activities or [
        {"lead_activity_id": 101, "direction": "inbound", "activity_type": "message", "occurred_at": NOW}
    ]
    selected_rows = selected if selected is not None else [activity_rows[0]]
    monkeypatch.setattr(
        provider_module.repository,
        "load_lead_proposal_facts",
        lambda session, lead_id, tenant_id=None: lead,
    )
    monkeypatch.setattr(
        provider_module.repository,
        "load_recorded_activity_ids",
        lambda session, lead_id, tenant_id=None: activity_rows,
    )
    monkeypatch.setattr(
        provider_module.repository,
        "load_supporting_activities",
        lambda session, lead_id, activity_ids, tenant_id=None: selected_rows,
    )
    monkeypatch.setattr(
        provider_module.repository,
        "load_open_follow_up_task_ids",
        lambda session, lead_id, tenant_id=None: (501,),
    )
    monkeypatch.setattr(
        provider_module.repository,
        "load_eligible_assignee_ids",
        lambda session, location_id, tenant_id=None: (8, 9),
    )
    monkeypatch.setattr(
        provider_module.repository,
        "load_eligible_listing_ids",
        lambda session, lead: (21, 22),
    )
    monkeypatch.setattr(
        provider_module.repository,
        "load_eligible_salesperson_ids",
        lambda session, location_id, tenant_id=None: (30,),
    )
    monkeypatch.setattr(
        provider_module.repository,
        "load_eligible_booking_combinations",
        lambda session, lead, now_utc_naive: combinations or ((21, 30, 40),),
    )


def test_provider_returns_current_trusted_facts(monkeypatch):
    install_repository_fakes(monkeypatch)
    context_provider = MySQLProposalContextProvider(session_scope, clock=lambda: NOW)

    facts = context_provider.load_for_lead(
        lead_id=12,
        supporting_activity_ids=(101,),
        intent=LeadIntent.FOLLOW_UP,
    )

    assert facts.lead_id == 12
    assert facts.recorded_activity_ids == (101,)
    assert facts.supporting_activity_ids == (101,)
    assert facts.latest_intent is LeadIntent.FOLLOW_UP
    assert facts.contact_permission == "permitted"
    assert facts.eligible_assignee_ids == (8, 9)
    # Non-test-drive intents intentionally skip expensive listing/slot/combo queries.
    assert facts.eligible_listing_ids == ()
    assert facts.eligible_salesperson_ids == ()
    assert facts.available_slot_ids == ()
    assert facts.eligible_booking_combinations == ()
    assert facts.open_follow_up_task_ids == (501,)
    assert facts.policy_evidence_required is True
    assert facts.as_of_utc == NOW


def test_provider_rejects_activity_from_another_lead(monkeypatch):
    install_repository_fakes(monkeypatch, selected=[])
    context_provider = MySQLProposalContextProvider(session_scope, clock=lambda: NOW)

    with pytest.raises(ProposalContextUnavailable):
        context_provider.load_for_lead(
            lead_id=12,
            supporting_activity_ids=(999,),
            intent=LeadIntent.FOLLOW_UP,
        )


def test_provider_rejects_closed_lead(monkeypatch):
    install_repository_fakes(monkeypatch, stage="won")
    context_provider = MySQLProposalContextProvider(session_scope, clock=lambda: NOW)

    with pytest.raises(ProposalContextUnavailable):
        context_provider.load_for_lead(
            lead_id=12,
            supporting_activity_ids=(101,),
            intent=LeadIntent.FOLLOW_UP,
        )


def test_provider_requires_exact_inbound_test_drive_activity(monkeypatch):
    activity = {"lead_activity_id": 101, "direction": "outbound", "activity_type": "message", "occurred_at": NOW}
    install_repository_fakes(monkeypatch, activities=[activity], selected=[activity])
    context_provider = MySQLProposalContextProvider(session_scope, clock=lambda: NOW)

    with pytest.raises(ProposalContextUnavailable):
        context_provider.load_for_lead(
            lead_id=12,
            supporting_activity_ids=(101,),
            intent=LeadIntent.TEST_DRIVE,
        )


def test_provider_rejects_test_drive_after_latest_withdrawal(monkeypatch):
    request = {"lead_activity_id": 101, "direction": "inbound", "activity_type": "test_drive_requested", "occurred_at": NOW}
    withdrawal = {"lead_activity_id": 102, "direction": "inbound", "activity_type": "test_drive_request_withdrawn", "occurred_at": NOW}
    install_repository_fakes(monkeypatch, activities=[withdrawal, request], selected=[request])
    context_provider = MySQLProposalContextProvider(session_scope, clock=lambda: NOW)

    with pytest.raises(ProposalContextUnavailable):
        context_provider.load_for_lead(
            lead_id=12,
            supporting_activity_ids=(101,),
            intent=LeadIntent.TEST_DRIVE,
        )


def test_provider_rejects_naive_clock():
    context_provider = MySQLProposalContextProvider(
        session_scope,
        clock=lambda: datetime(2026, 11, 2, 9, 0),
    )

    with pytest.raises(ValueError):
        context_provider.load_for_lead(
            lead_id=12,
            supporting_activity_ids=(101,),
            intent=LeadIntent.FOLLOW_UP,
        )


def test_context_repository_queries_compile_for_mysql_and_are_read_only():
    from sqlalchemy.dialects import mysql
    from idatenops.leads import proposal_context_repository as repository

    query_names = (
        "LEAD_PROPOSAL_FACTS_QUERY",
        "ACTIVITY_IDS_QUERY",
        "OPEN_FOLLOW_UP_TASKS_QUERY",
        "ELIGIBLE_ASSIGNEES_QUERY",
        "ELIGIBLE_LISTINGS_QUERY",
        "ELIGIBLE_SALESPERSONS_QUERY",
        "ELIGIBLE_BOOKING_COMBINATIONS_QUERY",
    )
    for query_name in query_names:
        statement = getattr(repository, query_name)
        compiled = str(statement.compile(dialect=mysql.dialect())).lstrip().lower()
        assert compiled.startswith("select")
        assert not any(word in compiled for word in ("insert ", "update ", "delete ", "replace "))

    booking_sql = str(repository.ELIGIBLE_BOOKING_COMBINATIONS_QUERY).lower()
    assert "booking_status in ('scheduled', 'checked_out')" in booking_sql
    assert "turnaround_buffer_minutes" in booking_sql
    assert "inspection_status = 'passed'" in booking_sql
    assert "is_test_drive_eligible = true" in booking_sql


def test_provider_does_not_guess_intent_from_generic_free_text(monkeypatch):
    install_repository_fakes(monkeypatch)
    context_provider = MySQLProposalContextProvider(session_scope, clock=lambda: NOW)

    facts = context_provider.load_for_lead(
        lead_id=12,
        supporting_activity_ids=(101,),
        intent=None,
    )

    assert facts.latest_intent is LeadIntent.HUMAN_REVIEW
    assert facts.test_drive_intent_activity_id is None


def test_provider_infers_test_drive_only_from_explicit_latest_typed_request(monkeypatch):
    request = {
        "lead_activity_id": 101,
        "direction": "inbound",
        "activity_type": "test_drive_requested",
        "occurred_at": NOW,
    }
    install_repository_fakes(monkeypatch, activities=[request], selected=[request])
    context_provider = MySQLProposalContextProvider(session_scope, clock=lambda: NOW)

    facts = context_provider.load_for_lead(
        lead_id=12,
        supporting_activity_ids=(101,),
        intent=None,
    )

    assert facts.latest_intent is LeadIntent.TEST_DRIVE
    assert facts.test_drive_intent_activity_id == 101
