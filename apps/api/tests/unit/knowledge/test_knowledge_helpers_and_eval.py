import math
import pytest
from idatenops.knowledge.embeddings import validate_embedding
from idatenops.knowledge.evaluation import (
    RetrievalCase, evaluate_cases, hit_rate_at_k, mean_reciprocal_rank,
    precision_at_k, recall_at_k, reciprocal_rank,
)
from starlette.requests import Request
from idatenops.infrastructure.settings import AppSettings
from idatenops.main import create_app
import idatenops.knowledge.dependencies as dependencies
from idatenops.knowledge.observability.events import (
    RetrievalEvent, RetrievalOutcome, safe_failure_code,
)

# --- From test_embeddings.py ---

def test_validate_embedding_accepts_numeric_values_and_returns_floats():
    assert validate_embedding([1, 2.5], expected_dimensions=2) == [1.0, 2.5]


@pytest.mark.parametrize("values", [[1], [1, float("nan")], [1, float("inf")], [True, 0], ["1", 0]])
def test_validate_embedding_rejects_invalid_values(values):
    with pytest.raises(ValueError):
        validate_embedding(values, expected_dimensions=2)


def test_validate_embedding_rejects_non_positive_expected_dimensions():
    with pytest.raises(ValueError):
        validate_embedding([1], expected_dimensions=0)


# --- From test_evaluation.py ---

class FakeRunner:
    def __init__(self, results):
        self.results = results

    def retrieve_ids(self, query, *, top_k):
        return self.results[query][:top_k]


def test_metrics_for_ranked_results():
    relevant = frozenset({2, 3, 4})
    retrieved = [1, 2, 3]
    assert recall_at_k(retrieved, relevant, 2) == 1 / 3
    assert precision_at_k(retrieved, relevant, 2) == 1 / 2
    assert reciprocal_rank(retrieved, relevant) == 1 / 2
    assert hit_rate_at_k(retrieved, relevant, 2) == 1.0


def test_evaluate_dataset_returns_repeatable_aggregate_metrics():
    cases = [
        RetrievalCase("q1", "test drive cancellation", frozenset({2})),
        RetrievalCase("q2", "refund process", frozenset({5})),
    ]
    report = evaluate_cases(cases, FakeRunner({"test drive cancellation": [2, 8], "refund process": [7, 5]}), k=2)
    assert report.case_count == 2
    assert report.mean_recall == 1.0
    assert report.mrr == 0.75
    assert report.hit_rate == 1.0


def test_empty_mrr_is_zero():
    assert mean_reciprocal_rank([]) == 0.0


# --- From test_dependencies.py ---

def _request(app):
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/",
            "headers": [],
            "query_string": b"",
            "server": ("127.0.0.1", 8000),
            "client": ("127.0.0.1", 50000),
            "scheme": "http",
            "app": app,
        }
    )


def test_policy_runtime_is_created_lazily_and_cached_per_app(monkeypatch):
    app = create_app(AppSettings("local", False, False))
    created = object()
    calls = []

    def fake_builder(*, settings):
        calls.append(settings)
        return created

    monkeypatch.setattr(dependencies, "build_policy_knowledge_runtime", fake_builder)
    request = _request(app)

    first = dependencies.get_policy_knowledge_runtime(request)
    second = dependencies.get_policy_knowledge_runtime(request)

    assert first is created
    assert second is created
    assert calls == [app.state.settings]


def test_policy_runtime_dependency_returns_service_unavailable_when_optional_stack_missing(
    monkeypatch,
):
    from fastapi import HTTPException
    import pytest

    app = create_app(AppSettings("local", False, False))

    def fail_builder(*, settings):
        raise RuntimeError("optional model package missing")

    monkeypatch.setattr(dependencies, "build_policy_knowledge_runtime", fail_builder)

    with pytest.raises(HTTPException) as error:
        dependencies.get_policy_knowledge_runtime(_request(app))

    assert error.value.status_code == 503
    assert "optional model package" not in error.value.detail


# --- From test_events.py ---

def test_event_contains_only_operational_fields():
    event = RetrievalEvent("run-1", RetrievalOutcome.FOUND, 12, 8, 4, 3)
    payload = event.to_safe_dict()
    assert payload["outcome"] == RetrievalOutcome.FOUND
    assert "query" not in payload
    assert "chunk_text" not in payload
    assert "exception_message" not in payload


def test_failed_event_requires_stable_failure_code():
    with pytest.raises(ValueError):
        RetrievalEvent("run-1", RetrievalOutcome.FAILED, 2, 0, 0, 0)


def test_counts_must_be_consistent():
    with pytest.raises(ValueError):
        RetrievalEvent("run-1", RetrievalOutcome.FOUND, 2, 2, 3, 1)


def test_failure_mapping_does_not_expose_message():
    error = RuntimeError("secret database password and customer query")
    assert safe_failure_code(error) == "retrieval_internal_error"
