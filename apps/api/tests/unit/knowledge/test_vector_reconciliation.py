import pytest

from idatenops.knowledge.reconciliation import reconcile_policy_vectors


class FakeRepository:
    def __init__(self, ids):
        self.ids = ids

    def get_vector_record_ids(self, *, policy_document_id):
        return self.ids


class FakeVectorStore:
    def __init__(self, ids):
        self.ids = ids

    def existing_ids(self, vector_record_ids):
        return [item for item in vector_record_ids if item in self.ids]


def test_reconciliation_reports_missing_chroma_vectors_without_mutating():
    report = reconcile_policy_vectors(
        policy_document_id=7,
        repository=FakeRepository(["v1", "v2", "v3"]),
        vector_store=FakeVectorStore({"v1", "v3"}),
    )
    assert report.expected_count == 3
    assert report.present_ids == ("v1", "v3")
    assert report.missing_ids == ("v2",)
    assert report.is_complete is False


def test_reconciliation_reports_complete_index():
    report = reconcile_policy_vectors(
        policy_document_id=8,
        repository=FakeRepository(["v1", "v2"]),
        vector_store=FakeVectorStore({"v1", "v2"}),
    )
    assert report.is_complete is True
    assert report.missing_ids == ()


def test_reconciliation_rejects_duplicate_mysql_ids():
    with pytest.raises(RuntimeError, match="duplicate or empty"):
        reconcile_policy_vectors(
            policy_document_id=8,
            repository=FakeRepository(["v1", "v1"]),
            vector_store=FakeVectorStore({"v1"}),
        )
