# ModelProvider abstraction: the single seam between the agent layer and the underlying LLM.
# See architecture.md section 6 ("Model toggle — end to end"). AnthropicProvider and
# OllamaProvider both satisfy the same interface; get_model_provider() is the ONLY place that
# branches on MODEL_PROVIDER — qa.py and every future skill depend only on ModelProvider.
#
# Every failure mode (missing key, unreachable host, timeout, model not pulled) is translated
# into a ProviderError with a stable `code` and an appropriate HTTP status, so the API layer
# can return a structured error instead of a raw traceback or an indefinite hang.

from abc import ABC, abstractmethod

import httpx

from app.config import Settings
from app.errors import AppError
from app.logging_config import get_logger

logger = get_logger(__name__)


class ProviderError(AppError):
    pass


DEFAULT_MAX_TOKENS = 1500  # sized for a Q&A answer; callers generating longer content (e.g. the
# ~1,250-word essay skill) must pass a larger max_tokens explicitly — a truncated essay with no
# ending/takeaway is a silent content-quality bug, not just a formatting nit.


class ModelProvider(ABC):
    @abstractmethod
    def generate(
        self,
        messages: list[dict],
        system_prompt: str,
        tools: list[dict] | None = None,
        max_tokens: int = DEFAULT_MAX_TOKENS,
    ) -> str:
        """Returns the full generated text for one turn. Raises ProviderError on failure."""


class AnthropicProvider(ModelProvider):
    def __init__(self, settings: Settings):
        if not settings.anthropic_api_key:
            raise ProviderError(
                "MISSING_API_KEY",
                "ANTHROPIC_API_KEY is not set. Set it in .env or switch MODEL_PROVIDER=ollama.",
                503,
            )
        import anthropic

        self._anthropic = anthropic
        self._client = anthropic.Anthropic(api_key=settings.anthropic_api_key, timeout=30.0)
        self._model = settings.anthropic_model

    def generate(
        self,
        messages: list[dict],
        system_prompt: str,
        tools: list[dict] | None = None,
        max_tokens: int = DEFAULT_MAX_TOKENS,
    ) -> str:
        try:
            response = self._client.messages.create(
                model=self._model,
                system=system_prompt,
                messages=messages,
                max_tokens=max_tokens,
            )
        except self._anthropic.AuthenticationError as exc:
            raise ProviderError("MISSING_API_KEY", "Anthropic rejected the configured API key.", 503) from exc
        except self._anthropic.APITimeoutError as exc:
            raise ProviderError("MODEL_TIMEOUT", "Anthropic request timed out.", 504) from exc
        except self._anthropic.APIConnectionError as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", "Could not reach the Anthropic API.", 503) from exc
        except self._anthropic.APIError as exc:
            raise ProviderError("PROVIDER_ERROR", f"Anthropic API error: {exc}", 502) from exc

        return "".join(block.text for block in response.content if block.type == "text")


class OllamaProvider(ModelProvider):
    def __init__(self, settings: Settings):
        self._base_url = settings.ollama_base_url
        self._model = settings.ollama_model

    def generate(
        self,
        messages: list[dict],
        system_prompt: str,
        tools: list[dict] | None = None,
        max_tokens: int = DEFAULT_MAX_TOKENS,
    ) -> str:
        payload = {
            "model": self._model,
            "messages": [{"role": "system", "content": system_prompt}, *messages],
            "stream": False,
            "options": {"num_predict": max_tokens},
        }
        try:
            response = httpx.post(f"{self._base_url}/api/chat", json=payload, timeout=60.0)
        except httpx.ConnectError as exc:
            raise ProviderError(
                "PROVIDER_UNAVAILABLE",
                f"Ollama is unreachable at {self._base_url}. Start it with `ollama serve`.",
                503,
            ) from exc
        except httpx.TimeoutException as exc:
            raise ProviderError("MODEL_TIMEOUT", "Ollama request timed out.", 504) from exc

        if response.status_code == 404:
            raise ProviderError(
                "MODEL_NOT_FOUND",
                f"Model '{self._model}' not found in Ollama — pull it with `ollama pull {self._model}`.",
                503,
            )
        if response.status_code >= 400:
            raise ProviderError("PROVIDER_ERROR", f"Ollama returned HTTP {response.status_code}.", 502)

        return response.json().get("message", {}).get("content", "")


class GroqProvider(ModelProvider):
    """Temporary interim cloud dev/testing option — see PRD.md assumption #5. Not one of the
    two providers named in PROJECT_BRIEF.md's fixed decisions; AnthropicProvider remains the
    intended production/eval path. Uses raw httpx against Groq's OpenAI-compatible REST API
    (same pattern as OllamaProvider above) rather than pulling in an extra SDK dependency.
    """

    BASE_URL = "https://api.groq.com/openai/v1"

    def __init__(self, settings: Settings):
        if not settings.groq_api_key:
            raise ProviderError(
                "MISSING_API_KEY",
                "GROQ_API_KEY is not set. Set it in .env or switch MODEL_PROVIDER.",
                503,
            )
        self._api_key = settings.groq_api_key
        self._model = settings.groq_model

    def generate(
        self,
        messages: list[dict],
        system_prompt: str,
        tools: list[dict] | None = None,
        max_tokens: int = DEFAULT_MAX_TOKENS,
    ) -> str:
        payload = {
            "model": self._model,
            "messages": [{"role": "system", "content": system_prompt}, *messages],
            "max_tokens": max_tokens,
        }
        headers = {"Authorization": f"Bearer {self._api_key}"}
        try:
            response = httpx.post(
                f"{self.BASE_URL}/chat/completions", json=payload, headers=headers, timeout=30.0
            )
        except httpx.ConnectError as exc:
            raise ProviderError("PROVIDER_UNAVAILABLE", "Could not reach the Groq API.", 503) from exc
        except httpx.TimeoutException as exc:
            raise ProviderError("MODEL_TIMEOUT", "Groq request timed out.", 504) from exc

        if response.status_code == 401:
            raise ProviderError("MISSING_API_KEY", "Groq rejected the configured API key.", 503)
        if response.status_code >= 400:
            raise ProviderError(
                "PROVIDER_ERROR", f"Groq returned HTTP {response.status_code}: {response.text[:200]}", 502
            )

        return response.json()["choices"][0]["message"]["content"]


def get_model_provider(settings: Settings) -> ModelProvider:
    if settings.model_provider == "anthropic":
        return AnthropicProvider(settings)
    if settings.model_provider == "ollama":
        return OllamaProvider(settings)
    if settings.model_provider == "groq":
        return GroqProvider(settings)
    raise ProviderError("UNKNOWN_PROVIDER", f"Unknown model provider: {settings.model_provider}", 500)
