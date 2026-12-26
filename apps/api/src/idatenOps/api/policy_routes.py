"""Local-only API routes for policy ingestion and vector re-indexing.

These routes are disabled in production. They are not a substitute for the
future authenticated policy-management permissions planned for Phase 9.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Path as PathParam
from fastapi import Response, UploadFile, status
from pydantic import BaseModel, ConfigDict

from idatenops.api.local_access import require_local_request
from idatenops.knowledge.dependencies import get_policy_knowledge_runtime
from idatenops.knowledge.mysql_ingestion_repository import (
    PolicyIngestionPersistenceError,
    PolicyVersionConflictError,
)
from idatenops.knowledge.reindexing import (
    PolicyDocumentNotFoundError,
    PolicyReindexError,
    PolicySourceIntegrityError,
    PolicySourceUnavailableError,
)
from idatenops.knowledge.runtime import PolicyKnowledgeRuntime
from idatenops.knowledge.ingestion.source_storage import PolicySourceStorageError

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/policies", tags=["Policy management"])
MAX_UPLOAD_BYTES = 20 * 1024 * 1024
_ALLOWED_SUFFIXES = {".pdf", ".md", ".markdown", ".txt", ".text"}


class PolicyIngestionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    policy_document_id: int
    chunk_count: int
    indexed_count: int
    content_sha256: str
    duplicate: bool


class PolicyReindexResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    policy_document_id: int
    indexed_count: int
    vector_record_ids: tuple[str, ...]
    content_sha256: str


def _validate_filename(filename: str | None) -> str:
    if not filename or not filename.strip():
        raise HTTPException(status_code=422, detail="A source filename is required.")
    if (
        Path(filename).name != filename
        or "/" in filename
        or "\\" in filename
        or Path(filename).suffix.lower() not in _ALLOWED_SUFFIXES
    ):
        raise HTTPException(
            status_code=415,
            detail="Use a PDF, Markdown or TXT file name without a path.",
        )
    return filename


@router.post(
    "",
    response_model=PolicyIngestionResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_local_request)],
    summary="Upload and index a policy document",
)
def upload_policy_document(
    response: Response,
    file: Annotated[UploadFile, File(description="PDF, Markdown or TXT policy source")],
    document_code: Annotated[str, Form(min_length=1, max_length=100)],
    title: Annotated[str, Form(min_length=1, max_length=200)],
    version_label: Annotated[str, Form(min_length=1, max_length=40)],
    runtime: Annotated[PolicyKnowledgeRuntime, Depends(get_policy_knowledge_runtime)],
) -> PolicyIngestionResponse:
    """Store the original file, persist draft policy chunks, then index vectors."""
    try:
        filename = _validate_filename(file.filename)
        content = file.file.read(MAX_UPLOAD_BYTES + 1)
    finally:
        file.file.close()

    if not content:
        raise HTTPException(status_code=422, detail="The uploaded file is empty.")
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail="Policy files cannot exceed 20 MiB.",
        )

    try:
        result = runtime.ingest_policy_source(
            filename=filename,
            content=content,
            document_code=document_code,
            title=title,
            version_label=version_label,
        )
    except PolicyVersionConflictError as exc:
        raise HTTPException(
            status_code=409,
            detail="This policy code and version already exist with different content.",
        ) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except (PolicyIngestionPersistenceError, PolicySourceStorageError, RuntimeError) as exc:
        logger.exception("Policy ingestion failed")
        raise HTTPException(
            status_code=503,
            detail=(
                "Policy ingestion did not complete. Check service health and "
                "reconcile the policy before retrying."
            ),
        ) from exc

    if result.duplicate:
        response.status_code = status.HTTP_200_OK
    return PolicyIngestionResponse(
        policy_document_id=result.policy_document_id,
        chunk_count=result.chunk_count,
        indexed_count=result.indexed_count,
        content_sha256=result.content_sha256,
        duplicate=result.duplicate,
    )


@router.post(
    "/{policy_document_id}/reindex",
    response_model=PolicyReindexResponse,
    dependencies=[Depends(require_local_request)],
    summary="Rebuild Chroma vectors from the retained source file",
)
def reindex_policy_document(
    policy_document_id: Annotated[int, PathParam(gt=0)],
    runtime: Annotated[PolicyKnowledgeRuntime, Depends(get_policy_knowledge_runtime)],
) -> PolicyReindexResponse:
    """Re-index a policy using MySQL IDs and hash-verified retained source bytes."""
    try:
        result = runtime.reindex_policy_document(
            policy_document_id=policy_document_id
        )
    except PolicyDocumentNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Policy document not found.") from exc
    except PolicySourceUnavailableError as exc:
        raise HTTPException(
            status_code=409,
            detail="The retained policy source is unavailable; re-upload or repair it before re-indexing.",
        ) from exc
    except PolicySourceIntegrityError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except PolicyIngestionPersistenceError as exc:
        logger.exception("Policy re-index database lookup failed")
        raise HTTPException(
            status_code=503,
            detail="The policy could not be loaded from MySQL for re-indexing.",
        ) from exc
    except (PolicyReindexError, RuntimeError) as exc:
        logger.exception("Policy re-index failed")
        raise HTTPException(
            status_code=503,
            detail="Policy re-indexing did not complete. Check service health and retry after reconciliation.",
        ) from exc

    return PolicyReindexResponse(
        policy_document_id=result.policy_document_id,
        indexed_count=result.indexed_count,
        vector_record_ids=result.vector_record_ids,
        content_sha256=result.content_sha256,
    )
