"""Pydantic models for dealerships, settings, locations, and flexible teams."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class DealershipRegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tenant_code: str = Field(min_length=2, max_length=32, pattern=r"^[A-Z0-9_-]+$")
    display_name: str = Field(min_length=2, max_length=160)
    legal_name: str | None = Field(default=None, max_length=200)
    primary_city: str | None = Field(default=None, max_length=100)
    primary_state: str | None = Field(default=None, max_length=100)
    timezone: str = Field(default="Asia/Kolkata", max_length=64)
    owner_email: str = Field(min_length=3, max_length=255)
    owner_display_name: str = Field(min_length=1, max_length=120)
    owner_password: str = Field(min_length=10, max_length=200)


class DealershipProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tenant_id: int
    tenant_code: str
    display_name: str
    legal_name: str | None = None
    primary_city: str | None = None
    primary_state: str | None = None
    timezone: str
    plan_tier: str
    tenant_status: str
    created_at_utc: datetime | None = None


class DealershipSettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    default_autonomy_level: int | None = Field(default=None, ge=1, le=3)
    proposal_ttl_minutes: int | None = Field(default=None, ge=15, le=10080)
    require_approval_for_comms: bool | None = None
    enabled_channels: list[str] | None = None
    operating_hours: dict[str, Any] | None = None
    escalation_thresholds: dict[str, Any] | None = None


class RetailLocationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    location_code: str = Field(min_length=2, max_length=24, pattern=r"^[A-Z0-9_-]+$")
    location_name: str = Field(min_length=2, max_length=160)
    city: str = Field(min_length=1, max_length=100)
    state: str = Field(min_length=1, max_length=100)
    timezone: str = Field(default="Asia/Kolkata", max_length=64)


class RetailLocationView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    location_id: int
    tenant_id: int | None = None
    location_code: str
    location_name: str
    city: str
    state: str
    timezone: str
    is_active: bool


class TeamCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    team_code: str = Field(min_length=2, max_length=40, pattern=r"^[A-Z0-9_-]+$")
    display_name: str = Field(min_length=2, max_length=120)
    location_id: int | None = Field(default=None, gt=0)


class TeamView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    team_id: int
    tenant_id: int
    location_id: int | None = None
    team_code: str
    display_name: str
    is_active: bool
