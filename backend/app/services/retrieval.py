# Retrieval service: embeds a query and fetches top-k relevant transcript chunks from pgvector.
# See architecture.md section 4 ("Retrieve") — this is the seam the agent layer calls as a
# tool; it has no knowledge of which model provider is active.

import time
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import SessionLocal
from app.errors import AppError
from app.logging_config import get_logger
from app.models.transcript_chunk import TranscriptChunk
from app.services.embedding import embed_one

logger = get_logger(__name__)


def build_retrieval_query(message: str, history: list[dict] | None) -> str:
    """Combines the current message with the most recent prior user turn so a topic-referencing
    follow-up ("turn this into an essay", "make an HTML one-pager summarizing this") still embeds
    close to the actual subject matter, not just the formatting instruction itself.

    Found via a real round trip: "make an HTML one-pager summarizing this" retrieved zero chunks
    on its own (nothing in that sentence resembles marketplace/growth content), sending a
    perfectly answerable follow-up straight to the "not enough information" fallback. Embedding
    the current message alone silently discards the conversational context that makes "this"
    resolvable — history was already being passed to the model's messages list, just never used
    here for retrieval.
    """
    if not history:
        return message
    prior_user_turns = [h["content"] for h in history if h.get("role") == "user"]
    if not prior_user_turns:
        return message
    return f"{prior_user_turns[-1]}\n\n{message}"


@dataclass
class RetrievedChunk:
    chunk_id: str
    episode_title: str
    guest_name: str | None
    source_file: str
    chunk_index: int
    content: str
    relevance_score: float


def retrieve(
    query: str,
    top_k: int | None = None,
    min_score: float | None = None,
    session: Session | None = None,
) -> list[RetrievedChunk]:
    """Embeds `query` and returns the top-k transcript chunks above `min_score` cosine similarity.

    Returns an empty list (not an error) when nothing clears the relevance threshold — the
    agent layer treats that as the signal to respond with "not enough information" rather than
    generating an ungrounded answer (see PRD.md Flow B acceptance criteria).
    """
    settings = get_settings()
    top_k = top_k if top_k is not None else settings.retrieval_top_k
    min_score = min_score if min_score is not None else settings.retrieval_min_score
    started = time.monotonic()

    query_vector = embed_one(query)

    owns_session = session is None
    session = session or SessionLocal()
    try:
        distance = TranscriptChunk.embedding.cosine_distance(query_vector)
        stmt = select(TranscriptChunk, distance.label("distance")).order_by(distance).limit(top_k)
        rows = session.execute(stmt).all()
    except SQLAlchemyError as exc:
        logger.warning("db_error", op="retrieve", query_preview=query[:80], error=str(exc))
        raise AppError("DB_UNAVAILABLE", "Could not query the transcript knowledge base.", 503) from exc
    finally:
        if owns_session:
            session.close()

    results: list[RetrievedChunk] = []
    for chunk, distance_value in rows:
        score = 1.0 - float(distance_value)
        if score < min_score:
            continue
        results.append(
            RetrievedChunk(
                chunk_id=str(chunk.id),
                episode_title=chunk.episode_title,
                guest_name=chunk.guest_name,
                source_file=chunk.source_file,
                chunk_index=chunk.chunk_index,
                content=chunk.content,
                relevance_score=round(score, 4),
            )
        )

    logger.info(
        "retrieval_completed",
        outcome="grounded" if results else "empty",
        query_preview=query[:80],
        top_k=top_k,
        min_score=min_score,
        num_candidates=len(rows),
        num_results=len(results),
        top_score=results[0].relevance_score if results else None,
        latency_ms=round((time.monotonic() - started) * 1000),
    )
    return results


def format_sources_section(chunks: list[RetrievedChunk]) -> str:
    """Renders a "Sources" section directly from retrieval results — never from model output.

    Server-side citation guarantee (design.md decision #1): a weaker model may ignore an inline
    "cite every claim" instruction (observed with llama3.2:3b — see PRD.md's risk table), so
    grounding cannot depend on the model choosing to comply. This is appended to every grounded
    response regardless of what the model's prose contains. Deduped by episode (not per-chunk)
    for readability — the API/DB layer still keeps full per-chunk citation granularity.
    """
    seen: dict[tuple[str, str | None], RetrievedChunk] = {}
    for c in chunks:
        key = (c.episode_title, c.guest_name)
        if key not in seen:
            seen[key] = c

    lines = [
        f'{i}. {c.guest_name or "Unknown guest"} — "{c.episode_title}"'
        for i, c in enumerate(seen.values(), start=1)
    ]
    return "**Sources:**\n" + "\n".join(lines)
