"""Unit and security tests for controlled customer communication engine."""

from __future__ import annotations

import pytest

from idatenops.audit.audit_service import AuditService
from idatenops.auth.auth_models import AuthenticatedActor, IdentityType
from idatenops.communications.communication_models import (
    CommChannel,
    CommunicationTemplate,
    DeliveryRecord,
    DeliveryStatus,
    DispatchMessageRequest,
)
from idatenops.communications.communication_providers import ProviderSendResult, build_default_channel_providers
from idatenops.communications.communication_service import CommunicationService, render_template_safely
from idatenops.infrastructure.errors import ValidationAppError
from idatenops.tenancy.tenant_context import TenantContext


def _ctx(tenant_id: int = 10) -> TenantContext:
    return TenantContext(
        tenant_id=tenant_id,
        actor=AuthenticatedActor(
            user_id=1,
            tenant_id=tenant_id,
            identity_type=IdentityType.AI_AGENT,
            email="savitar@agents.idatenops.local",
            display_name="Savitar",
            acting_agent_code="savitar_ops",
        ),
    )


class FakeCommRepo:
    def __init__(self, *, permission: str = "permitted", enabled: bool = True, opted_out: bool = False):
        self.permission = permission
        self.enabled = enabled
        self.opted_out = opted_out
        self.saved: list[DeliveryRecord] = []
        self.by_key: dict[str, DeliveryRecord] = {}

    def get_template(self, *, tenant_id, template_code, channel):
        if template_code != "slot_reminder":
            return None
        return CommunicationTemplate(
            template_code="slot_reminder",
            channel=channel,
            subject_template="Reminder for {name}",
            body_template="Hi {name}, your test drive for {car} is confirmed.",
            required_variables=frozenset({"name", "car"}),
        )

    def get_by_idempotency_key(self, *, tenant_id, idempotency_key):
        return self.by_key.get(idempotency_key)

    def is_opted_out(self, *, tenant_id, prospect_id, channel):
        return self.opted_out

    def record_opt_out(self, *, tenant_id, prospect_id, channel, reason):
        self.opted_out = True

    def get_contact_permission(self, *, tenant_id, prospect_id):
        return self.permission

    def is_channel_enabled(self, *, tenant_id, channel):
        return self.enabled

    def save_delivery(self, record: DeliveryRecord) -> DeliveryRecord:
        saved = record.model_copy(update={"comm_message_id": len(self.saved) + 1})
        self.saved.append(saved)
        self.by_key[saved.idempotency_key] = saved
        return saved

    def list_history(self, *, tenant_id, prospect_id, limit=50):
        return [r for r in self.saved if r.tenant_id == tenant_id and r.prospect_id == prospect_id]


class FakeProvider:
    def __init__(self, results: list[ProviderSendResult], channel: CommChannel = CommChannel.WHATSAPP_BUSINESS):
        self.channel = channel
        self.provider_name = "official_test_provider"
        self.results = results
        self.calls = 0
        self.last_body = ""

    def send(self, *, recipient, subject, body, idempotency_key):
        self.last_body = body
        res = self.results[min(self.calls, len(self.results) - 1)]
        self.calls += 1
        return res


def _req(key: str = "msg-001", channel: CommChannel = CommChannel.WHATSAPP_BUSINESS) -> DispatchMessageRequest:
    return DispatchMessageRequest(
        prospect_id=50,
        lead_id=10,
        channel=channel,
        template_code="slot_reminder",
        variables={"name": "<b>Aarav</b>", "car": "Creta"},
        idempotency_key=key,
        recipient_handle="+919999999999",
    )


def test_template_escapes_html_and_rejects_missing_variables():
    tpl = CommunicationTemplate(
        template_code="t1",
        channel=CommChannel.EMAIL,
        body_template="Hello {name}",
        required_variables=frozenset({"name"}),
    )
    _, body = render_template_safely(tpl, {"name": "<script>alert(1)</script>"})
    assert "<script>" not in body
    assert "&lt;script&gt;" in body
    with pytest.raises(ValidationAppError, match="Missing template variables"):
        render_template_safely(tpl, {})


def test_default_official_providers_fail_closed_never_fake_success():
    providers = build_default_channel_providers()
    assert set(providers.keys()) == {
        CommChannel.WHATSAPP_BUSINESS,
        CommChannel.EMAIL,
        CommChannel.SMS,
        CommChannel.IN_APP,
    }
    res = providers[CommChannel.WHATSAPP_BUSINESS].send(
        recipient="+919999999999", subject=None, body="hi", idempotency_key="k1"
    )
    assert res.success is False
    assert res.error_code == "provider_not_configured"


def test_consent_opt_out_and_dedup_gates():
    provider = FakeProvider([ProviderSendResult(True, "official_test_provider", "wamid-1")])
    no_consent_svc = CommunicationService(FakeCommRepo(permission="unknown"), {CommChannel.WHATSAPP_BUSINESS: provider})
    blocked = no_consent_svc.dispatch(_ctx(), _req("k-no-consent"))
    assert blocked.delivery_status is DeliveryStatus.BLOCKED_CONSENT
    assert provider.calls == 0

    optout_svc = CommunicationService(FakeCommRepo(opted_out=True), {CommChannel.WHATSAPP_BUSINESS: provider})
    blocked2 = optout_svc.dispatch(_ctx(), _req("k-optout"))
    assert blocked2.delivery_status is DeliveryStatus.BLOCKED_OPT_OUT
    assert provider.calls == 0

    ok_svc = CommunicationService(FakeCommRepo(), {CommChannel.WHATSAPP_BUSINESS: provider})
    first = ok_svc.dispatch(_ctx(), _req("k-ok"))
    second = ok_svc.dispatch(_ctx(), _req("k-ok"))
    assert first.delivery_status is DeliveryStatus.SENT
    assert second.replayed is True
    assert provider.calls == 1
    assert "&lt;b&gt;Aarav&lt;/b&gt;" in provider.last_body


def test_transient_retry_then_escalation_on_persistent_failure():
    flaky = FakeProvider([
        ProviderSendResult(False, "official", transient_error=True, error_code="rate_limited"),
        ProviderSendResult(True, "official", provider_message_id="ok-2"),
    ])
    svc = CommunicationService(FakeCommRepo(), {CommChannel.WHATSAPP_BUSINESS: flaky}, max_retries=2)
    sent = svc.dispatch(_ctx(), _req("k-retry"))
    assert sent.delivery_status is DeliveryStatus.SENT
    assert sent.retry_count == 1

    down = FakeProvider([ProviderSendResult(False, "official", transient_error=True, error_code="timeout")])
    svc_down = CommunicationService(FakeCommRepo(), {CommChannel.WHATSAPP_BUSINESS: down}, max_retries=1)
    esc = svc_down.dispatch(_ctx(), _req("k-fail"))
    assert esc.delivery_status is DeliveryStatus.ESCALATED
    assert esc.escalated is True
    assert esc.retry_count == 1
