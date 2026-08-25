from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", protected_namespaces=())

    # --- Database ---
    database_url: str = "postgresql+psycopg://lenny:lenny@postgres:5432/lenny_growth_assistant"

    # --- Model provider toggle ---
    # "groq" is a temporary interim dev/testing option (free-tier, OpenAI-compatible API) used
    # while no Anthropic key is available — see PRD.md assumption #5. AnthropicProvider remains
    # the intended production/eval path per the assignment's Agent SDK requirement.
    model_provider: Literal["anthropic", "ollama", "groq"] = "anthropic"

    # --- Anthropic (cloud) ---
    anthropic_api_key: str | None = None
    anthropic_model: str = "claude-sonnet-5"

    # --- Groq (temporary interim cloud dev option — see note above) ---
    groq_api_key: str | None = None
    groq_model: str = "openai/gpt-oss-120b"

    # --- Ollama (local) ---
    ollama_base_url: str = "http://host.docker.internal:11434"
    ollama_model: str = "llama3.2:3b"

    # --- Retrieval ---
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    retrieval_top_k: int = 6
    retrieval_min_score: float = 0.35

    # --- App ---
    log_level: str = "INFO"
    cors_origins: list[str] = ["http://localhost:5173"]


@lru_cache
def get_settings() -> Settings:
    return Settings()
