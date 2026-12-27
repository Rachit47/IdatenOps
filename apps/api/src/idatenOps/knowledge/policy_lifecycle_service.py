"""Policy document lifecycle, approval transitions, failed-job tracking, and diagnostics.

MySQL remains the authoritative source of truth for policy validity and versions.
ChromaDB is strictly a retrieval index checked via reconcile_policy_vectors().
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from enum import StrEnum
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field

from idatenops.audit.audit_service import AuditService
from idatenops.infrastructure.errors import (
    AuthorizationError,
    NotFoundError,
    ValidationAppError,
)
from idatenops.knowledge.reconciliation import (
    ExistingVectorIdStore,
    ExpectedVectorIdRepository,
    VectorReconciliationReport,
    reconcile_policy_vectors,
)
from idatenops.tenancy.tenant_context import TenantContext


class PolicyStatus(StrEnum):
    DRAFT = "draft"
    APPROVED = "approved"
    REJECTED = "rejected"
    ARCHIVED = "archived"


class PolicyAudience(StrEnum):
    INTERNAL = "internal"
    CUSTOMER_PUBLIC = "customer_public"
    BOTH = "both"


ALLOWED_POLICY_TRANSITIONS: dict[PolicyStatus, frozenset[PolicyStatus]] = {
    PolicyStatus.DRAFT: frozenset({PolicyStatus.APPROVED, PolicyStatus.REJECTED}),
    PolicyStatus.REJECTED: frozenset({PolicyStatus.DRAFT, PolicyStatus.ARCHIVED}),
    PolicyStatus.APPROVED: frozenset({PolicyStatus.ARCHIVED}),
    PolicyStatus.ARCHIVED: frozenset(),
}


class IngestionJobStatus(StrEnum):
    QUEUED = "queued"
    PROCESSING = "processing"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class PolicyVersionView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    policy_document_id: int
    document_code: str
    title: str
    version_label: str
    status: PolicyStatus
    audience: PolicyAudience = PolicyAudience.INTERNAL
    content_sha256: str | None = None
    effective_from: date | None = None
    effective_to: date | None = None
    chunk_count: int = 0
    is_effective_today: bool = False


class IngestionJobView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_id: int
    tenant_id: int | None = None
    policy_document_id: int | None = None
    filename: str
    job_status: IngestionJobStatus
    error_code: str | None = None
    retry_count: int = 0
    updated_at_utc: datetime


class PolicyDiagnosticsReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    policy_document_id: int
    document_code: str
    version_label: str
    authoritative_status: PolicyStatus
    is_effective_today: bool
    expected_vectors: int
    present_vectors: int
    missing_vector_ids: tuple[str, ...]
    chroma_in_sync: bool


class PolicyLifecycleRepository(Protocol):
    def get_policy(self, *, tenant_id: int, policy_document_id: int) -> PolicyVersionView | None: ...
    def list_policies(
        self,
        *,
        tenant_id: int,
        document_code: str | None = None,
        status: PolicyStatus | None = None,
        audience: PolicyAudience | None = None,
    ) -> list[PolicyVersionView]: ...
    def update_policy_status(
        self,
        *,
        tenant_id: int,
        policy_document_id: int,
        new_status: PolicyStatus,
    ) -> PolicyVersionView: ...
    def record_ingestion_job(
        self,
        *,
        tenant_id: int,
        policy_document_id: int | None,
        filename: str,
        job_status: IngestionJobStatus,
        error_code: str | None = None,
        retry_count: int = 0,
    ) -> IngestionJobView: ...
    def list_failed_ingestion_jobs(self, *, tenant_id: int, limit: int = 50) -> list[IngestionJobView]: ...


def is_effective_on(policy: PolicyVersionView, on_date: date) -> bool:
    if policy.status is not PolicyStatus.APPROVED:
        return False
    if policy.effective_from is not None and on_date < policy.effective_from:
        return False
    if policy.effective_to is not None and on_date > policy.effective_to:
        return False
    return True


class PolicyLifecycleService:
    """Authoritative MySQL-backed policy version governance and diagnostics."""

    def __init__(
        self,
        repo: PolicyLifecycleRepository,
        *,
        audit_service: AuditService | None = None,
    ) -> None:
        self._repo = repo
        self._audit = audit_service

    def list_versions(
        self,
        ctx: TenantContext,
        *,
        document_code: str | None = None,
        status: PolicyStatus | None = None,
        audience: PolicyAudience | None = None,
        as_of: date | None = None,
    ) -> list[PolicyVersionView]:
        today = as_of or datetime.now(timezone.utc).date()
        rows = self._repo.list_policies(
            tenant_id=ctx.tenant_id,
            document_code=document_code,
            status=status,
            audience=audience,
        )
        return [
            r.model_copy(update={"is_effective_today": is_effective_on(r, today)})
            for r in rows
        ]

    def transition_status(
        self,
        ctx: TenantContext,
        *,
        policy_document_id: int,
        new_status: PolicyStatus,
        as_of: date | None = None,
    ) -> PolicyVersionView:
        if not ctx.actor.is_human:
            raise AuthorizationError(
                "Policy approval or status transitions require a verified human user.",
                error_code="human_actor_required",
            )
        policy = self._repo.get_policy(
            tenant_id=ctx.tenant_id, policy_document_id=policy_document_id
        )
        if policy is None:
            raise NotFoundError("Policy document not found.")
        if new_status is policy.status:
            return policy
        if new_status not in ALLOWED_POLICY_TRANSITIONS[policy.status]:
            raise ValidationAppError(
                f"Cannot transition policy from '{policy.status.value}' to '{new_status.value}'."
            )
        if new_status is PolicyStatus.APPROVED:
            if policy.chunk_count <= 0:
                raise ValidationAppError("Cannot approve a policy document with zero indexed chunks.")
            if (
                policy.effective_from is not None
                and policy.effective_to is not None
                and policy.effective_to < policy.effective_from
            ):
                raise ValidationAppError("Policy effective_to cannot precede effective_from.")

        updated = self._repo.update_policy_status(
            tenant_id=ctx.tenant_id,
            policy_document_id=policy_document_id,
            new_status=new_status,
            expected_status=policy.status,
        )
        today = as_of or datetime.now(timezone.utc).date()
        enriched = updated.model_copy(update={"is_effective_today": is_effective_on(updated, today)})
        if self._audit:
            self._audit.record(
                ctx=ctx,
                action_name="policy_status_changed",
                target_type="policy_document",
                target_id=policy_document_id,
                before_state={"status": policy.status.value},
                after_state={"status": new_status.value, "version_label": policy.version_label},
            )
        return enriched

    def track_failed_ingestion(
        self,
        ctx: TenantContext,
        *,
        filename: str,
        error_code: str,
        policy_document_id: int | None = None,
        retry_count: int = 0,
    ) -> IngestionJobView:
        return self._repo.record_ingestion_job(
            tenant_id=ctx.tenant_id,
            policy_document_id=policy_document_id,
            filename=filename,
            job_status=IngestionJobStatus.FAILED,
            error_code=error_code,
            retry_count=max(0, retry_count),
        )

    def list_failed_ingestions(
        self, ctx: TenantContext, *, limit: int = 50
    ) -> list[IngestionJobView]:
        return self._repo.list_failed_ingestion_jobs(
            tenant_id=ctx.tenant_id, limit=max(1, min(limit, 200))
        )

    def diagnose_policy(
        self,
        ctx: TenantContext,
        *,
        policy_document_id: int,
        vector_id_repo: ExpectedVectorIdRepository,
        vector_store: ExistingVectorIdStore,
        as_of: date | None = None,
    ) -> PolicyDiagnosticsReport:
        policy = self._repo.get_policy(
            tenant_id=ctx.tenant_id, policy_document_id=policy_document_id
        )
        if policy is None:
            raise NotFoundError("Policy document not found.")
        report: VectorReconciliationReport = reconcile_policy_vectors(
            policy_document_id=policy_document_id,
            repository=vector_id_repo,
            vector_store=vector_store,
        )
        today = as_of or datetime.now(timezone.utc).date()
        return PolicyDiagnosticsReport(
            policy_document_id=policy.policy_document_id,
            document_code=policy.document_code,
            version_label=policy.version_label,
            authoritative_status=policy.status,
            is_effective_today=is_effective_on(policy, today),
            expected_vectors=report.expected_count,
            present_vectors=len(report.present_ids),
            missing_vector_ids=report.missing_ids,
            chroma_in_sync=report.is_complete,
        )
