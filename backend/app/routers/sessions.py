import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session as DBSession

from app.agent.greeting import greeting_reply
from app.agent.qa import answer_question
from app.agent.router import classify_intent
from app.agent.skills.artifact_gen import generate_artifact, infer_artifact_type
from app.agent.skills.ship30_essay import generate_essay
from app.config import Settings, get_settings
from app.db import get_db
from app.errors import AppError
from app.logging_config import get_logger
from app.models import Artifact, Message, Session as SessionModel, SourceCited
from app.schemas.session import (
    CreateSessionRequest,
    MessageOut,
    SendMessageRequest,
    SendMessageResponse,
    SessionDetailResponse,
    SessionListResponse,
    SessionSummary,
    SourceOut,
)

logger = get_logger(__name__)
router = APIRouter(prefix="/sessions", tags=["sessions"])


def _session_summary(session: SessionModel) -> SessionSummary:
    return SessionSummary(
        session_id=session.id,
        created_at=session.created_at,
        updated_at=session.updated_at,
        client_label=session.client_label,
        model_provider=session.model_provider,
    )


def _get_session_or_404(db: DBSession, session_id: uuid.UUID) -> SessionModel:
    try:
        session = db.get(SessionModel, session_id)
    except SQLAlchemyError as exc:
        logger.warning("db_error", op="get_session", session_id=str(session_id), error=str(exc))
        raise AppError("DB_UNAVAILABLE", "Could not look up the session.", 503) from exc
    if session is None:
        raise AppError("SESSION_NOT_FOUND", f"No session with id {session_id}.", 404)
    return session


