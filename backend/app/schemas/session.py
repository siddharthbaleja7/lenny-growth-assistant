from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class CreateSessionRequest(BaseModel):
    client_label: str | None = Field(default=None, max_length=200)


class SessionSummary(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    session_id: UUID
    created_at: datetime
    updated_at: datetime
    client_label: str | None
    model_provider: str


class SessionListResponse(BaseModel):
    sessions: list[SessionSummary]


class MessageOut(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    id: UUID
    role: str
    content: str
    provider_used: str | None
    model_name: str | None
    created_at: datetime
    artifact_id: UUID | None = None


class SessionDetailResponse(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    session_id: UUID
    model_provider: str
    messages: list[MessageOut]


class SendMessageRequest(BaseModel):
    content: str = Field(min_length=1, max_length=4000)


class SourceOut(BaseModel):
    episode_title: str
    guest_name: str | None
    chunk_id: UUID
    relevance_score: float


class SendMessageResponse(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    message_id: UUID
    content: str
    provider_used: str | None
    model_name: str | None
    latency_ms: int
    intent: str
    sources: list[SourceOut]
    artifact_id: UUID | None = None
