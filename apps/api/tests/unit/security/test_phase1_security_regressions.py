"""Targeted regression tests for Phase 1 P0 security & tenant-isolation fixes."""

from __future__ import annotations

import asyncio
import ssl
from contextlib import contextmanager, nullcontext
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from idatenops.actions.approval_service import (
    InvalidDecision,
    ProposalApprovalService,
    ProposalNotFound,
)
from idatenops.agent.models import LeadIntent
from idatenops.agent.proposal_context import TrustedProposalFacts
from idatenops.agent.proposal_gate import validate_proposal_draft
from idatenops.agent.proposal_models import ActionProposalDraft
from idatenops.agent.proposal_repository import (
    MySQLProposalDraftStore,
    ProposalPersistenceError,
)
from idatenops.auth.auth_models import AuthenticatedActor, IdentityType
from idatenops.auth.auth_permissions import (
    DEFAULT_PERMISSIONS_BY_IDENTITY,
    validate_permissions_for_identity,
)
from idatenops.auth.auth_security import create_access_token
from idatenops.auth.auth_service import AuthService
from idatenops.communications.communication_providers import SmtpEmailProvider
from idatenops.dealerships.dealership_models import TeamCreateRequest
from idatenops.dealerships.dealership_service import DealershipService
from idatenops.infrastructure.errors import (
    AuthorizationError,
    ConflictError,
    NotFoundError,
    ValidationAppError,
)
from idatenops.infrastructure.settings import AppSettings
from idatenops.inventory.inventory_models import VehicleListingCreate, VehicleListingView
from idatenops.inventory.inventory_service import InventoryService
from idatenops.knowledge.mysql_ingestion_repository import _stable_vector_id
from idatenops.knowledge.mysql_policy_repository import MySQLPolicyEvidenceRepository
from idatenops.leads import proposal_context_repository as ctx_repo
from idatenops.leads.lead_repository import (
    LEAD_ACTIVITY_HISTORY_QUERY,
    OVERDUE_LEADS_QUERY,
)
from idatenops.main import create_app
from idatenops.mcp.security import LocalOnlyMCPMiddleware
from idatenops.tenancy.tenant_context import TenantContext
from idatenops.test_drives.booking_lifecycle_repository import GET_BOOKING_LIFECYCLE_SQL
from idatenops.test_drives.booking_snapshot_repository import (
    BOOKING_FACTS_QUERY,
    SALESPERSON_CONFLICT_QUERY,
    VEHICLE_CONFLICT_QUERY,
)
from idatenops.test_drives.test_drive_booking_eligibility import (
    InspectionStatus,
    ListingStatus,
)

TEST_SECRET = "test-jwt-secret-key-at-least-32-chars-long!!"


def _actor(
    identity_type: IdentityType,
    *,
    user_id: int = 1,
    tenant_id: int = 10,
    permissions: frozenset[str] | None = None,
) -> AuthenticatedActor:
    return AuthenticatedActor(
        user_id=user_id,
        tenant_id=tenant_id,
        identity_type=identity_type,
        email=f"u{user_id}@dealer.test",
        display_name="Actor",
        permissions=(
            permissions
            if permissions is not None
            else DEFAULT_PERMISSIONS_BY_IDENTITY[identity_type]
        ),
    )


def test_c01_non_platform_cannot_grant_or_receive_platform_manage():
    for ident in (
        IdentityType.DEALERSHIP_OWNER,
        IdentityType.DEALERSHIP_ADMIN,
        IdentityType.CUSTOMER,
        IdentityType.AI_AGENT,
        IdentityType.SYSTEM,
    ):
        with pytest.raises(ValueError):
            validate_permissions_for_identity(ident, {"platform.manage"})

    class FakeAuthRepo:
        def store_invitation(self, **_kw):
            return 1

    svc = AuthService(FakeAuthRepo(), jwt_secret_key=TEST_SECRET)
    admin = _actor(IdentityType.DEALERSHIP_ADMIN)

    with pytest.raises(AuthorizationError):
        svc.create_invitation(
            inviter=admin,
            tenant_id=10,
            email="evil@dealer.test",
            identity_type=IdentityType.DEALERSHIP_ADMIN,
            permission_codes=["platform.manage"],
        )

    with pytest.raises(AuthorizationError, match="do not hold"):
        svc.create_invitation(
            inviter=admin,
            tenant_id=10,
            email="evil@dealer.test",
            identity_type=IdentityType.DEALERSHIP_ADMIN,
            permission_codes=["owner.dashboard", "ai.govern"],
        )

    with pytest.raises(ValidationAppError):
        svc.create_invitation(
            inviter=admin,
            tenant_id=10,
            email="bad@dealer.test",
            identity_type=IdentityType.DEALERSHIP_ADMIN,
            permission_codes=["leads.read", "nonexistent.perm"],
        )


