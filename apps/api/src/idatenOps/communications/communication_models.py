"""Models for controlled multi-channel customer communications."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class CommChannel(StrEnum):
    """Official approved communication channels only (no unofficial automation)."""

    WHATSAPP_BUSINESS = "whatsapp_business"
    EMAIL = "email"
    SMS = "sms"
    IN_APP = "in_app"


class DeliveryStatus(StrEnum):
    QUEUED = "queued"
    SENT = "sent"
    DELIVERED = "delivered"
    FAILED = "failed"
    BLOCKED_CONSENT = "blocked_consent"
    BLOCKED_OPT_OUT = "blocked_opt_out"
    ESCALATED = "escalated"


class CommunicationTemplate(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    template_code: str = Field(min_length=2, max_length=64)
    channel: CommChannel
    subject_template: str | None = Field(default=None, max_length=200)
    body_template: str = Field(min_length=1, max_length=2000)
    required_variables: frozenset[str] = Field(default_factory=frozenset)
    is_active: bool = True


class DispatchMessageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prospect_id: int = Field(gt=0)
    lead_id: int | None = Field(default=None, gt=0)
    channel: CommChannel
    template_code: str = Field(min_length=2, max_length=64)
    variables: dict[str, str] = Field(default_factory=dict)
    idempotency_key: str = Field(min_length=4, max_length=128)
    recipient_handle: str = Field(min_length=1, max_length=255)
    is_routine_automated: bool = False


class DeliveryRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    comm_message_id: int
    tenant_id: int
    prospect_id: int
    lead_id: int | None = None
    source_proposal_id: int | None = None
    channel: CommChannel
    recipient_handle: str | None = None
    template_code: str
    provider_name: str
    provider_message_id: str | None = None
    idempotency_key: str
    delivery_status: DeliveryStatus
    retry_count: int = 0
    error_code: str | None = None
    escalated: bool = False
    actor_type: str
    actor_id: str
    sent_at_utc: datetime | None = None
    delivered_at_utc: datetime | None = None
    replayed: bool = False


class OptOutRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tenant_id: int
    prospect_id: int
    channel: str
    reason: str | None = None
    opted_out_at_utc: datetime
