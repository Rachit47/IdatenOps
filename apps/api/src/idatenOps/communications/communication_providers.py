"""Provider-independent channel adapters (official platforms only).

Never uses unofficial WhatsApp automation and never returns fake success.
When credentials are not configured, providers fail closed with
``provider_not_configured``.
"""

from __future__ import annotations

import os
import re
import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Protocol

import httpx

from idatenops.communications.communication_models import CommChannel


_WA_API_VERSION_RE = re.compile(r"^v\d+\.\d+$")
_WA_PHONE_ID_RE = re.compile(r"^\d{5,32}$")
_SINGLE_EMAIL_RE = re.compile(r"^[^@\s,;<>\r\n]+@[^@\s,;<>\r\n]+\.[^@\s,;<>\r\n]+$")


def _strip_header_crlf(value: str) -> str:
    return value.replace("\r", " ").replace("\n", " ").strip()


@dataclass(frozen=True, slots=True)
class ProviderSendResult:
    success: bool
    provider_name: str
    provider_message_id: str | None = None
    transient_error: bool = False
    error_code: str | None = None


class CommunicationChannelProvider(Protocol):
    channel: CommChannel
    provider_name: str

    def send(
        self,
        *,
        recipient: str,
        subject: str | None,
        body: str,
        idempotency_key: str,
    ) -> ProviderSendResult: ...


class UnconfiguredOfficialProvider:
    """Honest fail-closed stub until official provider credentials are configured."""

    def __init__(self, *, channel: CommChannel, provider_name: str) -> None:
        self.channel = channel
        self.provider_name = provider_name

    def send(
        self,
        *,
        recipient: str,
        subject: str | None,
        body: str,
        idempotency_key: str,
    ) -> ProviderSendResult:
        del recipient, subject, body, idempotency_key
        return ProviderSendResult(
            success=False,
            provider_name=self.provider_name,
            transient_error=False,
            error_code="provider_not_configured",
        )


class WhatsAppBusinessCloudProvider:
    """Official Meta WhatsApp Business Cloud API adapter (HTTPS only, bounded timeout)."""

    channel = CommChannel.WHATSAPP_BUSINESS
    provider_name = "whatsapp_business_cloud_api"

    def __init__(
        self,
        *,
        access_token: str | None = None,
        phone_number_id: str | None = None,
        api_version: str = "v21.0",
        timeout_seconds: float = 10.0,
        http_post=None,
    ) -> None:
        self._access_token = (access_token if access_token is not None else os.getenv("WHATSAPP_CLOUD_ACCESS_TOKEN", "")).strip()
        self._phone_number_id = (phone_number_id if phone_number_id is not None else os.getenv("WHATSAPP_CLOUD_PHONE_NUMBER_ID", "")).strip()
        self._api_version = api_version.strip()
        self._timeout = max(1.0, min(timeout_seconds, 30.0))
        self._http_post = http_post or httpx.post

    def send(
        self,
        *,
        recipient: str,
        subject: str | None,
        body: str,
        idempotency_key: str,
    ) -> ProviderSendResult:
        del subject
        if not self._access_token or not self._phone_number_id:
            return ProviderSendResult(
                success=False,
                provider_name=self.provider_name,
                transient_error=False,
                error_code="provider_not_configured",
            )
        if (
            not _WA_API_VERSION_RE.fullmatch(self._api_version)
            or not _WA_PHONE_ID_RE.fullmatch(self._phone_number_id)
        ):
            return ProviderSendResult(
                success=False,
                provider_name=self.provider_name,
                transient_error=False,
                error_code="whatsapp_invalid_config",
            )
        url = f"https://graph.facebook.com/{self._api_version}/{self._phone_number_id}/messages"
        payload = {
            "messaging_product": "whatsapp",
            "to": recipient.strip(),
            "type": "text",
            "text": {"body": body[:4096]},
        }
        headers = {
            "Authorization": f"Bearer {self._access_token}",
            "Content-Type": "application/json",
            "X-Idempotency-Key": idempotency_key[:128],
        }
        try:
            resp = self._http_post(url, json=payload, headers=headers, timeout=self._timeout)
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadTimeout):
            return ProviderSendResult(
                success=False,
                provider_name=self.provider_name,
                transient_error=True,
                error_code="whatsapp_network_timeout",
            )
        except httpx.HTTPError:
            return ProviderSendResult(
                success=False,
                provider_name=self.provider_name,
                transient_error=False,
                error_code="whatsapp_http_error",
            )

        if 200 <= resp.status_code < 300:
            try:
                data = resp.json() if resp.content else {}
            except ValueError:
                return ProviderSendResult(
                    success=False,
                    provider_name=self.provider_name,
                    transient_error=False,
                    error_code="whatsapp_invalid_response",
                )
            msgs = data.get("messages") if isinstance(data, dict) else None
            msg_id = str(msgs[0].get("id")) if isinstance(msgs, list) and msgs and isinstance(msgs[0], dict) and msgs[0].get("id") else None
            return ProviderSendResult(
                success=True,
                provider_name=self.provider_name,
                provider_message_id=msg_id,
            )
        is_transient = resp.status_code in {408, 429, 500, 502, 503, 504}
        return ProviderSendResult(
            success=False,
            provider_name=self.provider_name,
            transient_error=is_transient,
            error_code=f"whatsapp_http_{resp.status_code}",
        )


