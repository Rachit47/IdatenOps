"""Parameterized MySQL 8 repository for controlled customer communications."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from idatenops.communications.communication_models import (
    CommChannel,
    CommunicationTemplate,
    DeliveryRecord,
    DeliveryStatus,
)

GET_TEMPLATE_SQL = text(
    """
    SELECT * FROM communication_templates
    WHERE tenant_id = :tenant_id AND template_code = :template_code AND channel = :channel
    """
)

GET_BY_IDEMPOTENCY_SQL = text(
    """
    SELECT * FROM communication_messages
    WHERE tenant_id = :tenant_id AND idempotency_key = :idempotency_key
    """
)

IS_OPTED_OUT_SQL = text(
    """
    SELECT opt_out_id FROM communication_opt_outs
    WHERE tenant_id = :tenant_id AND prospect_id = :prospect_id
      AND channel IN (:channel, 'all')
    LIMIT 1
    """
)

INSERT_OPT_OUT_SQL = text(
    """
    INSERT INTO communication_opt_outs (tenant_id, prospect_id, channel, reason)
    VALUES (:tenant_id, :prospect_id, :channel, :reason)
    ON DUPLICATE KEY UPDATE reason = VALUES(reason), opted_out_at = CURRENT_TIMESTAMP(3)
    """
)

GET_PERMISSION_SQL = text(
    """
    SELECT contact_permission FROM prospects
    WHERE tenant_id = :tenant_id AND prospect_id = :prospect_id
    """
)

GET_ENABLED_CHANNELS_SQL = text(
    "SELECT enabled_channels FROM tenant_settings WHERE tenant_id = :tenant_id"
)

INSERT_DELIVERY_SQL = text(
    """
    INSERT INTO communication_messages (
        tenant_id, prospect_id, lead_id, source_proposal_id, channel, recipient_handle,
        template_code, provider_name, provider_message_id, idempotency_key,
        delivery_status, retry_count, error_code, escalated,
        actor_type, actor_id, sent_at, delivered_at
    ) VALUES (
        :tenant_id, :prospect_id, :lead_id, :source_proposal_id, :channel, :recipient_handle,
        :template_code, :provider_name, :provider_message_id, :idempotency_key,
        :delivery_status, :retry_count, :error_code, :escalated,
        :actor_type, :actor_id, :sent_at, :delivered_at
    )
    """
)


def _utc_naive(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.astimezone(timezone.utc).replace(tzinfo=None) if dt.tzinfo else dt


def _utc_aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _row_to_delivery(r: Any) -> DeliveryRecord:
    return DeliveryRecord(
        comm_message_id=int(r["comm_message_id"]),
        tenant_id=int(r["tenant_id"]),
        prospect_id=int(r["prospect_id"]),
        lead_id=int(r["lead_id"]) if r.get("lead_id") is not None else None,
        source_proposal_id=int(r["source_proposal_id"]) if r.get("source_proposal_id") is not None else None,
        channel=CommChannel(r["channel"]),
        recipient_handle=r.get("recipient_handle"),
        template_code=str(r.get("template_code") or ""),
        provider_name=str(r["provider_name"]),
        provider_message_id=r.get("provider_message_id"),
        idempotency_key=str(r["idempotency_key"]),
        delivery_status=DeliveryStatus(r["delivery_status"]),
        retry_count=int(r["retry_count"]),
        error_code=r.get("error_code"),
        escalated=bool(r["escalated"]),
        actor_type=str(r["actor_type"]),
        actor_id=str(r["actor_id"]),
        sent_at_utc=_utc_aware(r.get("sent_at")),
        delivered_at_utc=_utc_aware(r.get("delivered_at")),
    )


class MySQLCommunicationRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get_template(
        self, *, tenant_id: int, template_code: str, channel: CommChannel
    ) -> CommunicationTemplate | None:
        row = self._session.execute(
            GET_TEMPLATE_SQL,
            {"tenant_id": tenant_id, "template_code": template_code, "channel": channel.value},
        ).mappings().first()
        if not row:
            return None
        raw_vars = row.get("required_variables")
        req_vars = (
            json.loads(raw_vars) if isinstance(raw_vars, str) else list(raw_vars or [])
        )
        return CommunicationTemplate(
            template_code=str(row["template_code"]),
            channel=CommChannel(row["channel"]),
            subject_template=row.get("subject_template"),
            body_template=str(row["body_template"]),
            required_variables=frozenset(str(v) for v in req_vars),
            is_active=bool(row["is_active"]),
        )

    def get_by_idempotency_key(
        self, *, tenant_id: int, idempotency_key: str
    ) -> DeliveryRecord | None:
        row = self._session.execute(
            GET_BY_IDEMPOTENCY_SQL,
            {"tenant_id": tenant_id, "idempotency_key": idempotency_key},
        ).mappings().first()
        return _row_to_delivery(row) if row else None

    def is_opted_out(
        self, *, tenant_id: int, prospect_id: int, channel: CommChannel
    ) -> bool:
        return (
            self._session.execute(
                IS_OPTED_OUT_SQL,
                {"tenant_id": tenant_id, "prospect_id": prospect_id, "channel": channel.value},
            ).first()
            is not None
        )

    def record_opt_out(
        self, *, tenant_id: int, prospect_id: int, channel: str, reason: str | None
    ) -> None:
        self._session.execute(
            INSERT_OPT_OUT_SQL,
            {"tenant_id": tenant_id, "prospect_id": prospect_id, "channel": channel, "reason": reason},
        )

    def get_contact_permission(self, *, tenant_id: int, prospect_id: int) -> str | None:
        row = self._session.execute(
            GET_PERMISSION_SQL, {"tenant_id": tenant_id, "prospect_id": prospect_id}
        ).first()
        return str(row[0]) if row else None

    def is_channel_enabled(self, *, tenant_id: int, channel: CommChannel) -> bool:
        if channel is CommChannel.IN_APP:
            return True
        row = self._session.execute(
            GET_ENABLED_CHANNELS_SQL, {"tenant_id": tenant_id}
        ).first()
        if not row or row[0] is None:
            return False
        channels = json.loads(row[0]) if isinstance(row[0], str) else list(row[0])
        return channel.value in set(channels)

    def save_delivery(self, record: DeliveryRecord) -> DeliveryRecord:
        res = self._session.execute(
            INSERT_DELIVERY_SQL,
            {
                "tenant_id": record.tenant_id,
                "prospect_id": record.prospect_id,
                "lead_id": record.lead_id,
                "source_proposal_id": record.source_proposal_id,
                "channel": record.channel.value,
                "recipient_handle": record.recipient_handle,
                "template_code": record.template_code,
                "provider_name": record.provider_name,
                "provider_message_id": record.provider_message_id,
                "idempotency_key": record.idempotency_key,
                "delivery_status": record.delivery_status.value,
                "retry_count": record.retry_count,
                "error_code": record.error_code,
                "escalated": record.escalated,
                "actor_type": record.actor_type,
                "actor_id": record.actor_id,
                "sent_at": _utc_naive(record.sent_at_utc),
                "delivered_at": _utc_naive(record.delivered_at_utc),
            },
        )
        return record.model_copy(update={"comm_message_id": int(res.lastrowid)})

    def list_history(
        self, *, tenant_id: int, prospect_id: int, limit: int = 50
    ) -> list[DeliveryRecord]:
        rows = self._session.execute(
            text(
                "SELECT * FROM communication_messages "
                "WHERE tenant_id = :tenant_id AND prospect_id = :prospect_id "
                "ORDER BY created_at DESC, comm_message_id DESC LIMIT :limit"
            ),
            {"tenant_id": tenant_id, "prospect_id": prospect_id, "limit": max(1, min(limit, 200))},
        ).mappings().all()
        return [_row_to_delivery(r) for r in rows]
