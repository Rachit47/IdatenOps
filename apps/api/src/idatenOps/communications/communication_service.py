"""Controlled communication dispatch service with consent, opt-out, dedup, retry, and escalation."""

from __future__ import annotations

import html
import re
from datetime import datetime, timezone
from typing import Protocol

from idatenops.audit.audit_service import AuditService
from idatenops.communications.communication_models import (
    CommChannel,
    CommunicationTemplate,
    DeliveryRecord,
    DeliveryStatus,
    DispatchMessageRequest,
)
from idatenops.communications.communication_providers import CommunicationChannelProvider
from idatenops.infrastructure.errors import ValidationAppError
from idatenops.tenancy.tenant_context import TenantContext

_VAR_TOKEN = re.compile(r"\{([a-z][a-z0-9_]*)\}")


class CommunicationRepository(Protocol):
    def get_template(
        self, *, tenant_id: int, template_code: str, channel: CommChannel
    ) -> CommunicationTemplate | None: ...
    def get_by_idempotency_key(
        self, *, tenant_id: int, idempotency_key: str
    ) -> DeliveryRecord | None: ...
    def is_opted_out(
        self, *, tenant_id: int, prospect_id: int, channel: CommChannel
    ) -> bool: ...
    def record_opt_out(
        self, *, tenant_id: int, prospect_id: int, channel: str, reason: str | None
    ) -> None: ...
    def get_contact_permission(self, *, tenant_id: int, prospect_id: int) -> str | None: ...
    def is_channel_enabled(self, *, tenant_id: int, channel: CommChannel) -> bool: ...
    def save_delivery(self, record: DeliveryRecord) -> DeliveryRecord: ...
    def list_history(
        self, *, tenant_id: int, prospect_id: int, limit: int = 50
    ) -> list[DeliveryRecord]: ...


def render_template_safely(
    template: CommunicationTemplate,
    variables: dict[str, str],
) -> tuple[str | None, str]:
    """Validate placeholders strictly and HTML-escape variable values."""
    expected = set(template.required_variables) | set(_VAR_TOKEN.findall(template.body_template))
    if template.subject_template:
        expected |= set(_VAR_TOKEN.findall(template.subject_template))

    missing = expected - set(variables.keys())
    if missing:
        raise ValidationAppError(f"Missing template variables: {sorted(missing)}")

    safe_vars = {k: html.escape(str(v), quote=True) for k, v in variables.items()}
    body = _VAR_TOKEN.sub(lambda m: safe_vars[m.group(1)], template.body_template)
    subject = (
        _VAR_TOKEN.sub(lambda m: safe_vars[m.group(1)], template.subject_template)
        if template.subject_template
        else None
    )
    return subject, body


