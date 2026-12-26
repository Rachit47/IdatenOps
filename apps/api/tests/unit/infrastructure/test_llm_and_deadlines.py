from unittest.mock import Mock
import httpx
import pytest
from idatenops.infrastructure.llm_provider import (
    LLMProviderError,
    OllamaProvider,
)
from idatenops.infrastructure.llm_provider import (
    LLMProviderError,
    TransientLLMProviderError,
)
from idatenops.infrastructure.llm_retry import RetryingLLMProvider
from idatenops.infrastructure.workflow_deadline import (
    WorkflowDeadline,
    WorkflowDeadlineExceeded,
    current_workflow_deadline,
    use_workflow_deadline,
)

# --- From test_llm_provider.py ---

def test_ollama_provider_sends_structured_chat_request(monkeypatch):
    response = Mock()
    response.json.return_value = {
        "message": {"content": '{"signals": []}'}
    }
    response.raise_for_status.return_value = None
    post = Mock(return_value=response)
    monkeypatch.setattr(httpx, "post", post)

    provider = OllamaProvider(
        base_url="http://localhost:11434/",
        model="qwen3.5:4b",
        timeout_seconds=12,
    )
    result = provider.generate_structured(
        messages=[{"role": "user", "content": "test"}],
        response_schema={"type": "object"},
    )

    assert result == '{"signals": []}'
    args, kwargs = post.call_args
    assert args[0] == "http://localhost:11434/api/chat"
    assert kwargs["json"]["model"] == "qwen3.5:4b"
    assert kwargs["json"]["stream"] is False
    assert kwargs["json"]["think"] is False
    assert kwargs["json"]["options"]["temperature"] == 0
    assert kwargs["json"]["format"] == {"type": "object"}
    assert kwargs["timeout"] == 12


def test_ollama_provider_maps_connection_error_to_safe_error(monkeypatch):
    def raise_connection_error(*args, **kwargs):
        request = httpx.Request("POST", "http://localhost:11434/api/chat")
        raise httpx.ConnectError("private connection detail", request=request)

    monkeypatch.setattr(httpx, "post", raise_connection_error)
    provider = OllamaProvider()

    with pytest.raises(LLMProviderError) as error:
        provider.generate_structured(
            messages=[{"role": "user", "content": "Return JSON."}],
            response_schema={"type": "object"},
        )

    assert "private connection detail" not in str(error.value)


def test_ollama_provider_rejects_empty_content(monkeypatch):
    response = Mock()
    response.json.return_value = {"message": {"content": ""}}
    response.raise_for_status.return_value = None
    monkeypatch.setattr(httpx, "post", Mock(return_value=response))

    provider = OllamaProvider()

    with pytest.raises(LLMProviderError):
        provider.generate_structured(
            messages=[{"role": "user", "content": "Return JSON."}],
            response_schema={"type": "object"},
        )


def test_ollama_provider_maps_http_error_to_safe_error(monkeypatch):
    response = Mock()
    response.raise_for_status.side_effect = httpx.HTTPStatusError(
        "private response detail",
        request=httpx.Request("POST", "http://localhost:11434/api/chat"),
        response=httpx.Response(503),
    )
    monkeypatch.setattr(httpx, "post", Mock(return_value=response))

    provider = OllamaProvider()

    with pytest.raises(LLMProviderError) as error:
        provider.generate_structured(
            messages=[{"role": "user", "content": "Return JSON."}],
            response_schema={"type": "object"},
        )

    assert "private response detail" not in str(error.value)


def test_ollama_provider_maps_timeout_to_safe_error(monkeypatch):
    def raise_timeout(*args, **kwargs):
        request = httpx.Request("POST", "http://localhost:11434/api/chat")
        raise httpx.TimeoutException("private timeout detail", request=request)

    monkeypatch.setattr(httpx, "post", raise_timeout)
    provider = OllamaProvider()

    with pytest.raises(LLMProviderError) as error:
        provider.generate_structured(
            messages=[{"role": "user", "content": "Return JSON."}],
            response_schema={"type": "object"},
        )

    assert "private timeout detail" not in str(error.value)


def test_ollama_provider_rejects_unexpected_response_shape(monkeypatch):
    response = Mock()
    response.json.return_value = ["not", "an", "object"]
    response.raise_for_status.return_value = None
    monkeypatch.setattr(httpx, "post", Mock(return_value=response))

    provider = OllamaProvider()

    with pytest.raises(LLMProviderError):
        provider.generate_structured(
            messages=[{"role": "user", "content": "Return JSON."}],
            response_schema={"type": "object"},
        )


