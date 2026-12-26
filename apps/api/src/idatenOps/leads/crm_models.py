"""CRM models for prospects, leads, notes, duplicate detection, and pipeline views."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator


class LeadStage(StrEnum):
    NEW = "new"
    ATTEMPTED_CONTACT = "attempted_contact"
    CONTACTED = "contacted"
    QUALIFIED = "qualified"
    TEST_DRIVE_REQUESTED = "test_drive_requested"
    NEGOTIATION = "negotiation"
    WON = "won"
    LOST = "lost"
    INVALID = "invalid"


TERMINAL_LEAD_STAGES: frozenset[LeadStage] = frozenset({
    LeadStage.WON,
    LeadStage.LOST,
    LeadStage.INVALID,
})

ALLOWED_STAGE_TRANSITIONS: dict[LeadStage, frozenset[LeadStage]] = {
    LeadStage.NEW: frozenset({LeadStage.ATTEMPTED_CONTACT, LeadStage.CONTACTED, LeadStage.QUALIFIED, LeadStage.TEST_DRIVE_REQUESTED, LeadStage.LOST, LeadStage.INVALID}),
    LeadStage.ATTEMPTED_CONTACT: frozenset({LeadStage.CONTACTED, LeadStage.QUALIFIED, LeadStage.TEST_DRIVE_REQUESTED, LeadStage.LOST, LeadStage.INVALID}),
    LeadStage.CONTACTED: frozenset({LeadStage.QUALIFIED, LeadStage.TEST_DRIVE_REQUESTED, LeadStage.NEGOTIATION, LeadStage.LOST, LeadStage.INVALID}),
    LeadStage.QUALIFIED: frozenset({LeadStage.TEST_DRIVE_REQUESTED, LeadStage.NEGOTIATION, LeadStage.WON, LeadStage.LOST, LeadStage.INVALID}),
    LeadStage.TEST_DRIVE_REQUESTED: frozenset({LeadStage.QUALIFIED, LeadStage.NEGOTIATION, LeadStage.WON, LeadStage.LOST, LeadStage.INVALID}),
    LeadStage.NEGOTIATION: frozenset({LeadStage.WON, LeadStage.LOST, LeadStage.TEST_DRIVE_REQUESTED}),
    LeadStage.WON: frozenset(),
    LeadStage.LOST: frozenset({LeadStage.NEW}),
    LeadStage.INVALID: frozenset(),
}


class ProspectCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str = Field(min_length=1, max_length=120)
    email: str | None = Field(default=None, max_length=255)
    phone_e164: str | None = Field(default=None, pattern=r"^\+[1-9]\d{6,14}$")
    city: str = Field(min_length=1, max_length=100)
    preferred_contact_channel: str = Field(default="unknown", max_length=24)
    contact_permission: str = Field(default="unknown", pattern="^(permitted|unknown|do_not_contact)$")
    budget_min: Decimal | None = Field(default=None, ge=0)
    budget_max: Decimal | None = Field(default=None, ge=0)
    preferred_make: str | None = Field(default=None, max_length=80)
    preferred_model: str | None = Field(default=None, max_length=100)
    preferred_body_type: str | None = Field(default=None, max_length=32)
    preferred_fuel_type: str | None = Field(default=None, max_length=24)
    preferred_transmission: str | None = Field(default=None, max_length=24)
    purchase_timeframe: str = Field(default="unknown", max_length=32)

    @model_validator(mode="after")
    def check_budget(self):
        if self.budget_min is not None and self.budget_max is not None and self.budget_max < self.budget_min:
            raise ValueError("budget_max must be >= budget_min")
        return self


class ProspectView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prospect_id: int
    tenant_id: int
    prospect_code: str
    display_name: str
    email: str | None = None
    phone_e164: str | None = None
    city: str
    preferred_contact_channel: str
    contact_permission: str
    budget_min: Decimal | None = None
    budget_max: Decimal | None = None
    preferred_make: str | None = None
    preferred_model: str | None = None
    preferred_body_type: str | None = None
    preferred_fuel_type: str | None = None
    preferred_transmission: str | None = None
    purchase_timeframe: str = "unknown"


class LeadCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prospect_id: int = Field(gt=0)
    location_id: int = Field(gt=0)
    lead_source: str = Field(min_length=1, max_length=32)
    assigned_team_member_id: int | None = Field(default=None, gt=0)
    primary_listing_id: int | None = Field(default=None, gt=0)
    requested_budget_min: Decimal | None = Field(default=None, ge=0)
    requested_budget_max: Decimal | None = Field(default=None, ge=0)
    requested_make: str | None = Field(default=None, max_length=80)
    requested_model: str | None = Field(default=None, max_length=100)
    requested_body_type: str | None = Field(default=None, max_length=32)
    requested_fuel_type: str | None = Field(default=None, max_length=24)
    requested_transmission: str | None = Field(default=None, max_length=24)
    purchase_timeframe: str = Field(default="unknown", max_length=32)
    next_follow_up_at_utc: datetime | None = None


class LeadRecordView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lead_id: int
    tenant_id: int
    lead_code: str
    prospect_id: int
    location_id: int
    assigned_team_member_id: int | None = None
    primary_listing_id: int | None = None
    lead_source: str
    stage: LeadStage
    requested_budget_min: Decimal | None = None
    requested_budget_max: Decimal | None = None
    requested_make: str | None = None
    requested_model: str | None = None
    requested_body_type: str | None = None
    requested_fuel_type: str | None = None
    requested_transmission: str | None = None
    purchase_timeframe: str = "unknown"
    next_follow_up_at_utc: datetime | None = None
    last_contact_at_utc: datetime | None = None
    closed_at_utc: datetime | None = None
    closed_reason: str | None = None
    created_at_utc: datetime | None = None


class LeadFilterParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stage: LeadStage | None = None
    location_id: int | None = Field(default=None, gt=0)
    assigned_team_member_id: int | None = Field(default=None, gt=0)
    preferred_body_type: str | None = Field(default=None, max_length=32)
    search: str | None = Field(default=None, max_length=100)
    overdue_only: bool = False
    sort_by: str = Field(default="created_at", pattern="^(created_at|next_follow_up_at|stage|lead_id)$")
    sort_dir: str = Field(default="desc", pattern="^(asc|desc)$")
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=25, ge=1, le=100)


class LeadNoteCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note_text: str = Field(min_length=1, max_length=4000)
    is_private: bool = True


class LeadNoteView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lead_note_id: int
    tenant_id: int
    lead_id: int
    author_user_id: int | None = None
    author_type: str
    note_text: str
    is_private: bool
    created_at_utc: datetime


class DuplicateCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lead_id: int
    lead_code: str
    prospect_id: int
    stage: LeadStage
    match_reason: str
