"""Deterministic safety checks around policy-grounded recommendations.

This module does not approve or execute business actions. It decides whether a
policy-dependent recommendation may be drafted and validates that citations
refer to evidence actually supplied to the current run.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Iterable

from idatenops.agent.policy_evidence import EvidenceStatus, SavitarPolicyState


class RecommendationDecision(StrEnum):
    ALLOW_DRAFT = "allow_draft"
    BLOCK_NO_EVIDENCE = "block_no_evidence"
    BLOCK_RETRIEVAL_FAILED = "block_retrieval_failed"
    BLOCK_INVALID_CITATION = "block_invalid_citation"


@dataclass(frozen=True, slots=True)
class RecommendationCheck:
    decision: RecommendationDecision
    allowed_citation_chunk_ids: tuple[int, ...]
    reason_code: str


def check_policy_recommendation(
    state: SavitarPolicyState,
    cited_chunk_ids: Iterable[int],
) -> RecommendationCheck:
    """Allow drafting only with current-run verified evidence and valid citations."""
    if state.evidence_status is EvidenceStatus.FAILED:
        return RecommendationCheck(
            RecommendationDecision.BLOCK_RETRIEVAL_FAILED, (), "policy_retrieval_failed"
        )
    if state.evidence_status is not EvidenceStatus.FOUND or not state.evidence:
        return RecommendationCheck(
            RecommendationDecision.BLOCK_NO_EVIDENCE, (), "policy_evidence_unavailable"
        )

    allowed = tuple(dict.fromkeys(item.citation.policy_chunk_id for item in state.evidence))
    cited = tuple(cited_chunk_ids)
    if not cited or any(chunk_id not in allowed for chunk_id in cited):
        return RecommendationCheck(
            RecommendationDecision.BLOCK_INVALID_CITATION,
            allowed,
            "citation_not_in_verified_evidence",
        )
    return RecommendationCheck(RecommendationDecision.ALLOW_DRAFT, allowed, "verified_evidence_cited")


def require_human_approval(approved_by_human: bool) -> bool:
    """A model recommendation can never satisfy the human-approval requirement."""
    return approved_by_human is True
