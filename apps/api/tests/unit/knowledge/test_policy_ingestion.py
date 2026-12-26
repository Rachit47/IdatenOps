import pytest
from idatenops.knowledge.ingestion.hashing import sha256_bytes
from idatenops.knowledge.ingestion.parser import DocumentParser
from idatenops.knowledge.ingestion.models import SourceFormat
import hashlib
from idatenops.knowledge.ingestion.source_storage import (
    PolicySourceStorage, PolicySourceStorageError,
)
from idatenops.knowledge.ingestion.chunking import RecursiveChunker
from idatenops.knowledge.ingestion.models import ParsedDocument, ParsedPage, SourceFormat
from dataclasses import dataclass
from idatenops.knowledge.ingestion.service import PolicyIngestionService
from idatenops.knowledge.ingestion.models import StoredIngestion

# --- From test_hashing.py ---

def test_sha256_is_stable_and_content_based():
    assert sha256_bytes(b"policy") == sha256_bytes(b"policy")
    assert sha256_bytes(b"policy") != sha256_bytes(b"policy v2")

def test_hash_requires_bytes():
    with pytest.raises(TypeError):
        sha256_bytes("policy")


# --- From test_parser.py ---

def test_parse_markdown_utf8_and_format():
    parsed = DocumentParser().parse("rules.md", b"# Returns\n\nKeep records.")
    assert parsed.source_format is SourceFormat.MARKDOWN
    assert parsed.pages[0].page_number == 1
    assert "Keep records" in parsed.pages[0].text

def test_reject_unknown_extension():
    with pytest.raises(ValueError, match="Unsupported"):
        DocumentParser().parse("rules.docx", b"x")

def test_reject_invalid_utf8():
    with pytest.raises(ValueError, match="UTF-8"):
        DocumentParser().parse("rules.txt", b"\xff")

def test_reject_empty_and_oversized():
    parser = DocumentParser()
    with pytest.raises(ValueError, match="empty"):
        parser.parse("a.txt", b"")
    with pytest.raises(ValueError, match="20 MiB"):
        parser.parse("a.txt", b"x" * (parser.MAX_BYTES + 1))


# --- From test_source_storage.py ---

def test_store_and_read_round_trip(tmp_path):
    storage = PolicySourceStorage(tmp_path)
    content = b"# Test policy\nKeep the vehicle inspected."
    key = storage.store(filename="policy.md", content=content)
    assert key == hashlib.sha256(content).hexdigest() + ".md"
    assert storage.read(key) == content

def test_store_same_content_is_idempotent(tmp_path):
    storage = PolicySourceStorage(tmp_path)
    first = storage.store(filename="one.txt", content=b"same")
    second = storage.store(filename="two.txt", content=b"same")
    assert first == second

def test_read_rejects_path_traversal(tmp_path):
    storage = PolicySourceStorage(tmp_path)
    with pytest.raises(ValueError):
        storage.read("../secret.txt")

def test_read_rejects_modified_file(tmp_path):
    storage = PolicySourceStorage(tmp_path)
    content = b"original"
    key = storage.store(filename="source.txt", content=content)
    (tmp_path / key).write_bytes(b"changed")
    with pytest.raises(PolicySourceStorageError):
        storage.read(key)

def test_store_rejects_unsupported_extension(tmp_path):
    storage = PolicySourceStorage(tmp_path)
    with pytest.raises(ValueError):
        storage.store(filename="policy.docx", content=b"text")


# --- From test_chunking.py ---

def test_chunking_keeps_page_and_heading_provenance():
    doc = ParsedDocument("p.md", SourceFormat.MARKDOWN, (ParsedPage(1, "# Warranty\n\n" + "word " * 55),))
    chunks = RecursiveChunker(chunk_size=20, overlap=3).split(doc)
    assert len(chunks) > 1
    assert all(c.page_start == 1 and c.page_end == 1 for c in chunks)
    assert all(c.section_title == "Warranty" for c in chunks)

def test_overlap_repeats_boundary_words():
    doc = ParsedDocument("p.txt", SourceFormat.TEXT, (ParsedPage(1, "one two three four five six seven eight nine ten"),))
    chunks = RecursiveChunker(chunk_size=6, overlap=2).split(doc)
    assert chunks[0].chunk_text.split()[-2:] == chunks[1].chunk_text.split()[:2]

def test_invalid_chunk_settings():
    with pytest.raises(ValueError):
        RecursiveChunker(chunk_size=20, overlap=20)