@pytest.mark.parametrize("base_url", [
    "file:///tmp/ollama",
    "ftp://localhost:11434",
    "http://user:secret@localhost:11434",
    "http://localhost:11434?token=secret",
])
def test_ollama_provider_rejects_unsafe_base_urls(base_url):
    with pytest.raises(ValueError):
        OllamaProvider(base_url=base_url)


def test_ollama_provider_rejects_non_finite_timeout():
    with pytest.raises(ValueError):
        OllamaProvider(timeout_seconds=float("nan"))


def test_ollama_provider_rejects_invalid_request_before_network_call(monkeypatch):
    post = Mock()
    monkeypatch.setattr(httpx, "post", post)
    provider = OllamaProvider()

    with pytest.raises(ValueError):
        provider.generate_structured(
            messages=[], response_schema={"type": "object"}
        )

    with pytest.raises(ValueError):
        provider.generate_structured(
            messages=[{"role": "user", "content": "Return JSON."}],
            response_schema={"type": "string"},
        )

    post.assert_not_called()


def test_ollama_provider_rejects_incomplete_response(monkeypatch):
    response = Mock()
    response.json.return_value = {
        "done": False,
        "message": {"role": "assistant", "content": '{"ok": true}'},
    }
    response.raise_for_status.return_value = None
    monkeypatch.setattr(httpx, "post", Mock(return_value=response))

    with pytest.raises(LLMProviderError, match="incomplete"):
        OllamaProvider().generate_structured(
            messages=[{"role": "user", "content": "Return JSON."}],
            response_schema={"type": "object"},
        )


def test_ollama_provider_rejects_wrong_message_role(monkeypatch):
    response = Mock()
    response.json.return_value = {
        "done": True,
        "message": {"role": "user", "content": '{"ok": true}'},
    }
    response.raise_for_status.return_value = None
    monkeypatch.setattr(httpx, "post", Mock(return_value=response))

    with pytest.raises(LLMProviderError, match="message role"):
        OllamaProvider().generate_structured(
            messages=[{"role": "user", "content": "Return JSON."}],
            response_schema={"type": "object"},
        )


def test_ollama_provider_rejects_oversized_content(monkeypatch):
    response = Mock()
    response.json.return_value = {
        "done": True,
        "message": {"role": "assistant", "content": "x" * 64_001},
    }
    response.raise_for_status.return_value = None
    monkeypatch.setattr(httpx, "post", Mock(return_value=response))

    with pytest.raises(LLMProviderError, match="size limit"):
        OllamaProvider().generate_structured(
            messages=[{"role": "user", "content": "Return JSON."}],
            response_schema={"type": "object"},
        )


# --- From test_llm_retry.py ---

class FakeProvider:
    provider_name = "fake"
    model = "fake-model"

    def __init__(self, errors_then_success=0):
        self.calls = 0
        self.errors_then_success = errors_then_success

    def generate_structured(self, *, messages, response_schema):
        self.calls += 1
        if self.calls <= self.errors_then_success:
            raise TransientLLMProviderError("temporary")
        return '{"ok": true}'


def test_retry_provider_retries_only_transient_errors():
    provider = FakeProvider(errors_then_success=2)
    waits = []
    retry = RetryingLLMProvider(
        provider, sleep=waits.append, random_value=lambda: 0.5
    )
    assert retry.generate_structured(messages=[], response_schema={}) == '{"ok": true}'
    assert provider.calls == 3
    assert waits == [0.5, 1.0]


def test_retry_provider_does_not_retry_permanent_errors():
    class BrokenProvider(FakeProvider):
        def generate_structured(self, *, messages, response_schema):
            self.calls += 1
            raise LLMProviderError("permanent")

    provider = BrokenProvider()
    retry = RetryingLLMProvider(provider, sleep=lambda _: pytest.fail("must not sleep"))
    with pytest.raises(LLMProviderError):
        retry.generate_structured(messages=[], response_schema={})
    assert provider.calls == 1


# --- From test_workflow_deadline.py ---

def test_deadline_has_remaining_time():
    deadline = WorkflowDeadline.after(5)
    assert 0 < deadline.remaining_seconds() <= 5


def test_deadline_expires():
    deadline = WorkflowDeadline(expires_at=0)
    with pytest.raises(WorkflowDeadlineExceeded):
        deadline.require_time_remaining()


def test_deadline_context_is_reset():
    deadline = WorkflowDeadline.after(5)
    assert current_workflow_deadline() is None
    with use_workflow_deadline(deadline):
        assert current_workflow_deadline() is deadline
    assert current_workflow_deadline() is None
