"""Typed models used by Agent Savitar."""

from enum import Enum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator


class LeadIntent(str, Enum):
    """Supported lead-intent classifications."""

    TEST_DRIVE = "test_drive"
    FOLLOW_UP = "follow_up"
    HUMAN_REVIEW = "human_review"


class IntentClassification(BaseModel):
    """Final classification based on ordered lead activity evidence."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    intent: LeadIntent
    reason: str = Field(
        min_length=1,
        max_length=300,
        description="Short reason grounded in the supplied activity evidence.",
    )
    supporting_activity_ids: list[Annotated[int, Field(strict=True, gt=0)]] = Field(
        default_factory=list,
        max_length=100,
        description="IDs of recorded activities that support this classification.",
    )

    @model_validator(mode="after")
    def validate_supporting_activity_ids(self):
        """Require positive, unique activity IDs."""
        ids = self.supporting_activity_ids
        if len(ids) != len(set(ids)):
            raise ValueError("supporting_activity_ids must not contain duplicates")
        return self


class ActivityIntentSignalType(str, Enum):
    """Meaning found in one inbound buyer activity."""

    TEST_DRIVE_REQUESTED = "test_drive_requested"
    TEST_DRIVE_WITHDRAWN = "test_drive_withdrawn"
    NO_SIGNAL = "no_signal"
    UNCLEAR = "unclear"


class ActivityIntentSignal(BaseModel):
    """LLM label for one supplied activity. It is not a business action."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    activity_id: int = Field(
        strict=True,
        gt=0,
        description="Exact positive ID of one activity supplied to the model.",
    )
    signal: ActivityIntentSignalType = Field(
        description=(
            "Meaning expressed by the buyer in this inbound activity. "
            "This label does not establish booking eligibility."
        )
    )


class ActivityIntentBatch(BaseModel):
    """Structured LLM output for the supplied inbound text activities."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    signals: list[ActivityIntentSignal] = Field(
        min_length=1,
        max_length=100,
        description=(
            "Exactly one signal for each inbound free-text activity supplied. "
            "Do not add, omit, or repeat activity IDs."
        ),
    )

    @model_validator(mode="after")
    def validate_unique_activity_ids(self):
        """Reject repeated IDs before the classification layer checks membership."""
        activity_ids = [item.activity_id for item in self.signals]
        if len(activity_ids) != len(set(activity_ids)):
            raise ValueError("signals must not contain duplicate activity IDs")
        return self