def test_markdown_chunks_keep_their_own_section_heading():
    document = ParsedDocument(
        "policy.md",
        SourceFormat.MARKDOWN,
        (
            ParsedPage(
                1,
                "# Eligibility\n\nCheck the vehicle.\n\n"
                "## Inspection\n\nConfirm inspection status.",
            ),
        ),
    )

    chunks = RecursiveChunker(chunk_size=20, overlap=2).split(document)

    assert [chunk.section_title for chunk in chunks] == ["Eligibility", "Inspection"]
    assert "# Eligibility" not in chunks[0].chunk_text
    assert "## Inspection" not in chunks[1].chunk_text


def test_exact_chunk_boundary_does_not_create_overlap_only_chunk():
    document = ParsedDocument(
        "policy.txt",
        SourceFormat.TEXT,
        (ParsedPage(1, "one two three four five six"),),
    )

    chunks = RecursiveChunker(chunk_size=6, overlap=2).split(document)

    assert len(chunks) == 1
    assert chunks[0].chunk_text == "one two three four five six"


# --- From test_service.py ---

class Embedder:
    dimensions = 2
    def embed_documents(self, texts): return [[0.1, 0.2] for _ in texts]
class Store:
    def __init__(self, fail=False): self.records=[]; self.fail=fail
    def upsert(self, records):
        if self.fail: raise RuntimeError("chroma offline")
        self.records.extend(records)
class Repo:
    def __init__(self, duplicate=False): self.failed=[]; self.duplicate=duplicate; self.saved=[]
    def save_document_and_chunks(self, **kwargs):
        self.saved.append(kwargs)
        n=len(kwargs["chunks"])
        return StoredIngestion(4, tuple(range(10,10+n)), tuple(f"v{i}" for i in range(n)), self.duplicate)
    def mark_indexing_failed(self, *, policy_document_id, reason_code): self.failed.append((policy_document_id, reason_code))

def build(repo=None, store=None):
    repo=repo or Repo(); store=store or Store()
    service=PolicyIngestionService(repository=repo, parser=DocumentParser(), chunker=RecursiveChunker(chunk_size=20, overlap=2), embedding_provider=Embedder(), vector_store=store)
    return service, repo, store

def test_successful_ingestion_persists_then_indexes():
    service, repo, store=build()
    result=service.ingest(filename="sop.md", content=b"# Follow up\n\n" + b"Call the customer only after approval. "*3, document_code="SOP-1", title="Follow up", version_label="v1")
    assert result.indexed_count == result.chunk_count > 0
    assert len(store.records) == result.chunk_count
    assert len(result.content_sha256) == 64

def test_duplicate_retries_vector_indexing_for_recovery():
    service, repo, store=build(repo=Repo(duplicate=True))
    result=service.ingest(filename="sop.txt", content=b"Text", document_code="SOP-1", title="Title", version_label="v1")
    assert result.duplicate and result.indexed_count == result.chunk_count > 0
    assert len(store.records) == result.chunk_count

def test_vector_failure_emits_safe_reconciliation_signal():
    service, repo, store=build(store=Store(fail=True))
    with pytest.raises(RuntimeError, match="saved, but vector indexing failed"):
        service.ingest(filename="sop.txt", content=b"Text", document_code="SOP-1", title="Title", version_label="v1")
    assert repo.failed == [(4, "VECTOR_INDEXING_FAILED")]

def test_missing_metadata_rejected_before_persistence():
    service, repo, store=build()
    with pytest.raises(ValueError, match="title is required"):
        service.ingest(filename="sop.txt", content=b"Text", document_code="SOP-1", title=" ", version_label="v1")


def test_source_path_factory_runs_only_after_document_validation():
    service, _, _ = build()
    calls = []

    with pytest.raises(ValueError, match="Unsupported file type"):
        service.ingest(
            filename="unsafe.exe",
            content=b"not a supported policy",
            document_code="SOP-1",
            title="Title",
            version_label="v1",
            source_path_factory=lambda: calls.append("stored") or "hash.txt",
        )

    assert calls == []


def test_source_path_factory_is_saved_as_the_authoritative_source_key():
    service, repo, _ = build()
    result = service.ingest(
        filename="sop.txt",
        content=b"Policy content",
        document_code="SOP-1",
        title="Title",
        version_label="v1",
        source_path_factory=lambda: "a" * 64 + ".txt",
    )

    assert result.policy_document_id == 4
    assert repo.saved[0]["source_name"] == "a" * 64 + ".txt"