def test_c01_production_invitation_endpoint_omits_raw_token():
    from idatenops.api.v1.auth_v1_routes import get_auth_service
    from idatenops.infrastructure.database import get_db_session

    class FakeSvc:
        def create_invitation(self, **_kw):
            return 77, "SUPER_SECRET_RAW_INVITE_TOKEN"

    class FakeSession:
        def commit(self):
            pass

    app = create_app(
        AppSettings(
            app_env="production",
            enable_dev_endpoints=False,
            enable_mcp=False,
            jwt_secret_key=TEST_SECRET,
            rate_limit_enabled=False,
        )
    )
    app.dependency_overrides[get_auth_service] = lambda: FakeSvc()
    app.dependency_overrides[get_db_session] = lambda: FakeSession()

    tok = create_access_token(_actor(IdentityType.DEALERSHIP_OWNER), secret_key=TEST_SECRET)
    with TestClient(app) as client:
        resp = client.post(
            "/api/v1/auth/invitations",
            headers={"Authorization": f"Bearer {tok}"},
            json={
                "email": "staff@dealer.test",
                "identity_type": "dealership_admin",
                "permission_codes": ["leads.read"],
            },
        )
    assert resp.status_code == 201
    assert resp.json()["invitation_token"] is None
    assert "SUPER_SECRET_RAW_INVITE_TOKEN" not in resp.text


def test_c02_smtp_enforces_verified_tls_and_handles_ssl_error():
    seen_contexts: list[ssl.SSLContext | None] = []

    class VerifiedSMTP:
        def __init__(self, _host, _port, timeout):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

        def starttls(self, *, context=None):
            seen_contexts.append(context)

        def send_message(self, _msg):
            pass

    res = SmtpEmailProvider(
        host="smtp.example.com",
        port=587,
        sender="noreply@dealer.test",
        smtp_factory=VerifiedSMTP,
    ).send(recipient="buyer@example.com", subject="Hi", body="Hello", idempotency_key="k1")
    assert res.success is True
    assert len(seen_contexts) == 1
    assert isinstance(seen_contexts[0], ssl.SSLContext)
    assert seen_contexts[0].verify_mode == ssl.CERT_REQUIRED
    assert seen_contexts[0].check_hostname is True

    class FailingTLSSMTP(VerifiedSMTP):
        def starttls(self, *, context=None):
            raise ssl.SSLError("certificate verify failed")

    fail = SmtpEmailProvider(
        host="smtp.example.com",
        port=587,
        sender="noreply@dealer.test",
        smtp_factory=FailingTLSSMTP,
    ).send(recipient="buyer@example.com", subject="Hi", body="Hello", idempotency_key="k2")
    assert fail.success is False
    assert fail.transient_error is False
    assert fail.error_code == "smtp_tls_error"


def test_c08_empty_booking_combinations_fails_closed():
    facts = TrustedProposalFacts(
        lead_id=10,
        recorded_activity_ids=(101,),
        supporting_activity_ids=(101,),
        test_drive_intent_activity_id=101,
        latest_intent=LeadIntent.TEST_DRIVE,
        contact_permission="permitted",
        eligible_listing_ids=(20,),
        eligible_salesperson_ids=(30,),
        available_slot_ids=(40,),
        eligible_booking_combinations=(),
        policy_evidence_required=False,
        as_of_utc=datetime.now(timezone.utc),
    )
    draft = ActionProposalDraft(
        action_type="book_test_drive",
        rationale="Buyer requested a test drive.",
        supporting_activity_ids=[101],
        test_drive_intent_activity_id=101,
        policy_chunk_ids=[],
        listing_id=20,
        salesperson_id=30,
        slot_id=40,
    )
    gate = validate_proposal_draft(draft, facts)
    assert gate.allowed is False
    assert gate.reason_code == "booking_combination_not_available"


