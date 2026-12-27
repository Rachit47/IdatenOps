"""Unit tests for official WhatsApp Business Cloud API and SMTP TLS email adapters."""

from __future__ import annotations

from types import SimpleNamespace

import httpx

from idatenops.communications.communication_providers import (
    SmtpEmailProvider,
    WhatsAppBusinessCloudProvider,
)


def test_whatsapp_cloud_provider_fails_closed_and_handles_success_and_429():
    # Unconfigured fails closed without HTTP call
    unconf = WhatsAppBusinessCloudProvider(access_token="", phone_number_id="")
    r0 = unconf.send(recipient="+919999999999", subject=None, body="Hi", idempotency_key="k0")
    assert r0.success is False and r0.error_code == "provider_not_configured"

    # Success
    def fake_ok(url, *, json, headers, timeout):
        assert url.startswith("https://graph.facebook.com/")
        assert headers["Authorization"] == "Bearer tok-123"
        assert json["messaging_product"] == "whatsapp"
        return SimpleNamespace(status_code=200, content=b'{"messages":[{"id":"wamid.1"}]}', json=lambda: {"messages": [{"id": "wamid.1"}]})

    ok_provider = WhatsAppBusinessCloudProvider(
        access_token="tok-123", phone_number_id="12345", http_post=fake_ok
    )
    r1 = ok_provider.send(recipient="+919999999999", subject=None, body="Hi", idempotency_key="k1")
    assert r1.success is True and r1.provider_message_id == "wamid.1"

    # 429 rate-limit marked transient
    def fake_429(*_a, **_kw):
        return SimpleNamespace(status_code=429, content=b"{}", json=lambda: {})

    rl_provider = WhatsAppBusinessCloudProvider(
        access_token="tok-123", phone_number_id="12345", http_post=fake_429
    )
    r2 = rl_provider.send(recipient="+919999999999", subject=None, body="Hi", idempotency_key="k2")
    assert r2.success is False and r2.transient_error is True and r2.error_code == "whatsapp_http_429"

    # Timeout marked transient
    def fake_timeout(*_a, **_kw):
        raise httpx.ReadTimeout("timeout")

    to_provider = WhatsAppBusinessCloudProvider(
        access_token="tok-123", phone_number_id="12345", http_post=fake_timeout
    )
    r3 = to_provider.send(recipient="+919999999999", subject=None, body="Hi", idempotency_key="k3")
    assert r3.success is False and r3.transient_error is True


def test_smtp_email_provider_fails_closed_and_enforces_starttls():
    unconf = SmtpEmailProvider(host="", sender="")
    r0 = unconf.send(recipient="a@b.test", subject="S", body="B", idempotency_key="k0")
    assert r0.success is False and r0.error_code == "provider_not_configured"

    events = []

    class FakeSMTP:
        def __init__(self, host, port, timeout):
            events.append(("connect", host, port))
        def __enter__(self): return self
        def __exit__(self, *_a): return False
        def starttls(self, *, context=None):
            assert context is not None
            assert context.check_hostname is True
            events.append(("starttls", "verified"))
        def login(self, user, _pw): events.append(("login", user))
        def send_message(self, msg): events.append(("send", msg["To"], msg["Subject"]))

    provider = SmtpEmailProvider(
        host="smtp.example.com", port=587, username="u", password="p",
        sender="noreply@dealer.test", smtp_factory=FakeSMTP,
    )
    r1 = provider.send(recipient="buyer@example.com", subject="Slot Reminder", body="See you", idempotency_key="k1")
    assert r1.success is True
    assert ("starttls", "verified") in events
    assert ("login", "u") in events
    assert ("send", "buyer@example.com", "Slot Reminder") in events
