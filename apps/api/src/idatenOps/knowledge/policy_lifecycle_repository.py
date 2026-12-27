"""Parameterized MySQL 8 repository for policy lifecycle and failed ingestion tracking."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from idatenops.infrastructure.errors import ConflictError
from idatenops.knowledge.policy_lifecycle_service import (
    IngestionJobStatus,
    IngestionJobView,
    PolicyAudience,
    PolicyStatus,
    PolicyVersionView,
)

GET_POLICY_SQL = text(
    """
    SELECT pd.*,
           (SELECT COUNT(*) FROM policy_chunks pc WHERE pc.policy_document_id = pd.policy_document_id) AS chunk_count
    FROM policy_documents pd
    WHERE pd.tenant_id = :tenant_id AND pd.policy_document_id = :pid
    """
)

UPDATE_POLICY_STATUS_SQL = text(
    """
    UPDATE policy_documents SET status = :status
    WHERE tenant_id = :tenant_id AND policy_document_id = :pid
    """
)

INSERT_INGESTION_JOB_SQL = text(
    """
    INSERT INTO policy_ingestion_jobs (
        tenant_id, policy_document_id, filename, job_status, error_code, retry_count
    ) VALUES (
        :tenant_id, :policy_document_id, :filename, :job_status, :error_code, :retry_count
    )
    """
)

LIST_FAILED_JOBS_SQL = text(
    """
    SELECT * FROM policy_ingestion_jobs
    WHERE tenant_id = :tenant_id AND job_status = 'failed'
    ORDER BY updated_at DESC, job_id DESC
    LIMIT :limit
    """
)


def _row_to_policy(r: Any) -> PolicyVersionView:
    return PolicyVersionView(
        policy_document_id=int(r["policy_document_id"]),
        document_code=str(r["document_code"]),
        title=str(r["title"]),
        version_label=str(r["version_label"]),
        status=PolicyStatus(str(r["status"]).lower()),
        audience=PolicyAudience(str(r.get("audience") or "internal").lower()),
        content_sha256=r.get("content_sha256"),
        effective_from=r.get("effective_from"),
        effective_to=r.get("effective_to"),
        chunk_count=int(r.get("chunk_count") or 0),
    )


class MySQLPolicyLifecycleRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get_policy(
        self, *, tenant_id: int, policy_document_id: int
    ) -> PolicyVersionView | None:
        r = self._session.execute(
            GET_POLICY_SQL, {"tenant_id": tenant_id, "pid": policy_document_id}
        ).mappings().first()
        return _row_to_policy(r) if r else None

    def list_policies(
        self,
        *,
        tenant_id: int,
        document_code: str | None = None,
        status: PolicyStatus | None = None,
        audience: PolicyAudience | None = None,
    ) -> list[PolicyVersionView]:
        clauses = ["pd.tenant_id = :tenant_id"]
        params: dict[str, Any] = {"tenant_id": tenant_id}
        if document_code:
            clauses.append("pd.document_code = :code")
            params["code"] = document_code
        if status is not None:
            clauses.append("LOWER(pd.status) = :status")
            params["status"] = status.value
        if audience is not None:
            clauses.append("LOWER(pd.audience) = :audience")
            params["audience"] = audience.value
        rows = self._session.execute(
            text(
                f"SELECT pd.*, "
                f"(SELECT COUNT(*) FROM policy_chunks pc WHERE pc.policy_document_id = pd.policy_document_id) AS chunk_count "
                f"FROM policy_documents pd WHERE {' AND '.join(clauses)} "
                f"ORDER BY pd.document_code ASC, pd.version_label DESC"
            ),
            params,
        ).mappings().all()
        return [_row_to_policy(r) for r in rows]

    def update_policy_status(
        self,
        *,
        tenant_id: int,
        policy_document_id: int,
        new_status: PolicyStatus,
        expected_status: PolicyStatus | None = None,
    ) -> PolicyVersionView:
        if expected_status is not None:
            res = self._session.execute(
                text(
                    "UPDATE policy_documents SET status = :status "
                    "WHERE tenant_id = :tenant_id AND policy_document_id = :pid "
                    "AND status = :expected_status"
                ),
                {
                    "tenant_id": tenant_id,
                    "pid": policy_document_id,
                    "status": new_status.value,
                    "expected_status": expected_status.value,
                },
            )
            if (res.rowcount or 0) != 1:
                raise ConflictError(
                    "Policy status changed concurrently; please refresh and retry.",
                    error_code="policy_state_conflict",
                )
        else:
            self._session.execute(
                UPDATE_POLICY_STATUS_SQL,
                {"tenant_id": tenant_id, "pid": policy_document_id, "status": new_status.value},
            )
        updated = self.get_policy(tenant_id=tenant_id, policy_document_id=policy_document_id)
        if updated is None:
            raise RuntimeError("Updated policy could not be reloaded.")
        return updated

    def record_ingestion_job(
        self,
        *,
        tenant_id: int,
        policy_document_id: int | None,
        filename: str,
        job_status: IngestionJobStatus,
        error_code: str | None = None,
        retry_count: int = 0,
    ) -> IngestionJobView:
        res = self._session.execute(
            INSERT_INGESTION_JOB_SQL,
            {
                "tenant_id": tenant_id,
                "policy_document_id": policy_document_id,
                "filename": filename,
                "job_status": job_status.value,
                "error_code": error_code,
                "retry_count": retry_count,
            },
        )
        return IngestionJobView(
            job_id=int(res.lastrowid),
            tenant_id=tenant_id,
            policy_document_id=policy_document_id,
            filename=filename,
            job_status=job_status,
            error_code=error_code,
            retry_count=retry_count,
            updated_at_utc=datetime.now(timezone.utc),
        )

    def list_failed_ingestion_jobs(
        self, *, tenant_id: int, limit: int = 50
    ) -> list[IngestionJobView]:
        rows = self._session.execute(
            LIST_FAILED_JOBS_SQL,
            {"tenant_id": tenant_id, "limit": max(1, min(limit, 200))},
        ).mappings().all()
        items: list[IngestionJobView] = []
        for r in rows:
            ts = r.get("updated_at") or datetime.now(timezone.utc)
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
            items.append(
                IngestionJobView(
                    job_id=int(r["job_id"]),
                    tenant_id=int(r["tenant_id"]) if r.get("tenant_id") is not None else None,
                    policy_document_id=int(r["policy_document_id"]) if r.get("policy_document_id") is not None else None,
                    filename=str(r["filename"]),
                    job_status=IngestionJobStatus(r["job_status"]),
                    error_code=r.get("error_code"),
                    retry_count=int(r.get("retry_count") or 0),
                    updated_at_utc=ts,
                )
            )
        return items