def test_c09_mcp_middleware_rejects_duplicate_and_proxy_headers():
    async def inner(_scope, _receive, _send):
        raise AssertionError("Inner app must not be called")

    middleware = LocalOnlyMCPMiddleware(inner)

    async def call_with(headers):
        sent = []

        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(msg):
            sent.append(msg)

        await middleware(
            {
                "type": "http",
                "scheme": "http",
                "method": "POST",
                "path": "/mcp",
                "client": ("127.0.0.1", 12345),
                "headers": headers,
            },
            receive,
            send,
        )
        return sent[0]["status"]

    for bad_headers in (
        [(b"host", b"localhost:8000"), (b"host", b"evil.example")],
        [(b"host", b"localhost:8000"), (b"origin", b"http://localhost:8000"), (b"origin", b"http://evil.example")],
        [(b"host", b"localhost:8000"), (b"x-forwarded-for", b"203.0.113.10")],
        [(b"host", b"localhost:8000"), (b"forwarded", b"for=203.0.113.10")],
        [(b"host", b"localhost:8000"), (b"x-real-ip", b"203.0.113.10")],
    ):
        assert asyncio.run(call_with(bad_headers)) == 403


def test_c03_c04_c07_sql_queries_include_tenant_scoping():
    for stmt in (
        OVERDUE_LEADS_QUERY,
        LEAD_ACTIVITY_HISTORY_QUERY,
        ctx_repo.LEAD_PROPOSAL_FACTS_QUERY,
        ctx_repo.ACTIVITY_IDS_QUERY,
        ctx_repo.OPEN_FOLLOW_UP_TASKS_QUERY,
        ctx_repo.ELIGIBLE_ASSIGNEES_QUERY,
        ctx_repo.ELIGIBLE_LISTINGS_QUERY,
        ctx_repo.ELIGIBLE_SALESPERSONS_QUERY,
        ctx_repo.ELIGIBLE_BOOKING_COMBINATIONS_QUERY,
        BOOKING_FACTS_QUERY,
        VEHICLE_CONFLICT_QUERY,
        SALESPERSON_CONFLICT_QUERY,
        GET_BOOKING_LIFECYCLE_SQL,
    ):
        assert "tenant_id" in str(stmt).lower()


def test_c03_proposal_store_blocks_cross_tenant_lead():
    class FakeResult:
        def __init__(self, row):
            self.row = row

        def mappings(self):
            return self

        def first(self):
            return self.row

    class FakeSession:
        def begin(self):
            return nullcontext()

        def execute(self, statement, _params):
            sql = str(statement)
            if "FROM agent_runs" in sql:
                return FakeResult({"run_uuid": "00000000-0000-4000-8000-000000000123", "tenant_id": 1})
            if "SELECT tenant_id FROM sales_leads" in sql:
                return FakeResult((2,))
            raise AssertionError(f"Unexpected SQL: {sql}")

    @contextmanager
    def scope():
        yield FakeSession()

    store = MySQLProposalDraftStore(
        scope, expires_at_provider=lambda: datetime.now(timezone.utc) + timedelta(days=1)
    )
    draft = ActionProposalDraft(
        action_type="book_test_drive",
        rationale="Buyer requested a test drive.",
        supporting_activity_ids=[101],
        test_drive_intent_activity_id=101,
        policy_chunk_ids=[501],
        listing_id=20,
        salesperson_id=30,
        slot_id=40,
    )
    with pytest.raises(ProposalPersistenceError, match="tenant"):
        store.save_draft(
            agent_run_id=77,
            lead_id=99,
            run_uuid="00000000-0000-4000-8000-000000000123",
            draft=draft,
            verified_policy_chunk_ids=(501,),
        )


