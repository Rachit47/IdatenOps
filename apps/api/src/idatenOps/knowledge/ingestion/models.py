"""Typed values shared by the policy ingestion pipeline."""
from __future__ import annotations
from dataclasses import dataclass
from enum import StrEnum

class SourceFormat(StrEnum):
    PDF = "pdf"
    MARKDOWN = "markdown"
    TEXT = "text"

@dataclass(frozen=True, slots=True)
class ParsedPage:
    page_number: int
    text: str

@dataclass(frozen=True, slots=True)
class ParsedDocument:
    source_name: str
    source_format: SourceFormat
    pages: tuple[ParsedPage, ...]

@dataclass(frozen=True, slots=True)
class DocumentChunk:
    chunk_index: int
    chunk_text: str
    section_title: str | None
    page_start: int | None
    page_end: int | None

@dataclass(frozen=True, slots=True)
class StoredIngestion:
    policy_document_id: int
    policy_chunk_ids: tuple[int, ...]
    vector_record_ids: tuple[str, ...]
    duplicate: bool = False

@dataclass(frozen=True, slots=True)
class IngestionResult:
    policy_document_id: int
    chunk_count: int
    indexed_count: int
    content_sha256: str
    duplicate: bool


@dataclass(frozen=True, slots=True)
class PolicyChunkForReindex:
    """A persisted MySQL chunk needed to rebuild its Chroma record."""

    policy_chunk_id: int
    chunk_index: int
    chunk_text: str
    section_title: str | None
    vector_record_id: str
    page_start: int | None = None
    page_end: int | None = None


@dataclass(frozen=True, slots=True)
class PolicyDocumentForReindex:
    """Authoritative policy metadata and chunks loaded from MySQL."""

    policy_document_id: int
    document_code: str
    title: str
    version_label: str
    source_path: str
    content_sha256: str | None
    chunks: tuple[PolicyChunkForReindex, ...]
    tenant_id: int | None = None
    audience: str = "internal"