@router.post("", response_model=SessionSummary)
def create_session(
    body: CreateSessionRequest,
    db: DBSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> SessionSummary:
    session = SessionModel(client_label=body.client_label, model_provider=settings.model_provider)
    try:
        db.add(session)
        db.commit()
        db.refresh(session)
    except SQLAlchemyError as exc:
        db.rollback()
        logger.warning("db_error", op="create_session", error=str(exc))
        raise AppError("DB_UNAVAILABLE", "Could not create the session.", 503) from exc

    logger.info("session_created", session_id=str(session.id), provider=session.model_provider)
    return _session_summary(session)


@router.get("", response_model=SessionListResponse)
def list_sessions(db: DBSession = Depends(get_db)) -> SessionListResponse:
    try:
        rows = db.query(SessionModel).order_by(SessionModel.updated_at.desc()).all()
    except SQLAlchemyError as exc:
        logger.warning("db_error", op="list_sessions", error=str(exc))
        raise AppError("DB_UNAVAILABLE", "Could not list sessions.", 503) from exc
    return SessionListResponse(sessions=[_session_summary(r) for r in rows])


@router.get("/{session_id}", response_model=SessionDetailResponse)
def get_session(session_id: uuid.UUID, db: DBSession = Depends(get_db)) -> SessionDetailResponse:
    session = _get_session_or_404(db, session_id)
    try:
        messages = (
            db.query(Message).filter_by(session_id=session_id).order_by(Message.created_at).all()
        )
        artifacts = db.query(Artifact).filter_by(session_id=session_id).all()
    except SQLAlchemyError as exc:
        logger.warning("db_error", op="get_session_detail", session_id=str(session_id), error=str(exc))
        raise AppError("DB_UNAVAILABLE", "Could not load session messages.", 503) from exc

    # Per-message artifact linkage: resuming a session needs to know which message produced
    # which artifact so the frontend can restore the Artifact Viewer, not just the chat text.
    artifact_id_by_message = {a.message_id: a.id for a in artifacts if a.message_id is not None}

    return SessionDetailResponse(
        session_id=session.id,
        model_provider=session.model_provider,
        messages=[
            MessageOut(
                id=m.id,
                role=m.role,
                content=m.content,
                provider_used=m.provider_used,
                model_name=m.model_name,
                created_at=m.created_at,
                artifact_id=artifact_id_by_message.get(m.id),
            )
            for m in messages
        ],
    )


@router.post("/{session_id}/messages", response_model=SendMessageResponse)
def send_message(
    session_id: uuid.UUID,
    body: SendMessageRequest,
    db: DBSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> SendMessageResponse:
    session = _get_session_or_404(db, session_id)

    user_message = Message(session_id=session_id, role="user", content=body.content)
    try:
        db.add(user_message)
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        logger.warning("db_error", op="save_user_message", session_id=str(session_id), error=str(exc))
        raise AppError("DB_UNAVAILABLE", "Could not save your message.", 503) from exc

    decision = classify_intent(body.content)
    logger.info(
        "intent_classified",
        session_id=str(session_id),
        intent=decision.intent,
        matched_keyword=decision.matched_keyword,
    )
    try:
        history_rows = (
            db.query(Message)
            .filter_by(session_id=session_id)
            .order_by(Message.created_at)
            .all()
        )
    except SQLAlchemyError as exc:
        logger.warning("db_error", op="load_history", session_id=str(session_id), error=str(exc))
        raise AppError("DB_UNAVAILABLE", "Could not load conversation history.", 503) from exc

    history = [
        {"role": m.role, "content": m.content}
        for m in history_rows[:-1]
        if m.role in ("user", "assistant")
    ]

    if decision.intent == "greeting":
        result = greeting_reply()
    elif decision.intent == "write_essay":
        result = generate_essay(body.content, history=history, settings=settings)
    elif decision.intent == "generate_artifact":
        result = generate_artifact(
            body.content,
            artifact_type=infer_artifact_type(body.content),
            history=history,
            settings=settings,
        )
    else:
        result = answer_question(body.content, history=history, settings=settings)

    # generate_artifact keeps the chat bubble short (the artifact itself lives in the Artifact
    # Viewer, not the chat transcript) — every other skill's full output IS the chat message.
    message_content = getattr(result, "message_summary", result.content)

    assistant_message = Message(
        session_id=session_id,
        role="assistant",
        content=message_content,
        provider_used=result.provider_used,
        model_name=result.model_name,
        latency_ms=result.latency_ms,
    )
    artifact_id: uuid.UUID | None = None
    try:
        db.add(assistant_message)
        db.commit()
        db.refresh(assistant_message)

        for src in result.sources:
            db.add(
                SourceCited(
                    message_id=assistant_message.id,
                    episode_title=src.episode_title,
                    guest_name=src.guest_name,
                    chunk_id=uuid.UUID(src.chunk_id),
                    relevance_score=src.relevance_score,
                )
            )

        artifact_spec: tuple[str, str] | None = None  # (type, title)
        if decision.intent == "write_essay" and result.sources:
            artifact_spec = ("markdown", body.content[:200])
        elif decision.intent == "generate_artifact" and result.sources:
            artifact_spec = (result.type, result.title)

        if artifact_spec:
            artifact_type, artifact_title = artifact_spec
            artifact = Artifact(
                session_id=session_id,
                message_id=assistant_message.id,
                type=artifact_type,
                title=artifact_title,
                content=result.content,
            )
            db.add(artifact)
            db.flush()
            artifact_id = artifact.id

        session.updated_at = datetime.now(timezone.utc)
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        logger.warning("db_error", op="save_assistant_response", session_id=str(session_id), error=str(exc))
        raise AppError("DB_UNAVAILABLE", "Could not save the assistant's response.", 503) from exc

    logger.info(
        "message_answered",
        session_id=str(session_id),
        provider=result.provider_used,
        latency_ms=result.latency_ms,
        num_sources=len(result.sources),
        artifact_id=str(artifact_id) if artifact_id else None,
    )

    return SendMessageResponse(
        message_id=assistant_message.id,
        content=assistant_message.content,
        provider_used=assistant_message.provider_used,
        model_name=assistant_message.model_name,
        latency_ms=assistant_message.latency_ms,
        intent=decision.intent,
        sources=[
            SourceOut(
                episode_title=s.episode_title,
                guest_name=s.guest_name,
                chunk_id=uuid.UUID(s.chunk_id),
                relevance_score=s.relevance_score,
            )
            for s in result.sources
        ],
        artifact_id=artifact_id,
    )
