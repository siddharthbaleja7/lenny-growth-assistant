# API-level tests for /sessions and /artifacts. Two different testing strategies are used
# deliberately:
#   - Persistence/linkage/validation tests mock the skill layer (answer_question/generate_essay/
#     generate_artifact) so they're fast and deterministic — they're testing OUR persistence and
#     routing logic, not model output quality (that's covered by manual testing + the retrieval
#     integration tests in test_retrieval.py).
#   - Resilience tests (missing key, Ollama unreachable) deliberately do NOT mock — they exercise
#     the real retrieval call and a real failed provider call end-to-end, via dependency overrides
#     on `get_settings`, so they prove the actual failure path works, not just that our mocks do.

import uuid
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

from app.config import Settings, get_settings
from app.db import SessionLocal, get_db
from app.main import app
from app.models import TranscriptChunk
from app.services.retrieval import RetrievedChunk

client = TestClient(app)


@pytest.fixture
def real_chunk() -> RetrievedChunk:
    """A RetrievedChunk backed by an actual transcript_chunks row, so SourceCited's FK
    constraint (chunk_id REFERENCES transcript_chunks(id)) is satisfied when a test exercises
    the persistence path with a mocked skill result instead of a real retrieval call."""
    session = SessionLocal()
    try:
        row = session.query(TranscriptChunk).first()
        assert row is not None, "Sample corpus must be ingested for these tests (see README)."
        return RetrievedChunk(
            chunk_id=str(row.id),
            episode_title=row.episode_title,
            guest_name=row.guest_name,
            source_file=row.source_file,
            chunk_index=row.chunk_index,
            content=row.content,
            relevance_score=0.9,
        )
    finally:
        session.close()


class _FakeResult:
    def __init__(self, content, sources, **extra):
        self.content = content
        self.provider_used = "ollama"
        self.model_name = "llama3.2:3b"
        self.latency_ms = 42
        self.sources = sources
        for k, v in extra.items():
            setattr(self, k, v)


def _create_session() -> str:
    response = client.post("/sessions", json={"client_label": "pytest"})
    assert response.status_code == 200
    return response.json()["session_id"]


# --- Session creation --------------------------------------------------------------------------


def test_create_session_returns_summary():
    response = client.post("/sessions", json={"client_label": "test-session"})
    assert response.status_code == 200
    body = response.json()
    assert uuid.UUID(body["session_id"])
    assert body["client_label"] == "test-session"
    assert body["model_provider"] in ("anthropic", "ollama", "groq")


def test_create_session_without_label_defaults_to_none():
    response = client.post("/sessions", json={})
    assert response.status_code == 200
    assert response.json()["client_label"] is None


def test_list_sessions_includes_created_session():
    session_id = _create_session()
    response = client.get("/sessions")
    assert response.status_code == 200
    ids = [s["session_id"] for s in response.json()["sessions"]]
    assert session_id in ids


def test_get_session_not_found_returns_structured_404():
    response = client.get(f"/sessions/{uuid.uuid4()}")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "SESSION_NOT_FOUND"


# --- Message persistence -----------------------------------------------------------------------


def test_send_message_persists_user_and_assistant_messages(real_chunk):
    session_id = _create_session()
    with patch("app.routers.sessions.answer_question") as mock_answer:
        mock_answer.return_value = _FakeResult("A grounded test answer.", [real_chunk])
        response = client.post(f"/sessions/{session_id}/messages", json={"content": "test question"})

    assert response.status_code == 200
    body = response.json()
    assert body["content"] == "A grounded test answer."
    assert body["intent"] == "answer_question"
    assert len(body["sources"]) == 1
    assert body["sources"][0]["episode_title"] == real_chunk.episode_title

    detail = client.get(f"/sessions/{session_id}").json()
    roles = [m["role"] for m in detail["messages"]]
    assert roles == ["user", "assistant"]
    assert detail["messages"][0]["content"] == "test question"
    assert detail["messages"][1]["content"] == "A grounded test answer."


def test_send_message_bumps_session_updated_at(real_chunk):
    session_id = _create_session()
    before = {s["session_id"]: s["updated_at"] for s in client.get("/sessions").json()["sessions"]}
    with patch("app.routers.sessions.answer_question") as mock_answer:
        mock_answer.return_value = _FakeResult("answer", [real_chunk])
        client.post(f"/sessions/{session_id}/messages", json={"content": "q"})
    after = {s["session_id"]: s["updated_at"] for s in client.get("/sessions").json()["sessions"]}
    assert after[session_id] > before[session_id]


def test_send_message_to_nonexistent_session_returns_404():
    response = client.post(f"/sessions/{uuid.uuid4()}/messages", json={"content": "hi"})
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "SESSION_NOT_FOUND"


