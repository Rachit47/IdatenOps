"""Provider-independent structured LLM interface and Ollama adapter."""

from __future__ import annotations

import math
import os
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Protocol
from urllib.parse import urlsplit

import httpx


MAX_MODEL_RESPONSE_CHARS = 64_000
_ALLOWED_MESSAGE_ROLES = {"system", "user", "assistant", "tool"}


class LLMProviderError(RuntimeError):
    """Safe error raised when the configured LLM provider fails."""


class TransientLLMProviderError(LLMProviderError):
    """A provider failure that is safe to retry within a bounded policy."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        retry_after_seconds: float | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.retry_after_seconds = retry_after_seconds


class LLMProvider(Protocol):
    """Small interface used by Agent Savitar's workflow."""

    provider_name: str
    model: str

    def generate_structured(
        self,
        *,
        messages: list[dict[str, str]],
        response_schema: dict[str, object],
    ) -> str:
        """Return the model's structured response as JSON text."""
        ...


def _validate_request(
    *,
    messages: list[dict[str, str]],
    response_schema: dict[str, object],
) -> None:
    """Reject malformed calls before sending data to the model provider."""

    if not isinstance(messages, list) or not messages:
        raise ValueError("At least one LLM message is required.")
    for message in messages:
        if not isinstance(message, dict):
            raise ValueError("Each LLM message must be an object.")
        if message.get("role") not in _ALLOWED_MESSAGE_ROLES:
            raise ValueError("An LLM message has an unsupported role.")
        if not isinstance(message.get("content"), str):
            raise ValueError("LLM message content must be text.")
    if not isinstance(response_schema, dict) or response_schema.get("type") != "object":
        raise ValueError("The LLM response schema must describe a JSON object.")


class OllamaProvider:
    """Synchronous Ollama chat adapter with strict response checks."""

    provider_name = "ollama"

    def __init__(
        self,
        *,
        base_url: str | None = None,
        model: str | None = None,
        timeout_seconds: float | None = None,
    ) -> None:
        configured_url = (
            base_url or os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
        ).strip().rstrip("/")
        parsed_url = urlsplit(configured_url)
        if (
            parsed_url.scheme not in {"http", "https"}
            or not parsed_url.netloc
            or parsed_url.username is not None
            or parsed_url.password is not None
            or parsed_url.query
            or parsed_url.fragment
        ):
            raise ValueError("OLLAMA_BASE_URL must be a valid HTTP(S) base URL.")
        self.base_url = configured_url
        self.model = (model or os.getenv("OLLAMA_MODEL", "qwen3.5:4b")).strip()

        raw_timeout = (
            timeout_seconds
            if timeout_seconds is not None
            else float(os.getenv("OLLAMA_TIMEOUT_SECONDS", "90"))
        )
        if not math.isfinite(raw_timeout) or raw_timeout <= 0:
            raise ValueError("OLLAMA_TIMEOUT_SECONDS must be a positive finite number.")
        self.timeout_seconds = raw_timeout

        if not self.model:
            raise ValueError("OLLAMA_MODEL must not be empty")

    def generate_structured(
        self,
        *,
        messages: list[dict[str, str]],
        response_schema: dict[str, object],
    ) -> str:
        """Call Ollama's chat API with JSON-schema constrained output.

        Ollama constrains the response format. The caller must still validate
        the returned JSON with its Pydantic model and deterministic business gate.
        """

        _validate_request(messages=messages, response_schema=response_schema)
        payload = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "think": False,
            "format": response_schema,
            "options": {"temperature": 0},
        }

        try:
            response = httpx.post(
                f"{self.base_url}/api/chat",
                json=payload,
                timeout=self.timeout_seconds,
            )
            response.raise_for_status()
            body = response.json()
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            raise TransientLLMProviderError(
                "The LLM provider could not be reached."
            ) from exc
        except (httpx.ReadTimeout, httpx.WriteTimeout, httpx.PoolTimeout) as exc:
            # A read timeout may occur after the model has already generated output.
            # Do not repeat generation when its outcome is unknown.
            raise LLMProviderError("The LLM request timed out.") from exc
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            if status in {408, 429, 502, 503, 504}:
                retry_after = exc.response.headers.get("Retry-After")
                retry_seconds = None
                if retry_after:
                    try:
                        retry_seconds = max(0.0, float(retry_after))
                    except ValueError:
                        try:
                            retry_at = parsedate_to_datetime(retry_after)
                            if retry_at.tzinfo is None:
                                retry_at = retry_at.replace(tzinfo=timezone.utc)
                            retry_seconds = max(
                                0.0,
                                (retry_at - datetime.now(timezone.utc)).total_seconds(),
                            )
                        except (TypeError, ValueError, OverflowError):
                            retry_seconds = None
                raise TransientLLMProviderError(
                    "The LLM provider returned a temporary HTTP error.",
                    status_code=status,
                    retry_after_seconds=retry_seconds,
                ) from exc
            raise LLMProviderError(
                "The LLM provider returned an HTTP error."
            ) from exc
        except httpx.RequestError as exc:
            raise LLMProviderError(
                "The LLM provider could not be reached."
            ) from exc
        except ValueError as exc:
            raise LLMProviderError(
                "The LLM provider returned invalid JSON."
            ) from exc

        if not isinstance(body, dict):
            raise LLMProviderError(
                "The LLM provider returned an unexpected response shape."
            )
        if body.get("done") is False or body.get("done_reason") == "length":
            raise LLMProviderError("The LLM response was incomplete.")

        message = body.get("message")
        if not isinstance(message, dict):
            raise LLMProviderError(
                "The LLM provider returned an unexpected message shape."
            )
        if message.get("role", "assistant") != "assistant":
            raise LLMProviderError("The LLM provider returned an invalid message role.")

        content = message.get("content")
        if not isinstance(content, str) or not content.strip():
            raise LLMProviderError(
                "The LLM provider response did not contain message content."
            )
        if len(content) > MAX_MODEL_RESPONSE_CHARS:
            raise LLMProviderError("The LLM provider response exceeded the size limit.")

        return content

    def health_check(self) -> dict[str, str]:
        """Probe Ollama reachability without leaking URLs or internal state."""
        try:
            response = httpx.get(
                f"{self.base_url}/api/tags",
                timeout=min(self.timeout_seconds, 5.0),
            )
            response.raise_for_status()
            return {"status": "ok", "provider": self.provider_name, "model": self.model}
        except Exception as exc:
            return {
                "status": "unavailable",
                "provider": self.provider_name,
                "reason": type(exc).__name__,
            }


