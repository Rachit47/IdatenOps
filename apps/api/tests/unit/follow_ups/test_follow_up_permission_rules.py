from idatenops.follow_ups.follow_up_permission_rules import (
    FollowUpTaskType,
    evaluate_follow_up_permission,
)
from idatenops.leads.lead_models import ContactPermission


def test_unknown_permission_allows_only_permission_review():
    allowed = evaluate_follow_up_permission(
        ContactPermission.UNKNOWN,
        FollowUpTaskType.REVIEW_CONTACT_PERMISSION,
    )
    blocked = evaluate_follow_up_permission(
        ContactPermission.UNKNOWN,
        FollowUpTaskType.FOLLOW_UP_REVIEW,
    )
    assert allowed.allowed is True
    assert blocked.allowed is False
    assert blocked.reason_code == "permission_unknown"


def test_do_not_contact_blocks_calls_but_allows_internal_review():
    call = evaluate_follow_up_permission(
        ContactPermission.DO_NOT_CONTACT,
        FollowUpTaskType.CALL,
    )
    review = evaluate_follow_up_permission(
        ContactPermission.DO_NOT_CONTACT,
        FollowUpTaskType.FOLLOW_UP_REVIEW,
    )
    assert call.allowed is False
    assert review.allowed is True


def test_permitted_contact_allows_a_call_task():
    result = evaluate_follow_up_permission(
        ContactPermission.PERMITTED,
        FollowUpTaskType.CALL,
    )
    assert result.allowed is True