# --- Artifact linkage (including session-resume linkage) --------------------------------------


def test_essay_intent_creates_artifact_and_links_it_in_response_and_on_resume(real_chunk):
    session_id = _create_session()
    with patch("app.routers.sessions.generate_essay") as mock_essay:
        mock_essay.return_value = _FakeResult("A full essay body.", [real_chunk])
        response = client.post(f"/sessions/{session_id}/messages", json={"content": "turn this into an essay"})

    assert response.status_code == 200
    body = response.json()
    assert body["intent"] == "write_essay"
    assert body["artifact_id"] is not None

    artifact = client.get(f"/artifacts/{body['artifact_id']}")
    assert artifact.status_code == 200
    assert artifact.json()["type"] == "markdown"
    assert artifact.json()["content"] == "A full essay body."

    # The bug this was written to catch: GET /sessions/{id} must surface the same per-message
    # artifact linkage, so resuming a session restores its Artifact Viewer state.
    detail = client.get(f"/sessions/{session_id}").json()
    assistant_message = next(m for m in detail["messages"] if m["role"] == "assistant")
    assert assistant_message["artifact_id"] == body["artifact_id"]


def test_artifact_intent_creates_html_artifact_and_short_chat_summary(real_chunk):
    session_id = _create_session()
    with patch("app.routers.sessions.generate_artifact") as mock_gen:
        mock_gen.return_value = _FakeResult(
            "<html>full doc</html>",
            [real_chunk],
            type="html",
            title="Test artifact",
            message_summary="Short chat pointer to the artifact.",
        )
        response = client.post(f"/sessions/{session_id}/messages", json={"content": "make an html one-pager"})

    assert response.status_code == 200
    body = response.json()
    assert body["intent"] == "generate_artifact"
    # The chat message is the short summary, NOT the full artifact content.
    assert body["content"] == "Short chat pointer to the artifact."
    assert body["artifact_id"] is not None

    artifact = client.get(f"/artifacts/{body['artifact_id']}").json()
    assert artifact["type"] == "html"
    assert artifact["content"] == "<html>full doc</html>"


def test_user_message_never_carries_an_artifact_id(real_chunk):
    session_id = _create_session()
    with patch("app.routers.sessions.generate_essay") as mock_essay:
        mock_essay.return_value = _FakeResult("essay body", [real_chunk])
        client.post(f"/sessions/{session_id}/messages", json={"content": "turn this into an essay"})

    detail = client.get(f"/sessions/{session_id}").json()
    user_message = next(m for m in detail["messages"] if m["role"] == "user")
    assert user_message["artifact_id"] is None


def test_get_artifact_not_found_returns_structured_404():
    response = client.get(f"/artifacts/{uuid.uuid4()}")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "ARTIFACT_NOT_FOUND"


# --- Validation / error shapes -------------------------------------------------------------------


def test_send_empty_message_returns_422_validation_error():
    session_id = _create_session()
    response = client.post(f"/sessions/{session_id}/messages", json={"content": ""})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


def test_send_overlong_message_returns_422():
    session_id = _create_session()
    response = client.post(f"/sessions/{session_id}/messages", json={"content": "x" * 4001})
    assert response.status_code == 422


def test_send_message_missing_content_field_returns_422():
    session_id = _create_session()
    response = client.post(f"/sessions/{session_id}/messages", json={})
    assert response.status_code == 422


def test_error_response_shape_is_consistent():
    response = client.get(f"/sessions/{uuid.uuid4()}")
    body = response.json()
    assert set(body.keys()) == {"error"}
    assert set(body["error"].keys()) == {"code", "message", "detail"}


# --- Empty retrieval -> "not enough information", never a hallucinated answer -----------------


def test_qa_skips_model_call_entirely_when_ungrounded():
    from app.agent.qa import NOT_ENOUGH_INFO, answer_question

    with patch("app.agent.qa.get_model_provider") as mock_get_provider:
        result = answer_question("What's the best way to design a distributed database's consensus protocol?")

    assert result.content == NOT_ENOUGH_INFO
    assert result.sources == []
    assert result.provider_used is None
    mock_get_provider.assert_not_called()  # the point: no model call means no hallucination risk


def test_essay_skips_model_call_entirely_when_ungrounded():
    from app.agent.skills.ship30_essay import generate_essay

    with patch("app.agent.skills.ship30_essay.get_model_provider") as mock_get_provider:
        result = generate_essay("zzqx unrelated nonsense topic with no transcript coverage")

    assert "don't have enough information" in result.content
    assert result.sources == []
    mock_get_provider.assert_not_called()