class ModelRouter:
    """Task-based, provider-independent LLM selector with safe fallback.

    Selects smaller/faster models for classification/extraction and stronger
    models for complex reasoning. Only falls back to explicitly configured,
    tested providers — never invents outputs.
    """

    def __init__(
        self,
        *,
        default_provider: LLMProvider,
        task_providers: dict[str, LLMProvider] | None = None,
        fallback_provider: LLMProvider | None = None,
    ) -> None:
        self._default = default_provider
        self._by_task = dict(task_providers or {})
        self._fallback = fallback_provider

    def provider_for(self, task: str) -> LLMProvider:
        return self._by_task.get(task, self._default)

    def generate_structured(
        self,
        *,
        task: str,
        messages: list[dict[str, str]],
        response_schema: dict[str, object],
    ) -> tuple[str, str, str]:
        """Execute structured generation and return (content, provider_name, model)."""
        primary = self.provider_for(task)
        try:
            content = primary.generate_structured(
                messages=messages,
                response_schema=response_schema,
            )
            return content, primary.provider_name, primary.model
        except LLMProviderError:
            if self._fallback is None or self._fallback is primary:
                raise
            content = self._fallback.generate_structured(
                messages=messages,
                response_schema=response_schema,
            )
            return content, self._fallback.provider_name, self._fallback.model

    def health_summary(self) -> dict[str, dict[str, str]]:
        seen: dict[str, dict[str, str]] = {}
        for label, provider in [("default", self._default), *self._by_task.items()]:
            checker = getattr(provider, "health_check", None)
            if callable(checker):
                seen[label] = checker()
            else:
                seen[label] = {
                    "status": "configured",
                    "provider": provider.provider_name,
                    "model": provider.model,
                }
        return seen
