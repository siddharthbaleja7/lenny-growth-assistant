# Artifact generation skill: Markdown documents or self-contained HTML/CSS snippets, grounded
# in the conversation's retrieved transcript knowledge. See architecture.md section 7 for the
# rendering-side security model (sandboxed iframe / sanitizing Markdown renderer) this content
# flows into — this skill only generates and stores content; nothing here executes it.

import re
import time
from dataclasses import dataclass
from typing import Literal

from app.agent.providers import get_model_provider
from app.config import Settings, get_settings
from app.logging_config import get_logger
from app.services.retrieval import RetrievedChunk, build_retrieval_query, format_sources_section, retrieve

logger = get_logger(__name__)

ArtifactType = Literal["markdown", "html"]

MAX_OUTPUT_TOKENS = 2500

MARKDOWN_PROMPT = """You are generating a Markdown document artifact for The Lenny Growth \
Assistant, grounded strictly in Lenny's Podcast transcripts provided as CONTEXT below.

- Produce a well-structured Markdown document (headings, bullets, bold where useful) that \
fulfills the user's request.
- Every substantive claim must be traceable to CONTEXT. Cite using the exact guest name and \
episode title from each claim's "[Source: Guest Name, "Episode Title"]" tag, in the form \
(Guest Name, "Episode Title") on first mention of a source, and a short natural attribution \
(e.g. "Dan explains...") on later mentions of the same source — never a generic "(source)" \
placeholder.
- Attribute claims to the GUEST named in the CONTEXT tag only, never to the podcast host, even \
if a CONTEXT block's raw text includes the host's own turn making that point.
- If CONTEXT doesn't support fulfilling the request, say so explicitly instead of inventing \
content.

CONTEXT:
{context}
"""

HTML_PROMPT = """You are generating a self-contained HTML/CSS artifact for The Lenny Growth \
Assistant, grounded strictly in Lenny's Podcast transcripts provided as CONTEXT below.

Hard requirements:
- Output ONLY a complete, self-contained HTML document (<!DOCTYPE html> through </html>). No \
Markdown code fences, no explanation before or after.
- Inline all CSS in a <style> tag. Do NOT reference any external stylesheet, font, image, or \
script. Do NOT include any <script> that makes a network request (fetch, XHR, WebSocket, a form \
submitting to an external URL) — this artifact renders in a sandboxed iframe with no network \
egress, so such calls will fail anyway and must not be attempted.
- Every substantive claim must be traceable to CONTEXT, attributed to the GUEST named in each \
claim's "[Source: Guest Name, "Episode Title"]" tag — never the podcast host. Render citations \
as visible text on the page (e.g. a small "Source: Guest — Episode" line), not as HTML comments.
- If CONTEXT doesn't support fulfilling the request, output a simple HTML page saying so \
explicitly instead of inventing content.

CONTEXT:
{context}
"""

# Injected into every generated HTML artifact's <head> regardless of what the model produced —
# see architecture.md section 7. Defense in depth: the sandboxed iframe (sandbox="allow-scripts"
# only, no allow-same-origin, srcdoc) is the primary control; this CSP is a second, deterministic
# layer that doesn't depend on the model remembering to include it correctly.
INJECTED_CSP = (
    '<meta http-equiv="Content-Security-Policy" '
    'content="default-src \'none\'; style-src \'unsafe-inline\'; script-src \'unsafe-inline\'">'
)


@dataclass
class ArtifactGenResult:
    content: str  # full artifact content (markdown or html) — what gets stored in `artifacts`
    message_summary: str  # short chat-bubble text — the artifact itself lives in the viewer
    type: ArtifactType
    title: str
    provider_used: str | None
    model_name: str | None
    latency_ms: int
    sources: list[RetrievedChunk]


def infer_artifact_type(message: str) -> ArtifactType:
    return "html" if "html" in message.lower() else "markdown"