def test_artifact_gen_skips_model_call_entirely_when_ungrounded():
    from app.agent.skills.artifact_gen import generate_artifact

    with patch("app.agent.skills.artifact_gen.get_model_provider") as mock_get_provider:
        result = generate_artifact("zzqx unrelated nonsense topic with no transcript coverage", artifact_type="markdown")

    assert "don't have enough information" in result.content
    mock_get_provider.assert_not_called()


# --- Greeting/small-talk: no retrieval, no citation requirement — additive, not a loosening ----


def test_greeting_never_calls_retrieval_but_a_real_question_still_does():
    session_id = _create_session()

    with patch("app.agent.qa.retrieve") as mock_retrieve:
        response = client.post(f"/sessions/{session_id}/messages", json={"content": "hey, what can you do?"})
        assert response.status_code == 200
        body = response.json()
        assert body["intent"] == "greeting"
        assert body["sources"] == []
        assert "Sources:" not in body["content"]
        mock_retrieve.assert_not_called()

    with patch("app.agent.qa.retrieve") as mock_retrieve:
        mock_retrieve.return_value = []
        response = client.post(
            f"/sessions/{session_id}/messages",
            json={"content": "How should I think about pricing for a marketplace business?"},
        )
        assert response.status_code == 200
        assert response.json()["intent"] == "answer_question"
        mock_retrieve.assert_called_once()


def test_greeting_reply_is_persisted_like_any_other_message():
    session_id = _create_session()
    response = client.post(f"/sessions/{session_id}/messages", json={"content": "thanks!"})
    assert response.status_code == 200
    assert response.json()["artifact_id"] is None

    detail = client.get(f"/sessions/{session_id}").json()
    assistant_message = next(m for m in detail["messages"] if m["role"] == "assistant")
    assert assistant_message["content"] == response.json()["content"]
    assert assistant_message["provider_used"] is None


# --- Full end-to-end resilience: missing API key / Ollama unreachable (NOT mocked) -------------
# These exercise the real retrieval call and a real failed provider call, via a get_settings
# override — proving the actual failure path works end-to-end, not just that a mock was wired.


def test_send_message_missing_anthropic_key_returns_structured_error_end_to_end():
    session_id = _create_session()

    app.dependency_overrides[get_settings] = lambda: Settings(model_provider="anthropic", anthropic_api_key=None)
    try:
        response = client.post(
            f"/sessions/{session_id}/messages",
            json={"content": "How should I think about building a growth model for a marketplace business?"},
        )
    finally:
        app.dependency_overrides.pop(get_settings, None)

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "MISSING_API_KEY"


def test_send_message_ollama_unreachable_returns_structured_error_end_to_end():
    session_id = _create_session()

    app.dependency_overrides[get_settings] = lambda: Settings(model_provider="ollama", ollama_base_url="http://localhost:1")
    try:
        response = client.post(
            f"/sessions/{session_id}/messages",
            json={"content": "How should I think about building a growth model for a marketplace business?"},
        )
    finally:
        app.dependency_overrides.pop(get_settings, None)

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "PROVIDER_UNAVAILABLE"


# --- DB connection loss --------------------------------------------------------------------------
# Simulated via a get_db override rather than actually stopping the shared dev Postgres instance
# (which would break every other test and this session's other work).


class _BrokenSession:
    def get(self, *args, **kwargs):
        raise SQLAlchemyError("simulated connection loss")

    def query(self, *args, **kwargs):
        raise SQLAlchemyError("simulated connection loss")

    def add(self, *args, **kwargs):
        pass  # real failures surface at flush/commit, not at the in-memory add()

    def commit(self, *args, **kwargs):
        raise SQLAlchemyError("simulated connection loss")

    def rollback(self, *args, **kwargs):
        pass

    def close(self):
        pass


@pytest.fixture
def broken_db():
    # Must be an actual generator function (yield, not a lambda returning an iterator) — FastAPI
    # only manages a dependency as a context-managed generator when it recognizes it as one via
    # inspect.isgeneratorfunction; a lambda returning iter([...]) is treated as a plain callable
    # and its return value (the iterator itself) is handed to the route unmodified.
    def _override():
        yield _BrokenSession()

    app.dependency_overrides[get_db] = _override
    yield
    app.dependency_overrides.pop(get_db, None)


def test_list_sessions_returns_structured_error_on_db_failure(broken_db):
    response = client.get("/sessions")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "DB_UNAVAILABLE"


def test_create_session_returns_structured_error_on_db_failure(broken_db):
    response = client.post("/sessions", json={})
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "DB_UNAVAILABLE"


def test_get_session_returns_structured_error_on_db_failure(broken_db):
    response = client.get(f"/sessions/{uuid.uuid4()}")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "DB_UNAVAILABLE"


def test_get_artifact_returns_structured_error_on_db_failure(broken_db):
    response = client.get(f"/artifacts/{uuid.uuid4()}")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "DB_UNAVAILABLE"
