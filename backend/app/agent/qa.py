# Grounded Q&A: retrieval.py -> ModelProvider, answers constrained to retrieved chunks only.
# See architecture.md section 4 ("Retrieve") and PRD.md Flow B acceptance criteria.

import time
from dataclasses import dataclass

from app.agent.providers import get_model_provider
from app.config import Settings, get_settings
from app.logging_config import get_logger
from app.services.retrieval import RetrievedChunk, build_retrieval_query, format_sources_section, retrieve

logger = get_logger(__name__)

NOT_ENOUGH_INFO = "I don't have enough information in Lenny's Podcast transcripts to answer that."

SYSTEM_PROMPT_TEMPLATE = """You are the Lenny Growth Assistant. You answer product and growth \
questions strictly using the CONTEXT below, which is excerpted from Lenny's Podcast transcripts.

Rules:
- Only make claims that are supported by the CONTEXT. Do not use outside knowledge, even if you \
believe it to be true.
- Cite the source for every substantive claim, in the form (Guest Name, "Episode Title"), \
placed right after the claim it supports.
- If the CONTEXT does not fully support an answer, say so explicitly rather than filling the \
gap with your own knowledge.
- Be direct and specific. Do not pad the answer with disclaimers beyond what these rules require.

CONTEXT:
{context}
"""


@dataclass
class QAResult:
    content: str
    provider_used: str | None
    model_name: str | None
    latency_ms: int
    sources: list[RetrievedChunk]


def _format_context(chunks: list[RetrievedChunk]) -> str:
    blocks = []
    for c in chunks:
        guest = c.guest_name or "Unknown guest"
        blocks.append(f'[Source: {guest}, "{c.episode_title}"]\n{c.content}')
    return "\n\n---\n\n".join(blocks)


def answer_question(query: str, history: list[dict] | None = None, settings: Settings | None = None) -> QAResult:
    settings = settings or get_settings()
    started = time.monotonic()

    retrieval_query = build_retrieval_query(query, history)
    chunks = retrieve(retrieval_query, top_k=settings.retrieval_top_k, min_score=settings.retrieval_min_score)

    if not chunks:
        latency_ms = round((time.monotonic() - started) * 1000)
        logger.info("qa_answered", outcome="no_grounding", latency_ms=latency_ms, num_sources=0)
        return QAResult(
            content=NOT_ENOUGH_INFO,
            provider_used=None,
            model_name=None,
            latency_ms=latency_ms,
            sources=[],
        )

    system_prompt = SYSTEM_PROMPT_TEMPLATE.format(context=_format_context(chunks))
    messages = [*(history or []), {"role": "user", "content": query}]

    provider = get_model_provider(settings)
    model_name = {
        "anthropic": settings.anthropic_model,
        "ollama": settings.ollama_model,
        "groq": settings.groq_model,
    }[settings.model_provider]

    try:
        content = provider.generate(messages=messages, system_prompt=system_prompt)
    except Exception:
        latency_ms = round((time.monotonic() - started) * 1000)
        logger.warning(
            "qa_answered",
            outcome="provider_error",
            provider=settings.model_provider,
            model=model_name,
            latency_ms=latency_ms,
        )
        raise

    content = f"{content.rstrip()}\n\n---\n{format_sources_section(chunks)}"

    latency_ms = round((time.monotonic() - started) * 1000)
    logger.info(
        "qa_answered",
        outcome="success",
        provider=settings.model_provider,
        model=model_name,
        latency_ms=latency_ms,
        num_sources=len(chunks),
        top_score=chunks[0].relevance_score,
    )

    return QAResult(
        content=content,
        provider_used=settings.model_provider,
        model_name=model_name,
        latency_ms=latency_ms,
        sources=chunks,
    )
