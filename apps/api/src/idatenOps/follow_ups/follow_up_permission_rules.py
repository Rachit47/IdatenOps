"""Deterministic contact-permission checks for internal follow-up tasks."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict

from idatenops.leads.lead_models import ContactPermission


class FollowUpTaskType(StrEnum):
    CALL = "call"
    PREPARE_MESSAGE_DRAFT = "prepare_message_draft"
    REVIEW_CONTACT_PERMISSION = "review_contact_permission"
    REVIEW_INVENTORY_ALTERNATIVE = "review_inventory_alternative"
    VERIFY_LEAD_DETAILS = "verify_lead_details"
    FOLLOW_UP_REVIEW = "follow_up_review"


class FollowUpPermissionDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    allowed: bool
    reason_code: str
    reason: str


_INTERNAL_REVIEW_TASKS = {
    FollowUpTaskType.REVIEW_CONTACT_PERMISSION,
    FollowUpTaskType.REVIEW_INVENTORY_ALTERNATIVE,
    FollowUpTaskType.VERIFY_LEAD_DETAILS,
    FollowUpTaskType.FOLLOW_UP_REVIEW,
}
_OUTREACH_TASKS = {
    FollowUpTaskType.CALL,
    FollowUpTaskType.PREPARE_MESSAGE_DRAFT,
}


def evaluate_follow_up_permission(
    contact_permission: ContactPermission,
    task_type: FollowUpTaskType,
) -> FollowUpPermissionDecision:
    """Allow internal review while blocking outreach without valid permission."""
    if contact_permission is ContactPermission.UNKNOWN:
        if task_type is FollowUpTaskType.REVIEW_CONTACT_PERMISSION:
            return FollowUpPermissionDecision(
                allowed=True,
                reason_code="permission_review_allowed",
                reason="Contact permission is unknown; staff may review and record it.",
            )
        return FollowUpPermissionDecision(
            allowed=False,
            reason_code="permission_unknown",
            reason="Unknown contact permission allows only a permission-review task.",
        )

    if contact_permission is ContactPermission.DO_NOT_CONTACT:
        if task_type in _OUTREACH_TASKS:
            return FollowUpPermissionDecision(
                allowed=False,
                reason_code="do_not_contact_blocks_outreach",
                reason="Do-not-contact status blocks calls and message drafts.",
            )
        if task_type in _INTERNAL_REVIEW_TASKS:
            return FollowUpPermissionDecision(
                allowed=True,
                reason_code="internal_review_allowed",
                reason="Internal record review is allowed; no customer contact is made.",
            )

    if contact_permission is ContactPermission.PERMITTED:
        return FollowUpPermissionDecision(
            allowed=True,
            reason_code="contact_permission_permitted",
            reason="The recorded contact-permission state allows this task type.",
        )

    # Default deny for any unmatched permission/task combination.
    return FollowUpPermissionDecision(
        allowed=False,
        reason_code="permission_rule_unmatched",
        reason="No permission rule allows this task type for the current consent state.",
    )
