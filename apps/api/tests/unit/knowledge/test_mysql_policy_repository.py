from __future__ import annotations

from contextlib import contextmanager
from datetime import date

import pytest

from idatenops.knowledge.mysql_policy_repository import (
    MySQLPolicyEvidenceRepository,
    PolicyRepositoryError,
)


class FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def mappings(self):
        return self

    def all(self):
        return self._rows


class FakeSession:
    def __init__(self, rows=(), error=None):
        self.rows = rows
        self.error = error
        self.calls = []

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def execute(self, statement, params):
        self.calls.append((statement, params))
        if self.error:
            raise self.error
        return FakeResult(self.rows)


def scope_for(session):
    @contextmanager
    def scope():
        yield session
    return scope


def sample_row():
    return {
        "policy_chunk_id": 11,
        "policy_document_id": 3,
        "vector_record_id": "policy-3-chunk-11",
        "chunk_text": "A test drive requires an eligible vehicle.",
        "section_title": "Eligibility",
        "document_code": "TEST_DRIVE_SOP",
        "title": "Test Drive SOP",
        "version_label": "v1",
        "status": "approved",
        "effective_from": date(2026, 1, 1),
        "effective_to": None,
    }


def test_repository_maps_mysql_rows_to_policy_evidence():
    session = FakeSession([sample_row()])
    repository = MySQLPolicyEvidenceRepository(scope_for(session))

    result = repository.get_by_vector_ids(
        ["policy-3-chunk-11"], as_of=date(2026, 11, 1)
    )

    assert len(result) == 1
    assert result[0].policy_chunk_id == 11
    assert result[0].document_code == "TEST_DRIVE_SOP"
    assert result[0].effective_from == date(2026, 1, 1)
    assert session.calls[0][1]["approved_status"] == "approved"
    assert session.calls[0][1]["as_of"] == date(2026, 11, 1)


def test_repository_deduplicates_ids_before_query():
    session = FakeSession([])
    repository = MySQLPolicyEvidenceRepository(scope_for(session))

    result = repository.get_by_vector_ids(
        ["chunk-a", "chunk-a", "chunk-b"], as_of=date(2026, 11, 1)
    )

    assert result == ()
    assert session.calls[0][1]["vector_ids"] == ["chunk-a", "chunk-b"]


def test_repository_skips_query_for_empty_ids():
    session = FakeSession([])
    repository = MySQLPolicyEvidenceRepository(scope_for(session))

    assert repository.get_by_vector_ids([], as_of=date(2026, 11, 1)) == ()
    assert session.calls == []


@pytest.mark.parametrize("bad_ids", [[""], ["x" * 121], [None]])
def test_repository_rejects_invalid_vector_ids(bad_ids):
    repository = MySQLPolicyEvidenceRepository(scope_for(FakeSession()))
    with pytest.raises(ValueError):
        repository.get_by_vector_ids(bad_ids, as_of=date(2026, 11, 1))


def test_repository_wraps_database_failure_without_leaking_details():
    repository = MySQLPolicyEvidenceRepository(
        scope_for(FakeSession(error=RuntimeError("private SQL details")))
    )

    with pytest.raises(PolicyRepositoryError) as error:
        repository.get_by_vector_ids(["chunk-a"], as_of=date(2026, 11, 1))

    assert "private SQL details" not in str(error.value)


def test_approved_status_must_be_non_empty():
    with pytest.raises(ValueError):
        MySQLPolicyEvidenceRepository(scope_for(FakeSession()), approved_status=" ")
