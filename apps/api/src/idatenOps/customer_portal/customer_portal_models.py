"""Customer-facing portal models (zero internal scores, notes, or staff fields)."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class DocumentVerificationStatus(StrEnum):
    PENDING_REVIEW = "pending_review"
    VERIFIED = "verified"
    REJECTED = "rejected"
    EXPIRED = "expired"


class CustomerProfileView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: int
    prospect_id: int
    display_name: str
    email: str
    city: str
    preferred_contact_channel: str
    contact_permission: str


class CustomerPreferencesUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    preferred_contact_channel: str | None = Field(
        default=None, pattern="^(whatsapp_business|email|sms|in_app|unknown)$"
    )
    contact_permission: str | None = Field(
        default=None, pattern="^(permitted|unknown|do_not_contact)$"
    )


class CustomerEnquiryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    location_id: int = Field(gt=0)
    listing_id: int | None = Field(default=None, gt=0)
    message: str = Field(min_length=5, max_length=1000)


class CustomerDocumentView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: int
    user_id: int
    prospect_id: int
    document_type: str
    original_filename: str
    storage_key: str
    mime_type: str
    size_bytes: int
    content_sha256: str
    verification_status: DocumentVerificationStatus
    rejection_reason: str | None = None
    created_at_utc: datetime


class NotificationView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    notification_id: int
    category: str
    title: str
    body: str
    entity_type: str | None = None
    entity_id: int | None = None
    is_read: bool
    created_at_utc: datetime


class SupportConversationView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conversation_id: int
    customer_user_id: int
    subject: str
    status: str
    escalated_to_admin: bool
    created_at_utc: datetime


class SupportMessageView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message_id: int
    conversation_id: int
    sender_type: str
    body_text: str
    created_at_utc: datetime