class CommunicationService:
    """Enforces consent, opt-out, dedup, bounded retries, and escalation on every send."""

    def __init__(
        self,
        repo: CommunicationRepository,
        providers: dict[CommChannel, CommunicationChannelProvider],
        *,
        audit_service: AuditService | None = None,
        max_retries: int = 2,
    ) -> None:
        self._repo = repo
        self._providers = providers
        self._audit = audit_service
        self._max_retries = max(0, min(max_retries, 5))

    def dispatch(
        self,
        ctx: TenantContext,
        req: DispatchMessageRequest,
        *,
        now_utc: datetime | None = None,
    ) -> DeliveryRecord:
        now = now_utc or datetime.now(timezone.utc)

        # 1. Deduplication / idempotency check
        existing = self._repo.get_by_idempotency_key(
            tenant_id=ctx.tenant_id,
            idempotency_key=req.idempotency_key,
        )
        if existing is not None:
            return existing.model_copy(update={"replayed": True})

        # 2. Dealership workflow/channel enablement gate
        if not self._repo.is_channel_enabled(tenant_id=ctx.tenant_id, channel=req.channel):
            raise ValidationAppError(
                f"Channel '{req.channel.value}' is not enabled for this dealership.",
                error_code="channel_not_enabled",
            )

        # 3. Template validation
        template = self._repo.get_template(
            tenant_id=ctx.tenant_id,
            template_code=req.template_code,
            channel=req.channel,
        )
        if template is None or not template.is_active:
            raise ValidationAppError("Active message template not found.", error_code="template_not_found")
        subject, body = render_template_safely(template, req.variables)

        provider = self._providers.get(req.channel)
        provider_name = provider.provider_name if provider else "unconfigured"

        # 4. Consent gate (non-in-app channels require explicit 'permitted' consent)
        permission = self._repo.get_contact_permission(
            tenant_id=ctx.tenant_id, prospect_id=req.prospect_id
        )
        if req.channel is not CommChannel.IN_APP and permission != "permitted":
            record = self._repo.save_delivery(
                DeliveryRecord(
                    comm_message_id=0,
                    tenant_id=ctx.tenant_id,
                    prospect_id=req.prospect_id,
                    lead_id=req.lead_id,
                    channel=req.channel,
                    recipient_handle=req.recipient_handle,
                    template_code=req.template_code,
                    provider_name=provider_name,
                    idempotency_key=req.idempotency_key,
                    delivery_status=DeliveryStatus.BLOCKED_CONSENT,
                    error_code="contact_permission_required",
                    actor_type=ctx.actor.actor_type.value,
                    actor_id=str(ctx.actor.user_id),
                )
            )
            self._audit_send(ctx, record, outcome="blocked")
            return record

        # 5. Opt-out gate
        if self._repo.is_opted_out(
            tenant_id=ctx.tenant_id, prospect_id=req.prospect_id, channel=req.channel
        ):
            record = self._repo.save_delivery(
                DeliveryRecord(
                    comm_message_id=0,
                    tenant_id=ctx.tenant_id,
                    prospect_id=req.prospect_id,
                    lead_id=req.lead_id,
                    channel=req.channel,
                    recipient_handle=req.recipient_handle,
                    template_code=req.template_code,
                    provider_name=provider_name,
                    idempotency_key=req.idempotency_key,
                    delivery_status=DeliveryStatus.BLOCKED_OPT_OUT,
                    error_code="recipient_opted_out",
                    actor_type=ctx.actor.actor_type.value,
                    actor_id=str(ctx.actor.user_id),
                )
            )
            self._audit_send(ctx, record, outcome="blocked")
            return record

        # 6. Bounded retry loop on transient provider errors only
        if provider is None:
            record = self._repo.save_delivery(
                DeliveryRecord(
                    comm_message_id=0,
                    tenant_id=ctx.tenant_id,
                    prospect_id=req.prospect_id,
                    lead_id=req.lead_id,
                    channel=req.channel,
                    recipient_handle=req.recipient_handle,
                    template_code=req.template_code,
                    provider_name=provider_name,
                    idempotency_key=req.idempotency_key,
                    delivery_status=DeliveryStatus.ESCALATED,
                    error_code="provider_missing",
                    escalated=True,
                    actor_type=ctx.actor.actor_type.value,
                    actor_id=str(ctx.actor.user_id),
                )
            )
            self._audit_send(ctx, record, outcome="escalated")
            return record

        attempts = 0
        last_error: str | None = None
        while True:
            result = provider.send(
                recipient=req.recipient_handle,
                subject=subject,
                body=body,
                idempotency_key=req.idempotency_key,
            )
            if result.success:
                record = self._repo.save_delivery(
                    DeliveryRecord(
                        comm_message_id=0,
                        tenant_id=ctx.tenant_id,
                        prospect_id=req.prospect_id,
                        lead_id=req.lead_id,
                        channel=req.channel,
                    recipient_handle=req.recipient_handle,
                        template_code=req.template_code,
                        provider_name=result.provider_name,
                        provider_message_id=result.provider_message_id,
                        idempotency_key=req.idempotency_key,
                        delivery_status=DeliveryStatus.SENT,
                        retry_count=attempts,
                        actor_type=ctx.actor.actor_type.value,
                        actor_id=str(ctx.actor.user_id),
                        sent_at_utc=now,
                    )
                )
                self._audit_send(ctx, record, outcome="success")
                return record

            last_error = result.error_code or "provider_error"
            if not result.transient_error or attempts >= self._max_retries:
                break
            attempts += 1

        record = self._repo.save_delivery(
            DeliveryRecord(
                comm_message_id=0,
                tenant_id=ctx.tenant_id,
                prospect_id=req.prospect_id,
                lead_id=req.lead_id,
                channel=req.channel,
                    recipient_handle=req.recipient_handle,
                template_code=req.template_code,
                provider_name=provider.provider_name,
                idempotency_key=req.idempotency_key,
                delivery_status=DeliveryStatus.ESCALATED,
                retry_count=attempts,
                error_code=last_error,
                escalated=True,
                actor_type=ctx.actor.actor_type.value,
                actor_id=str(ctx.actor.user_id),
            )
        )
        self._audit_send(ctx, record, outcome="escalated")
        return record

    def opt_out(
        self,
        ctx: TenantContext,
        *,
        prospect_id: int,
        channel: str,
        reason: str | None = None,
    ) -> None:
        allowed = {"whatsapp_business", "email", "sms", "in_app", "all"}
        if channel not in allowed:
            raise ValidationAppError(f"Channel must be one of {sorted(allowed)}.")
        self._repo.record_opt_out(
            tenant_id=ctx.tenant_id, prospect_id=prospect_id, channel=channel, reason=reason
        )
        if self._audit:
            self._audit.record(
                ctx=ctx,
                action_name="communication_opt_out_recorded",
                target_type="prospect",
                target_id=prospect_id,
                after_state={"channel": channel},
            )

    def history(self, ctx: TenantContext, *, prospect_id: int, limit: int = 50) -> list[DeliveryRecord]:
        return self._repo.list_history(tenant_id=ctx.tenant_id, prospect_id=prospect_id, limit=limit)

    def _audit_send(self, ctx: TenantContext, record: DeliveryRecord, *, outcome: str) -> None:
        if not self._audit:
            return
        self._audit.record(
            ctx=ctx,
            action_name="customer_communication_dispatch",
            target_type="prospect",
            target_id=record.prospect_id,
            outcome=outcome,
            after_state={
                "channel": record.channel.value,
                "template_code": record.template_code,
                "delivery_status": record.delivery_status.value,
                "retry_count": record.retry_count,
                "escalated": record.escalated,
            },
        )