class SmtpEmailProvider:
    """Standard SMTP email provider enforcing TLS when credentials are configured."""

    channel = CommChannel.EMAIL
    provider_name = "smtp_email"

    def __init__(
        self,
        *,
        host: str | None = None,
        port: int | None = None,
        username: str | None = None,
        password: str | None = None,
        sender: str | None = None,
        timeout_seconds: float = 10.0,
        smtp_factory=None,
    ) -> None:
        self._host = (host if host is not None else os.getenv("SMTP_HOST", "")).strip()
        self._port = port if port is not None else int(os.getenv("SMTP_PORT", "587"))
        self._username = (username if username is not None else os.getenv("SMTP_USER", "")).strip()
        self._password = password if password is not None else os.getenv("SMTP_PASSWORD", "")
        self._sender = (sender if sender is not None else os.getenv("SMTP_FROM_ADDRESS", "")).strip()
        self._timeout = max(1.0, min(timeout_seconds, 30.0))
        self._smtp_factory = smtp_factory or smtplib.SMTP

    def send(
        self,
        *,
        recipient: str,
        subject: str | None,
        body: str,
        idempotency_key: str,
    ) -> ProviderSendResult:
        if not self._host or not self._sender:
            return ProviderSendResult(
                success=False,
                provider_name=self.provider_name,
                transient_error=False,
                error_code="provider_not_configured",
            )
        clean_recipient = recipient.strip()
        if not _SINGLE_EMAIL_RE.fullmatch(clean_recipient) or not _SINGLE_EMAIL_RE.fullmatch(self._sender):
            return ProviderSendResult(
                success=False,
                provider_name=self.provider_name,
                transient_error=False,
                error_code="smtp_invalid_address",
            )
        msg = EmailMessage()
        msg["From"] = self._sender
        msg["To"] = clean_recipient
        msg["Subject"] = _strip_header_crlf(subject or "IdatenOps Notification")[:200]
        msg["X-Idempotency-Key"] = _strip_header_crlf(idempotency_key)[:128]
        msg.set_content(body)
        try:
            tls_context = ssl.create_default_context()
            with self._smtp_factory(self._host, self._port, timeout=self._timeout) as smtp:
                smtp.starttls(context=tls_context)
                if self._username and self._password:
                    smtp.login(self._username, self._password)
                smtp.send_message(msg)
            return ProviderSendResult(
                success=True,
                provider_name=self.provider_name,
                provider_message_id=idempotency_key[:64],
            )
        except ssl.SSLError:
            return ProviderSendResult(
                success=False,
                provider_name=self.provider_name,
                transient_error=False,
                error_code="smtp_tls_error",
            )
        except (TimeoutError, smtplib.SMTPConnectError, smtplib.SMTPServerDisconnected):
            return ProviderSendResult(
                success=False,
                provider_name=self.provider_name,
                transient_error=True,
                error_code="smtp_transient_error",
            )
        except (smtplib.SMTPException, ValueError, OSError):
            return ProviderSendResult(
                success=False,
                provider_name=self.provider_name,
                transient_error=False,
                error_code="smtp_delivery_failed",
            )


def build_default_channel_providers() -> dict[CommChannel, CommunicationChannelProvider]:
    """Return official, replaceable channel providers (fail closed when unconfigured)."""
    return {
        CommChannel.WHATSAPP_BUSINESS: WhatsAppBusinessCloudProvider(),
        CommChannel.EMAIL: SmtpEmailProvider(),
        CommChannel.SMS: UnconfiguredOfficialProvider(
            channel=CommChannel.SMS,
            provider_name="sms_gateway",
        ),
        CommChannel.IN_APP: UnconfiguredOfficialProvider(
            channel=CommChannel.IN_APP,
            provider_name="idatenops_in_app",
        ),
    }
