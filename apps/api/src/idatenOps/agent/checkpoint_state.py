"""Privacy-safe checkpoint state for Agent Savitar.

Do not add raw customer notes, policy text, prompts, model responses, or full
proposal drafts to this state. Store references and compact status only.
"""
from __future__ import annotations
from datetime import datetime, timezone
from typing import Literal, NotRequired, TypedDict

class ActivityEvidenceReference(TypedDict):
    activity_id: int
    activity_type: str
    direction: str
    occurred_at_utc: str

def build_activity_references(activities: list[dict[str, object]]) -> list[ActivityEvidenceReference]:
    """Keep only safe activity metadata; discard all free-text fields."""
    references: list[ActivityEvidenceReference] = []
    for item in activities:
        activity_id = item.get("activity_id")
        activity_type = item.get("activity_type")
        direction = item.get("direction")
        occurred_at = item.get("occurred_at_utc")
        if (
            isinstance(activity_id, bool)
            or not isinstance(activity_id, int)
            or activity_id <= 0
            or not isinstance(activity_type, str)
            or not isinstance(direction, str)
            or not isinstance(occurred_at, str)
        ):
            raise ValueError("Activity metadata is incomplete")
        references.append({
            "activity_id": activity_id,
            "activity_type": activity_type,
            "direction": direction,
            "occurred_at_utc": occurred_at,
        })
    if len({item["activity_id"] for item in references}) != len(references):
        raise ValueError("Activity IDs must be unique")
    return references

class SavitarCheckpointState(TypedDict):
    lead_id: int
    run_uuid: str
    status: NotRequired[Literal["queued", "investigating", "completed", "failed"]]
    activity_references: NotRequired[list[ActivityEvidenceReference]]
    intent: NotRequired[Literal["test_drive", "follow_up", "human_review"]]
    supporting_activity_ids: NotRequired[list[int]]
    route: NotRequired[str]
    agent_run_id: NotRequired[int]
    run_started_at_epoch: NotRequired[float]
    model_calls: NotRequired[int]
    tool_calls: NotRequired[int]
    reasoning_steps: NotRequired[int]
    error_codes: NotRequired[list[str]]
    policy_chunk_ids: NotRequired[list[int]]
    policy_evidence_status: NotRequired[str]
    proposal_status: NotRequired[str]
    proposal_route: NotRequired[str]
    proposal_reason_code: NotRequired[str]
    action_proposal_id: NotRequired[int]


def restore_checkpoint_activities(
    *,
    lead_id: int,
    activities: list[dict[str, object]],
    activity_references: list[dict[str, object]],
) -> list[dict[str, object]]:
    """Restore only the exact activity set captured by a prior checkpoint.

    Activity history can change between the first read and a process restart.
    Newer rows must never silently enter an older run's evidence set.
    """
    if not activity_references:
        raise ValueError("Checkpoint has no activity references")

    expected: dict[int, dict[str, object]] = {}
    for reference in activity_references:
        activity_id = reference.get("activity_id")
        if (
            isinstance(activity_id, bool)
            or not isinstance(activity_id, int)
            or activity_id <= 0
            or activity_id in expected
        ):
            raise ValueError("Checkpoint activity references are invalid")
        expected[activity_id] = reference

    found: dict[int, dict[str, object]] = {}
    for activity in activities:
        activity_id = activity.get("activity_id")
        if activity_id not in expected:
            continue
        if isinstance(activity_id, bool) or not isinstance(activity_id, int):
            raise ValueError("Restored activity ID is invalid")
        if activity.get("lead_id") != lead_id:
            raise ValueError("Restored activity belongs to another lead")
        if activity_id in found:
            raise ValueError("Activity source returned duplicate IDs")
        found[activity_id] = activity

    if set(found) != set(expected):
        raise ValueError("One or more checkpoint activities are no longer available")

    restored: list[dict[str, object]] = []
    for activity_id, reference in expected.items():
        activity = found[activity_id]
        if (
            activity.get("activity_type") != reference.get("activity_type")
            or activity.get("direction") != reference.get("direction")
        ):
            raise ValueError("Checkpoint activity metadata has changed")
        actual_time = activity.get("occurred_at_utc")
        expected_time = reference.get("occurred_at_utc")
        if not isinstance(actual_time, str) or not isinstance(expected_time, str):
            raise ValueError("Checkpoint activity timestamp is invalid")
        try:
            actual_dt = datetime.fromisoformat(actual_time.replace("Z", "+00:00"))
            expected_dt = datetime.fromisoformat(expected_time.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError("Checkpoint activity timestamp is invalid") from exc
        if (
            actual_dt.tzinfo is None
            or expected_dt.tzinfo is None
            or actual_dt.astimezone(timezone.utc) != expected_dt.astimezone(timezone.utc)
        ):
            raise ValueError("Checkpoint activity timestamp has changed")
        restored.append(activity)
    return restored
