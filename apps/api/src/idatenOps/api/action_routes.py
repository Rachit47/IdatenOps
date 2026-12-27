"""Legacy local-only HTTP routes for proposal decisions (deprecated).

Use the authenticated /api/v1/proposals/{proposal_id}/approve and /reject
endpoints in production. Those enforce verified human identity, tenant scope,
and write decided_by_user_id required by chk_proposal_decision.
"""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, status
from pydantic import BaseModel, ConfigDict, Field

from idatenops.api.local_access import require_local_request
from idatenops.actions.approval_service import (
    ActionExecutionError,
    ApprovalError,
    DatabaseOperationFailed,
    DecisionResult,
    InvalidDecision,
    ProposalApprovalService,
    ProposalNotFound,
)

router = APIRouter(
    prefix="/api/action-proposals",
    tags=["Action proposals"],
    dependencies=[Depends(require_local_request)],
)
_service = ProposalApprovalService()


class DecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision_note: str | None = Field(default=None, max_length=500)


class DecisionResponse(BaseModel):
    proposal_id: int
    proposal_status: str
    action_type: str
    business_record_type: str | None = None
    business_record_id: int | None = None
    reason_code: str | None = None
    replayed: bool = False


def _response(result: DecisionResult) -> DecisionResponse:
    return DecisionResponse(
        proposal_id=result.proposal_id,
        proposal_status=result.proposal_status,
        action_type=result.action_type,
        business_record_type=result.business_record_type,
        business_record_id=result.business_record_id,
        reason_code=result.reason_code,
        replayed=result.replayed,
    )


def _decide(proposal_id: int, decision: str, body: DecisionRequest) -> DecisionResponse:
    try:
        result = _service.decide(
            proposal_id=proposal_id,
            decision=decision,
            actor_label="local_operator",
            decision_note=body.decision_note,
        )
        return _response(result)
    except ProposalNotFound as exc:
        raise HTTPException(status_code=404, detail="Proposal not found") from exc
    except InvalidDecision as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except DatabaseOperationFailed as exc:
        raise HTTPException(status_code=503, detail="Database operation failed; no action was confirmed") from exc
    except ActionExecutionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ApprovalError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/{proposal_id}/approve", response_model=DecisionResponse, deprecated=True)
def approve_proposal(
    proposal_id: Annotated[int, Path(gt=0)],
    body: DecisionRequest,
) -> DecisionResponse:
    """Approve a pending proposal and execute it in one database transaction."""
    return _decide(proposal_id, "approve", body)


@router.post("/{proposal_id}/reject", response_model=DecisionResponse, deprecated=True)
def reject_proposal(
    proposal_id: Annotated[int, Path(gt=0)],
    body: DecisionRequest,
) -> DecisionResponse:
    """Reject a pending proposal without creating a business record."""
    return _decide(proposal_id, "reject", body)
