"""Thread-safe in-process observability metrics collector.

Tracks operational latencies (P50/P95), workflow/model/tool/retrieval counts,
proposal/approval outcomes, failure rates, and estimated AI cost.
For multi-worker production deployments, export snapshots to Prometheus/OTel.
"""

from __future__ import annotations

import math
from collections import Counter, deque
from threading import Lock
from typing import Any

_MAX_SAMPLES = 2000


def _percentile(samples: list[float], pct: float) -> float | None:
    if not samples:
        return None
    ordered = sorted(samples)
    if len(ordered) == 1:
        return round(ordered[0], 3)
    rank = (pct / 100.0) * (len(ordered) - 1)
    lo = math.floor(rank)
    hi = math.ceil(rank)
    if lo == hi:
        return round(ordered[lo], 3)
    value = ordered[lo] + (ordered[hi] - ordered[lo]) * (rank - lo)
    return round(value, 3)


class MetricsRegistry:
    """Bounded in-memory counters and latency histograms."""

    def __init__(self, *, max_samples: int = _MAX_SAMPLES) -> None:
        self._lock = Lock()
        self._max_samples = max_samples
        self._request_latencies_ms: deque[float] = deque(maxlen=max_samples)
        self._workflow_durations_ms: deque[float] = deque(maxlen=max_samples)
        self._retrieval_latencies_ms: deque[float] = deque(maxlen=max_samples)
        self._counters: Counter[str] = Counter()
        self._estimated_cost_usd: float = 0.0

    def increment(self, name: str, amount: int = 1) -> None:
        with self._lock:
            self._counters[name] += amount

    def record_request(self, *, status_code: int, duration_ms: float) -> None:
        with self._lock:
            self._request_latencies_ms.append(max(0.0, duration_ms))
            self._counters["http_requests_total"] += 1
            if status_code >= 500:
                self._counters["http_errors_5xx_total"] += 1
            elif status_code >= 400:
                self._counters["http_errors_4xx_total"] += 1

    def record_workflow(
        self,
        *,
        status: str,
        duration_ms: float,
        model_calls: int = 0,
        tool_calls: int = 0,
        retries: int = 0,
        estimated_cost_usd: float = 0.0,
    ) -> None:
        with self._lock:
            self._workflow_durations_ms.append(max(0.0, duration_ms))
            self._counters["workflows_total"] += 1
            self._counters[f"workflows_{status}_total"] += 1
            self._counters["model_calls_total"] += max(0, model_calls)
            self._counters["tool_calls_total"] += max(0, tool_calls)
            self._counters["retries_total"] += max(0, retries)
            if math.isfinite(estimated_cost_usd) and estimated_cost_usd >= 0:
                self._estimated_cost_usd += estimated_cost_usd

    def record_retrieval(self, *, duration_ms: float, failed: bool = False) -> None:
        with self._lock:
            self._retrieval_latencies_ms.append(max(0.0, duration_ms))
            self._counters["retrieval_calls_total"] += 1
            if failed:
                self._counters["retrieval_failures_total"] += 1

    def record_proposal_outcome(self, outcome: str) -> None:
        with self._lock:
            self._counters[f"proposal_outcome_{outcome}_total"] += 1

    def record_approval_outcome(self, outcome: str) -> None:
        with self._lock:
            self._counters[f"approval_outcome_{outcome}_total"] += 1

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            req_samples = list(self._request_latencies_ms)
            wf_samples = list(self._workflow_durations_ms)
            ret_samples = list(self._retrieval_latencies_ms)
            counters = dict(self._counters)
            cost = round(self._estimated_cost_usd, 6)

        total_req = counters.get("http_requests_total", 0)
        total_err = counters.get("http_errors_5xx_total", 0)
        total_wf = counters.get("workflows_total", 0)
        wf_fail = counters.get("workflows_failed_total", 0)

        return {
            "counters": counters,
            "latencies_ms": {
                "http": {
                    "p50": _percentile(req_samples, 50),
                    "p95": _percentile(req_samples, 95),
                    "sample_count": len(req_samples),
                },
                "workflow": {
                    "p50": _percentile(wf_samples, 50),
                    "p95": _percentile(wf_samples, 95),
                    "sample_count": len(wf_samples),
                },
                "retrieval": {
                    "p50": _percentile(ret_samples, 50),
                    "p95": _percentile(ret_samples, 95),
                    "sample_count": len(ret_samples),
                },
            },
            "rates": {
                "http_5xx_rate": round(total_err / total_req, 4) if total_req else 0.0,
                "workflow_failure_rate": round(wf_fail / total_wf, 4) if total_wf else 0.0,
            },
            "estimated_cost_usd": cost,
        }

    def reset(self) -> None:
        with self._lock:
            self._request_latencies_ms.clear()
            self._workflow_durations_ms.clear()
            self._retrieval_latencies_ms.clear()
            self._counters.clear()
            self._estimated_cost_usd = 0.0


_default_metrics = MetricsRegistry()


def get_metrics_registry() -> MetricsRegistry:
    """Return the process-wide metrics registry."""
    return _default_metrics