def _format_context(chunks: list[RetrievedChunk]) -> str:
    blocks = []
    for c in chunks:
        guest = c.guest_name or "Unknown guest"
        blocks.append(f'[Source: {guest}, "{c.episode_title}"]\n{c.content}')
    return "\n\n---\n\n".join(blocks)


def _inject_csp(html: str) -> str:
    # Strip a leading/trailing ```html fence if the model added one despite instructions.
    html = re.sub(r"^```(?:html)?\s*\n", "", html.strip())
    html = re.sub(r"\n```\s*$", "", html)

    if "<head>" in html:
        return html.replace("<head>", f"<head>\n{INJECTED_CSP}", 1)
    if re.search(r"<html[^>]*>", html):
        return re.sub(r"(<html[^>]*>)", rf"\1\n<head>{INJECTED_CSP}</head>", html, count=1)
    # Model didn't produce a full document despite instructions — wrap it defensively so the
    # CSP guarantee still holds rather than shipping an uncontained artifact.
    return f"<!DOCTYPE html>\n<html>\n<head>{INJECTED_CSP}</head>\n<body>\n{html}\n</body>\n</html>"


def generate_artifact(
    instruction: str,
    artifact_type: ArtifactType,
    history: list[dict] | None = None,
    settings: Settings | None = None,
) -> ArtifactGenResult:
    settings = settings or get_settings()
    started = time.monotonic()
    title = instruction[:100]

    retrieval_query = build_retrieval_query(instruction, history)
    chunks = retrieve(retrieval_query, top_k=settings.retrieval_top_k, min_score=settings.retrieval_min_score)

    if not chunks:
        latency_ms = round((time.monotonic() - started) * 1000)
        logger.info("artifact_generated", outcome="no_grounding", type=artifact_type, latency_ms=latency_ms)
        message = "I don't have enough information in Lenny's Podcast transcripts to generate that artifact."
        return ArtifactGenResult(
            content=message if artifact_type == "markdown" else _inject_csp(f"<p>{message}</p>"),
            message_summary=message,
            type=artifact_type,
            title=title,
            provider_used=None,
            model_name=None,
            latency_ms=latency_ms,
            sources=[],
        )

    prompt_template = MARKDOWN_PROMPT if artifact_type == "markdown" else HTML_PROMPT
    system_prompt = prompt_template.format(context=_format_context(chunks))
    messages = [*(history or []), {"role": "user", "content": instruction}]

    provider = get_model_provider(settings)
    model_name = {
        "anthropic": settings.anthropic_model,
        "ollama": settings.ollama_model,
        "groq": settings.groq_model,
    }[settings.model_provider]

    try:
        content = provider.generate(messages=messages, system_prompt=system_prompt, max_tokens=MAX_OUTPUT_TOKENS)
    except Exception:
        latency_ms = round((time.monotonic() - started) * 1000)
        logger.warning(
            "artifact_generated",
            outcome="provider_error",
            type=artifact_type,
            provider=settings.model_provider,
            model=model_name,
            latency_ms=latency_ms,
        )
        raise

    sources_section = format_sources_section(chunks)
    if artifact_type == "html":
        content = _inject_csp(content)
    else:
        content = f"{content.rstrip()}\n\n---\n{sources_section}"

    message_summary = (
        f"I've generated a {artifact_type.upper()} artifact: **{title}**. "
        f"See it in the Artifact Viewer.\n\n---\n{sources_section}"
    )

    latency_ms = round((time.monotonic() - started) * 1000)
    logger.info(
        "artifact_generated",
        outcome="success",
        type=artifact_type,
        provider=settings.model_provider,
        model=model_name,
        latency_ms=latency_ms,
        num_sources=len(chunks),
    )

    return ArtifactGenResult(
        content=content,
        message_summary=message_summary,
        type=artifact_type,
        title=title,
        provider_used=settings.model_provider,
        model_name=model_name,
        latency_ms=latency_ms,
        sources=chunks,
    )
