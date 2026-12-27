"""Unit and security tests for PolicyLifecycleService."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest

from idatenops.audit.audit_service import AuditEntryCreate, AuditService
from idatenops.auth.auth_models import AuthenticatedActor, IdentityType
from idatenops.infrastructure.errors import AuthorizationError, ValidationAppError
from idatenops.knowledge.policy_lifecycle_service import (
    IngestionJobStatus,
    IngestionJobView,
    PolicyLifecycleService,
    PolicyStatus,
    PolicyVersionView,
)
from idatenops.tenancy.tenant_context import TenantContext


def _ctx(identity_type: IdentityType = IdentityType.DEALERSHIP_OWNER) -> TenantContext:
    return TenantContext(
        tenant_id=1,
        actor=AuthenticatedActor(
            user_id=5, tenant_id=1, identity_type=identity_type,
            email="u@dealer.test", display_name="User",
        ),
    )


class FakeLifecycleRepo:
    def __init__(self):
        today = date.today()
        self.policies = {
            1: PolicyVersionView(
                policy_document_id=1, document_code="DOC-001", title="Contact Policy",
                version_label="v1.0", status=PolicyStatus.DRAFT, chunk_count=0,
                effective_from=today - timedelta(days=5), effective_to=today + timedelta(days=30),
            ),
            2: PolicyVersionView(
                policy_document_id=2, document_code="DOC-001", title="Contact Policy",
                version_label="v1.1", status=PolicyStatus.DRAFT, chunk_count=4,
                effective_from=today - timedelta(days=1), effective_to=today + timedelta(days=30),
            ),
        }
        self.jobs: list[IngestionJobView] = []

    def get_policy(self, *, tenant_id, policy_document_id): return self.policies.get(policy_document_id)
    def list_policies(self, *, tenant_id, document_code=None, status=None):
        return [p for p in self.policies.values() if (not document_code or p.document_code == document_code) and (not status or p.status is status)]
    def update_policy_status(self, *, tenant_id, policy_document_id, new_status, expected_status=None):
        p = self.policies[policy_document_id].model_copy(update={"status": new_status})
        self.policies[policy_document_id] = p
        return p
    def record_ingestion_job(self, *, tenant_id, policy_document_id, filename, job_status, error_code=None, retry_count=0):
        j = IngestionJobView(
            job_id=len(self.jobs) + 1, tenant_id=tenant_id, policy_document_id=policy_document_id,
            filename=filename, job_status=job_status, error_code=error_code, retry_count=retry_count,
            updated_at_utc=datetime.now(timezone.utc),
        )
        self.jobs.append(j)
        return j
    def list_failed_ingestion_jobs(self, *, tenant_id, limit=50):
        return [j for j in self.jobs if j.job_status is IngestionJobStatus.FAILED][:limit]


def test_policy_lifecycle_guards_ai_zero_chunks_and_diagnostics():
    audits: list[AuditEntryCreate] = []

    class CaptureAudit:
        def insert(self, e: AuditEntryCreate) -> int:
            audits.append(e)
            return len(audits)
        def list_for_tenant(self, **_kw): return []

    svc = PolicyLifecycleService(FakeLifecycleRepo(), audit_service=AuditService(CaptureAudit()))

    # AI agent blocked from approving policy
    with pytest.raises(AuthorizationError):
        svc.transition_status(_ctx(IdentityType.AI_AGENT), policy_document_id=2, new_status=PolicyStatus.APPROVED)

    # Zero-chunk policy cannot be approved
    with pytest.raises(ValidationAppError, match="zero indexed chunks"):
        svc.transition_status(_ctx(), policy_document_id=1, new_status=PolicyStatus.APPROVED)

    approved = svc.transition_status(_ctx(), policy_document_id=2, new_status=PolicyStatus.APPROVED)
    assert approved.status is PolicyStatus.APPROVED
    assert approved.is_effective_today is True
    assert audits[-1].action_name == "policy_status_changed"

    # Archived is terminal
    archived = svc.transition_status(_ctx(), policy_document_id=2, new_status=PolicyStatus.ARCHIVED)
    assert archived.is_effective_today is False
    with pytest.raises(ValidationAppError):
        svc.transition_status(_ctx(), policy_document_id=2, new_status=PolicyStatus.APPROVED)

    # Failed ingestion tracking & Chroma diagnostics
    svc.track_failed_ingestion(_ctx(), filename="corrupt.pdf", error_code="parse_failed", retry_count=2)
    assert len(svc.list_failed_ingestions(_ctx())) == 1

    class FakeVecRepo:
        def get_vector_record_ids(self, *, policy_document_id): return ("v1", "v2")

    class FakeVecStore:
        def existing_ids(self, vector_record_ids): return ("v1",)

    diag = svc.diagnose_policy(
        _ctx(), policy_document_id=2, vector_id_repo=FakeVecRepo(), vector_store=FakeVecStore()
    )
    assert diag.chroma_in_sync is False
    assert diag.missing_vector_ids == ("v2",)
