"""Parameterized MySQL 8 repository for the Customer Portal (self-only isolation)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from idatenops.customer_portal.customer_portal_models import (
    CustomerDocumentView,
    CustomerPreferencesUpdate,
    CustomerProfileView,
    DocumentVerificationStatus,
    NotificationView,
    SupportConversationView,
    SupportMessageView,
)

GET_CUSTOMER_PROFILE_SQL = text(
    """
    SELECT u.user_id, u.email, u.display_name,
           p.prospect_id, p.city, p.preferred_contact_channel, p.contact_permission
    FROM user_accounts u
    JOIN prospects p ON p.prospect_id = u.linked_prospect_id AND p.tenant_id = u.tenant_id
    WHERE u.tenant_id = :tenant_id AND u.user_id = :user_id
      AND u.identity_type = 'customer'
    """
)

LIST_CUSTOMER_ENQUIRIES_SQL = text(
    """
    SELECT lead_id, lead_code, stage, primary_listing_id, created_at AS created_at_utc
    FROM sales_leads
    WHERE tenant_id = :tenant_id AND prospect_id = :prospect_id
    ORDER BY created_at DESC, lead_id DESC
    """
)

SAVE_VEHICLE_SQL = text(
    """
    INSERT IGNORE INTO customer_saved_vehicles (tenant_id, user_id, listing_id)
    VALUES (:tenant_id, :user_id, :listing_id)
    """
)

REMOVE_SAVED_VEHICLE_SQL = text(
    """
    DELETE FROM customer_saved_vehicles
    WHERE tenant_id = :tenant_id AND user_id = :user_id AND listing_id = :listing_id
    """
)

INSERT_DOC_META_SQL = text(
    """
    INSERT INTO customer_documents (
        tenant_id, user_id, prospect_id, document_type, original_filename,
        storage_key, mime_type, size_bytes, content_sha256, verification_status
    ) VALUES (
        :tenant_id, :user_id, :prospect_id, :document_type, :original_filename,
        :storage_key, :mime_type, :size_bytes, :content_sha256, 'pending_review'
    )
    """
)


def _utc_aware(dt: datetime | None) -> datetime:
    if dt is None:
        return datetime.now(timezone.utc)
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


class MySQLCustomerPortalRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get_profile(self, *, tenant_id: int, user_id: int) -> CustomerProfileView | None:
        r = self._session.execute(
            GET_CUSTOMER_PROFILE_SQL, {"tenant_id": tenant_id, "user_id": user_id}
        ).mappings().first()
        if not r:
            return None
        return CustomerProfileView(
            user_id=int(r["user_id"]),
            prospect_id=int(r["prospect_id"]),
            display_name=str(r["display_name"]),
            email=str(r["email"]),
            city=str(r["city"]),
            preferred_contact_channel=str(r["preferred_contact_channel"]),
            contact_permission=str(r["contact_permission"]),
        )

    def update_preferences(
        self, *, tenant_id: int, prospect_id: int, updates: CustomerPreferencesUpdate
    ) -> CustomerProfileView:
        sets: list[str] = []
        params: dict[str, Any] = {"tenant_id": tenant_id, "prospect_id": prospect_id}
        if updates.preferred_contact_channel is not None:
            sets.append("preferred_contact_channel = :channel")
            params["channel"] = updates.preferred_contact_channel
        if updates.contact_permission is not None:
            sets.append("contact_permission = :perm")
            params["perm"] = updates.contact_permission
        if sets:
            self._session.execute(
                text(
                    f"UPDATE prospects SET {', '.join(sets)} "
                    "WHERE tenant_id = :tenant_id AND prospect_id = :prospect_id"
                ),
                params,
            )
        row = self._session.execute(
            text(
                """
                SELECT u.user_id, u.email, u.display_name,
                       p.prospect_id, p.city, p.preferred_contact_channel, p.contact_permission
                FROM prospects p
                JOIN user_accounts u ON u.linked_prospect_id = p.prospect_id AND u.tenant_id = p.tenant_id
                WHERE p.tenant_id = :tenant_id AND p.prospect_id = :prospect_id
                LIMIT 1
                """
            ),
            {"tenant_id": tenant_id, "prospect_id": prospect_id},
        ).mappings().first()
        if not row:
            raise RuntimeError("Customer profile not found after preference update.")
        return CustomerProfileView(
            user_id=int(row["user_id"]),
            prospect_id=int(row["prospect_id"]),
            display_name=str(row["display_name"]),
            email=str(row["email"]),
            city=str(row["city"]),
            preferred_contact_channel=str(row["preferred_contact_channel"]),
            contact_permission=str(row["contact_permission"]),
        )

    def save_vehicle(self, *, tenant_id: int, user_id: int, listing_id: int) -> None:
        self._session.execute(
            SAVE_VEHICLE_SQL,
            {"tenant_id": tenant_id, "user_id": user_id, "listing_id": listing_id},
        )

    def remove_saved_vehicle(self, *, tenant_id: int, user_id: int, listing_id: int) -> None:
        self._session.execute(
            REMOVE_SAVED_VEHICLE_SQL,
            {"tenant_id": tenant_id, "user_id": user_id, "listing_id": listing_id},
        )

    def list_saved_vehicle_ids(self, *, tenant_id: int, user_id: int) -> list[int]:
        rows = self._session.execute(
            text(
                "SELECT listing_id FROM customer_saved_vehicles "
                "WHERE tenant_id = :tenant_id AND user_id = :user_id ORDER BY saved_at DESC"
            ),
            {"tenant_id": tenant_id, "user_id": user_id},
        ).scalars().all()
        return [int(x) for x in rows]

    def list_customer_enquiries(self, *, tenant_id: int, prospect_id: int) -> list[dict]:
        rows = self._session.execute(
            LIST_CUSTOMER_ENQUIRIES_SQL,
            {"tenant_id": tenant_id, "prospect_id": prospect_id},
        ).mappings().all()
        return [dict(r) for r in rows]

    def store_document_metadata(
        self,
        *,
        tenant_id: int,
        user_id: int,
        prospect_id: int,
        document_type: str,
        original_filename: str,
        storage_key: str,
        mime_type: str,
        size_bytes: int,
        content_sha256: str,
    ) -> CustomerDocumentView:
        res = self._session.execute(
            INSERT_DOC_META_SQL,
            {
                "tenant_id": tenant_id,
                "user_id": user_id,
                "prospect_id": prospect_id,
                "document_type": document_type,
                "original_filename": original_filename,
                "storage_key": storage_key,
                "mime_type": mime_type,
                "size_bytes": size_bytes,
                "content_sha256": content_sha256,
            },
        )
        return CustomerDocumentView(
            document_id=int(res.lastrowid),
            user_id=user_id,
            prospect_id=prospect_id,
            document_type=document_type,
            original_filename=original_filename,
            storage_key=storage_key,
            mime_type=mime_type,
            size_bytes=size_bytes,
            content_sha256=content_sha256,
            verification_status=DocumentVerificationStatus.PENDING_REVIEW,
            created_at_utc=datetime.now(timezone.utc),
        )

    def list_documents(self, *, tenant_id: int, user_id: int) -> list[CustomerDocumentView]:
        rows = self._session.execute(
            text(
                "SELECT * FROM customer_documents "
                "WHERE tenant_id = :tenant_id AND user_id = :user_id ORDER BY created_at DESC"
            ),
            {"tenant_id": tenant_id, "user_id": user_id},
        ).mappings().all()
        return [
            CustomerDocumentView(
                document_id=int(r["document_id"]),
                user_id=int(r["user_id"]),
                prospect_id=int(r["prospect_id"]),
                document_type=str(r["document_type"]),
                original_filename=str(r["original_filename"]),
                storage_key=str(r["storage_key"]),
                mime_type=str(r["mime_type"]),
                size_bytes=int(r["size_bytes"]),
                content_sha256=str(r["content_sha256"]),
                verification_status=DocumentVerificationStatus(r["verification_status"]),
                rejection_reason=r.get("rejection_reason"),
                created_at_utc=_utc_aware(r.get("created_at")),
            )
            for r in rows
        ]

    def list_notifications(self, *, tenant_id: int, user_id: int) -> list[NotificationView]:
        rows = self._session.execute(
            text(
                "SELECT * FROM notifications "
                "WHERE tenant_id = :tenant_id AND user_id = :user_id "
                "ORDER BY created_at DESC LIMIT 100"
            ),
            {"tenant_id": tenant_id, "user_id": user_id},
        ).mappings().all()
        return [
            NotificationView(
                notification_id=int(r["notification_id"]),
                category=str(r["category"]),
                title=str(r["title"]),
                body=str(r["body"]),
                entity_type=r.get("entity_type"),
                entity_id=int(r["entity_id"]) if r.get("entity_id") is not None else None,
                is_read=bool(r["is_read"]),
                created_at_utc=_utc_aware(r.get("created_at")),
            )
            for r in rows
        ]

    def mark_notification_read(
        self, *, tenant_id: int, user_id: int, notification_id: int
    ) -> bool:
        res = self._session.execute(
            text(
                "UPDATE notifications SET is_read = TRUE, read_at = CURRENT_TIMESTAMP(3) "
                "WHERE tenant_id = :tenant_id AND user_id = :user_id AND notification_id = :nid"
            ),
            {"tenant_id": tenant_id, "user_id": user_id, "nid": notification_id},
        )
        return (res.rowcount or 0) > 0

    def create_support_conversation(
        self, *, tenant_id: int, customer_user_id: int, subject: str, body: str
    ) -> tuple[SupportConversationView, SupportMessageView]:
        res = self._session.execute(
            text(
                "INSERT INTO support_conversations (tenant_id, customer_user_id, subject, status) "
                "VALUES (:tenant_id, :uid, :subject, 'open')"
            ),
            {"tenant_id": tenant_id, "uid": customer_user_id, "subject": subject},
        )
        cid = int(res.lastrowid)
        msg = self.add_support_message(
            tenant_id=tenant_id,
            conversation_id=cid,
            sender_type="customer",
            sender_id=str(customer_user_id),
            body=body,
        )
        conv = SupportConversationView(
            conversation_id=cid,
            customer_user_id=customer_user_id,
            subject=subject,
            status="open",
            escalated_to_admin=False,
            created_at_utc=datetime.now(timezone.utc),
        )
        return conv, msg

    def get_support_conversation(
        self, *, tenant_id: int, conversation_id: int
    ) -> SupportConversationView | None:
        r = self._session.execute(
            text(
                "SELECT * FROM support_conversations "
                "WHERE tenant_id = :tenant_id AND conversation_id = :cid"
            ),
            {"tenant_id": tenant_id, "cid": conversation_id},
        ).mappings().first()
        if not r:
            return None
        return SupportConversationView(
            conversation_id=int(r["conversation_id"]),
            customer_user_id=int(r["customer_user_id"]),
            subject=str(r["subject"]),
            status=str(r["status"]),
            escalated_to_admin=bool(r["escalated_to_admin"]),
            created_at_utc=_utc_aware(r.get("created_at")),
        )

    def add_support_message(
        self, *, tenant_id: int, conversation_id: int, sender_type: str, sender_id: str, body: str
    ) -> SupportMessageView:
        res = self._session.execute(
            text(
                "INSERT INTO support_messages (tenant_id, conversation_id, sender_type, sender_id, body_text) "
                "VALUES (:tenant_id, :cid, :sender_type, :sender_id, :body)"
            ),
            {
                "tenant_id": tenant_id,
                "cid": conversation_id,
                "sender_type": sender_type,
                "sender_id": sender_id,
                "body": body,
            },
        )
        return SupportMessageView(
            message_id=int(res.lastrowid),
            conversation_id=conversation_id,
            sender_type=sender_type,
            body_text=body,
            created_at_utc=datetime.now(timezone.utc),
        )

    def escalate_conversation(
        self, *, tenant_id: int, conversation_id: int
    ) -> SupportConversationView:
        self._session.execute(
            text(
                "UPDATE support_conversations SET status = 'escalated', escalated_to_admin = TRUE "
                "WHERE tenant_id = :tenant_id AND conversation_id = :cid"
            ),
            {"tenant_id": tenant_id, "cid": conversation_id},
        )
        conv = self.get_support_conversation(tenant_id=tenant_id, conversation_id=conversation_id)
        if conv is None:
            raise RuntimeError("Escalated conversation could not be reloaded.")
        return conv
