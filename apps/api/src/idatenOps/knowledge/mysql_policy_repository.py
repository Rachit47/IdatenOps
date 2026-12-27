"""MySQL-backed policy evidence lookup.

MySQL is the source of truth for policy text, approval status and effective
 dates. Chroma is used only to find candidate vector IDs.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any, ContextManager
from contextlib import contextmanager
from datetime import date, datetime
from sqlalchemy import bindparam, text
from sqlalchemy.orm import Session

from idatenops.knowledge.retrieval import PolicyEvidenceRecord
from idatenops.knowledge.vector_store import ALLOWED_POLICY_AUDIENCES


class PolicyRepositoryError(RuntimeError):
    """Raised when authoritative policy evidence cannot be loaded."""


SessionScopeFactory = Callable[[], ContextManager[Session]]


_POLICY_EVIDENCE_BASE_SELECT = """
    SELECT
        pc.policy_chunk_id,
        pc.policy_document_id,
        pc.vector_record_id,
        pc.chunk_text,
        pc.section_title,
        pd.tenant_id,
        pd.audience,
        pd.document_code,
        pd.title,
        pd.version_label,
        pd.status,
        pd.effective_from,
        pd.effective_to
    FROM policy_chunks AS pc
    INNER JOIN policy_documents AS pd
        ON pd.policy_document_id = pc.policy_document_id
    WHERE pc.vector_record_id IN :vector_ids
      AND LOWER(pd.status) = :approved_status
      AND (pd.effective_from IS NULL OR pd.effective_from <= :as_of)
      AND (pd.effective_to IS NULL OR pd.effective_to >= :as_of)
"""

_POLICY_EVIDENCE_QUERY = text(_POLICY_EVIDENCE_BASE_SELECT).bindparams(
    bindparam("vector_ids", expanding=True)
)

_POLICY_EVIDENCE_TENANT_QUERY = text(
    _POLICY_EVIDENCE_BASE_SELECT + " AND pd.tenant_id = :tenant_id\n"
).bindparams(bindparam("vector_ids", expanding=True))

_POLICY_EVIDENCE_TENANT_AUDIENCE_QUERY = text(
    _POLICY_EVIDENCE_BASE_SELECT
    + " AND pd.tenant_id = :tenant_id\n"
    + " AND LOWER(pd.audience) IN :allowed_audiences\n"
).bindparams(
    bindparam("vector_ids", expanding=True),
    bindparam("allowed_audiences", expanding=True),
)

_POLICY_EVIDENCE_AUDIENCE_QUERY = text(
    _POLICY_EVIDENCE_BASE_SELECT + " AND LOWER(pd.audience) IN :allowed_audiences\n"
).bindparams(
    bindparam("vector_ids", expanding=True),
    bindparam("allowed_audiences", expanding=True),
)


def _default_session_scope() -> ContextManager[Session]:
    """Adapt the existing FastAPI DB dependency without opening it at import."""
    from idatenops.infrastructure.database import get_db_session

    return contextmanager(get_db_session)()


class MySQLPolicyEvidenceRepository:
    """Load approved, currently effective policy rows from MySQL.

    The repository deliberately ignores Chroma's copied text and metadata.
    It returns only rows whose vector IDs exist in MySQL and whose parent
    policy is approved and effective on the requested date.
    """

    def __init__(
        self,
        session_scope_factory: SessionScopeFactory | None = None,
        *,
        approved_status: str = "approved",
    ) -> None:
        if not approved_status or not approved_status.strip():
            raise ValueError("approved_status must not be empty")
        self._session_scope_factory = session_scope_factory or _default_session_scope
        self._approved_status = approved_status.strip().casefold()

    def get_by_vector_ids(
        self,
        vector_record_ids: Sequence[str],
        *,
        as_of: date,
        tenant_id: int | None = None,
        allowed_audiences: Sequence[str] | frozenset[str] | None = None,
    ) -> Sequence[PolicyEvidenceRecord]:
        """Return source records for known IDs, filtering approval, dates, tenant, and audience."""
        if not isinstance(as_of, date) or isinstance(as_of, datetime):
            raise TypeError("as_of must be a date")
        if tenant_id is not None and (isinstance(tenant_id, bool) or tenant_id <= 0):
            raise ValueError("tenant_id must be a positive integer.")

        normalized_audiences: list[str] | None = None
        if allowed_audiences is not None:
            normalized_audiences = sorted({
                str(a).strip().casefold() for a in allowed_audiences if str(a).strip()
            })
            if not normalized_audiences or any(a not in ALLOWED_POLICY_AUDIENCES for a in normalized_audiences):
                raise ValueError("allowed_audiences must contain valid policy audiences.")

        cleaned_ids: list[str] = []
        seen: set[str] = set()
        for value in vector_record_ids:
            if not isinstance(value, str) or not value.strip():
                raise ValueError("vector record IDs must be non-empty strings")
            record_id = value.strip()
            if len(record_id) > 120:
                raise ValueError("vector record IDs cannot exceed 120 characters")
            if record_id not in seen:
                cleaned_ids.append(record_id)
                seen.add(record_id)

        if not cleaned_ids:
            return ()

        params: dict[str, Any] = {
            "vector_ids": cleaned_ids,
            "approved_status": self._approved_status,
            "as_of": as_of,
        }
        if tenant_id is not None and normalized_audiences is not None:
            statement = _POLICY_EVIDENCE_TENANT_AUDIENCE_QUERY
            params["tenant_id"] = tenant_id
            params["allowed_audiences"] = normalized_audiences
        elif tenant_id is not None:
            statement = _POLICY_EVIDENCE_TENANT_QUERY
            params["tenant_id"] = tenant_id
        elif normalized_audiences is not None:
            statement = _POLICY_EVIDENCE_AUDIENCE_QUERY
            params["allowed_audiences"] = normalized_audiences
        else:
            statement = _POLICY_EVIDENCE_QUERY

        try:
            with self._session_scope_factory() as session:
                rows = session.execute(statement, params).mappings().all()
        except Exception as exc:
            raise PolicyRepositoryError(
                "Could not load authoritative policy evidence"
            ) from exc

        records: list[PolicyEvidenceRecord] = []
        for row in rows:
            data: dict[str, Any] = dict(row)
            records.append(PolicyEvidenceRecord(**data))
        return tuple(records)
