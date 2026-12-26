"""Pydantic schemas for all 14 deterministic business intelligence metrics."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class StaffPerformanceRow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    team_member_id: int
    display_name: str
    leads_assigned: int = Field(ge=0)
    leads_won: int = Field(ge=0)
    tasks_completed: int = Field(ge=0)
    test_drives_completed: int = Field(ge=0)


class InventoryAgeingBuckets(BaseModel):
    model_config = ConfigDict(extra="forbid")

    days_0_to_30: int = Field(ge=0)
    days_31_to_60: int = Field(ge=0)
    days_61_to_90: int = Field(ge=0)
    days_over_90: int = Field(ge=0)


class ActivityPeriodRow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    period: str
    leads_created: int = Field(ge=0)
    test_drives_booked: int = Field(ge=0)
    tasks_completed: int = Field(ge=0)


class BusinessReportsSnapshot(BaseModel):
    """Complete deterministic BI summary (never computed by an LLM)."""

    model_config = ConfigDict(extra="forbid")

    tenant_id: int
    total_leads: int = Field(ge=0)
    new_leads: int = Field(ge=0)
    overdue_leads: int = Field(ge=0)
    won_leads: int = Field(ge=0)
    lead_conversion_rate: float = Field(ge=0.0, le=1.0)
    avg_lead_response_minutes: float | None = None
    total_tasks: int = Field(ge=0)
    completed_tasks: int = Field(ge=0)
    follow_up_completion_rate: float = Field(ge=0.0, le=1.0)
    test_drives_booked: int = Field(ge=0)
    test_drives_completed: int = Field(ge=0)
    test_drive_completion_rate: float = Field(ge=0.0, le=1.0)
    staff_performance: list[StaffPerformanceRow] = Field(default_factory=list)
    inventory_ageing: InventoryAgeingBuckets
    stock_available: int = Field(ge=0)
    stock_reserved: int = Field(ge=0)
    stock_sold: int = Field(ge=0)
    stock_withdrawn: int = Field(ge=0)
    vehicle_turnover_rate: float = Field(ge=0.0, le=1.0)
    pending_proposals: int = Field(ge=0)
    daily_activity: list[ActivityPeriodRow] = Field(default_factory=list)
    monthly_activity: list[ActivityPeriodRow] = Field(default_factory=list)