def test_c04_h03_approval_service_tenant_scope_and_reject_replay():
    calls: list[tuple[str, dict]] = []

    class FakeResult:
        def __init__(self, row=None):
            self.row = row

        def mappings(self):
            return self

        def first(self):
            return self.row

        def scalars(self):
            return self

        def all(self):
            return []

    class FakeSession:
        def __init__(self, proposal):
            self.proposal = proposal

        @contextmanager
        def begin(self):
            yield self

        def execute(self, statement, params=None):
            sql = str(statement)
            calls.append((sql, params or {}))
            if "SELECT agent_run_id FROM action_proposals" in sql:
                # Simulate tenant filter returning None for cross-tenant request.
                return FakeResult(None)
            if "FROM action_proposals" in sql and "SELECT *" in sql:
                return FakeResult(self.proposal)
            if "SELECT agent_run_id FROM agent_runs" in sql:
                return FakeResult((self.proposal["agent_run_id"],))
            return FakeResult(None)

    @contextmanager
    def scope_missing():
        yield FakeSession(None)

    svc = ProposalApprovalService(scope_missing, clock=lambda: datetime.now(timezone.utc))
    with pytest.raises(ProposalNotFound):
        svc.decide(proposal_id=17, decision="approve", actor_label="owner:1", tenant_id=10)
    # Never acquired FOR UPDATE lock on agent_runs for a cross-tenant proposal.
    assert not any("FROM agent_runs" in sql for sql, _ in calls)
    assert "tenant_id" in calls[0][0]

    # _policy_evidence_is_current includes pd.tenant_id predicate.
    calls.clear()
    policy_sess = FakeSession(None)
    ProposalApprovalService._policy_evidence_is_current(
        policy_sess,
        {"policy_citations": [{"policy_chunk_id": 501}]},
        date(2026, 12, 1),
        tenant_id=10,
    )
    assert "pd.tenant_id = :tenant_id" in calls[0][0]
    assert calls[0][1]["tenant_id"] == 10

    # Rejecting an already-approved proposal raises InvalidDecision.
    approved = {
        "action_proposal_id": 17,
        "proposal_uuid": "9d8f0b20-8f0a-4c83-8fb7-09e2db4a24f3",
        "agent_run_id": 3,
        "tenant_id": 10,
        "lead_id": 9,
        "action_type": "create_follow_up_task",
        "proposal_status": "approved",
        "expires_at": datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=1),
        "policy_citations": None,
    }

    class ApprovedSession(FakeSession):
        def execute(self, statement, params=None):
            sql = str(statement)
            if "SELECT agent_run_id FROM action_proposals" in sql:
                return FakeResult((3,))
            return super().execute(statement, params)

    @contextmanager
    def scope_approved():
        yield ApprovedSession(approved)

    with pytest.raises(InvalidDecision, match="already approved"):
        ProposalApprovalService(scope_approved).decide(
            proposal_id=17, decision="reject", actor_label="owner:1", tenant_id=10
        )


def test_c05_c06_vector_id_blocks_control_chars_and_repo_rejects_datetime_as_of():
    digest = "a" * 64
    with pytest.raises(ValueError, match="control characters"):
        _stable_vector_id("t1\x1fPOL-1", "v1", digest, 0, tenant_id=None)

    repo = MySQLPolicyEvidenceRepository(lambda: nullcontext(None))
    with pytest.raises(TypeError, match="date"):
        repo.get_by_vector_ids(["v1"], as_of=datetime(2026, 12, 1, 12, 0))


def test_h02_cross_tenant_location_idor_and_checked_out_status_guard():
    ctx = TenantContext(tenant_id=10, actor=_actor(IdentityType.DEALERSHIP_OWNER, tenant_id=10))

    class FakeDealerRepo:
        def location_exists(self, *, tenant_id, location_id):
            return (tenant_id, location_id) == (10, 1)

        def create_team(self, **_kw):
            raise AssertionError("Must not insert cross-tenant team")

    with pytest.raises(NotFoundError):
        DealershipService(FakeDealerRepo()).create_team(
            ctx, TeamCreateRequest(team_code="T1", display_name="Team", location_id=999)
        )

    class FakeInvRepo:
        def location_exists(self, *, tenant_id, location_id):
            return (tenant_id, location_id) == (10, 1)

        def create_listing(self, **_kw):
            raise AssertionError("Must not insert cross-tenant listing")

        def get_listing(self, *, tenant_id, listing_id):
            return VehicleListingView(
                listing_id=listing_id,
                tenant_id=tenant_id,
                stock_number="STK-1",
                location_id=1,
                vehicle_model_id=1,
                make="Hyundai",
                model_name="Creta",
                registration_year=2022,
                odometer_km=10000,
                asking_price=Decimal("1000000"),
                condition_grade="good",
                inspection_status=InspectionStatus.PASSED,
                listing_status=ListingStatus.AVAILABLE,
            )

        def has_active_checkout(self, **_kw):
            return True

    inv_svc = InventoryService(FakeInvRepo())
    with pytest.raises(NotFoundError):
        inv_svc.create_listing(
            ctx,
            VehicleListingCreate(
                stock_number="STK-X",
                location_id=999,
                vehicle_model_id=1,
                registration_year=2022,
                odometer_km=10000,
                asking_price=Decimal("1000000"),
                condition_grade="good",
            ),
        )
    for blocked in (ListingStatus.SOLD, ListingStatus.WITHDRAWN):
        with pytest.raises(ConflictError, match="active checkout"):
            inv_svc.transition_status(ctx, listing_id=1, new_status=blocked)
