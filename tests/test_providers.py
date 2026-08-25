from unittest.mock import patch

import httpx
import pytest

from app.agent.providers import (
    AnthropicProvider,
    GroqProvider,
    OllamaProvider,
    ProviderError,
    get_model_provider,
)
from app.config import Settings


def _settings(**overrides) -> Settings:
    # Explicit kwargs override whatever's actually in the environment/.env — each test controls
    # exactly the fields it cares about regardless of how this machine is currently configured.
    return Settings(**overrides)


def test_anthropic_missing_api_key_raises_structured_error():
    settings = _settings(model_provider="anthropic", anthropic_api_key=None)
    with pytest.raises(ProviderError) as exc_info:
        AnthropicProvider(settings)
    assert exc_info.value.code == "MISSING_API_KEY"
    assert exc_info.value.status_code == 503


def test_groq_missing_api_key_raises_structured_error():
    settings = _settings(model_provider="groq", groq_api_key=None)
    with pytest.raises(ProviderError) as exc_info:
        GroqProvider(settings)
    assert exc_info.value.code == "MISSING_API_KEY"
    assert exc_info.value.status_code == 503


def test_ollama_unreachable_raises_provider_unavailable():
    settings = _settings(model_provider="ollama", ollama_base_url="http://localhost:1")
    provider = OllamaProvider(settings)
    with patch("httpx.post", side_effect=httpx.ConnectError("connection refused")):
        with pytest.raises(ProviderError) as exc_info:
            provider.generate(messages=[{"role": "user", "content": "hi"}], system_prompt="test")
    assert exc_info.value.code == "PROVIDER_UNAVAILABLE"
    assert exc_info.value.status_code == 503


def test_ollama_timeout_raises_model_timeout():
    settings = _settings(model_provider="ollama")
    provider = OllamaProvider(settings)
    with patch("httpx.post", side_effect=httpx.TimeoutException("timed out")):
        with pytest.raises(ProviderError) as exc_info:
            provider.generate(messages=[{"role": "user", "content": "hi"}], system_prompt="test")
    assert exc_info.value.code == "MODEL_TIMEOUT"
    assert exc_info.value.status_code == 504


def test_ollama_model_not_pulled_raises_structured_error():
    settings = _settings(model_provider="ollama", ollama_model="does-not-exist:1b")
    provider = OllamaProvider(settings)
    fake_response = httpx.Response(status_code=404, request=httpx.Request("POST", "http://x"))
    with patch("httpx.post", return_value=fake_response):
        with pytest.raises(ProviderError) as exc_info:
            provider.generate(messages=[{"role": "user", "content": "hi"}], system_prompt="test")
    assert exc_info.value.code == "MODEL_NOT_FOUND"
    assert exc_info.value.status_code == 503


def test_unknown_provider_raises_structured_error():
    settings = _settings(model_provider="ollama")
    settings.model_provider = "not-a-real-provider"  # bypass the Literal validation deliberately
    with pytest.raises(ProviderError) as exc_info:
        get_model_provider(settings)
    assert exc_info.value.code == "UNKNOWN_PROVIDER"
    assert exc_info.value.status_code == 500


def test_get_model_provider_dispatches_by_provider_name():
    assert isinstance(get_model_provider(_settings(model_provider="ollama")), OllamaProvider)
    with pytest.raises(ProviderError):
        get_model_provider(_settings(model_provider="anthropic", anthropic_api_key=None))
