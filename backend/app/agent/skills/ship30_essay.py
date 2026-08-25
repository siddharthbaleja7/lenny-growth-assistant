# Ship 30 for 30 essay skill: turns grounded transcript knowledge into a ~1,250-word essay.
#
# Reuses retrieval.py's retrieve()/format_sources_section() from Phase 3 — no re-implementation
# of retrieval or citation logic. Only the generation prompt and essay-specific shaping live
# here.
#
# Principles below are extracted from Ship 30 for 30's own public writing guide and named
# individually (not folded into one prompt blob) so architecture.md can point to each one by
# name and trace it back to a specific instruction. Sources:
#   - "How to Write An Atomic Essay: A Beginner's Guide" (ship30for30.com) — the hook's 5-element
#     headline framework, the essay skeleton, and the skimmability rules.
#   - "How To Write A Punchy Personal Story" (ship30for30.com) — the ABCDE narrative arc (Action,
#     Background, Development, Climax, Ending; originally from Anne Lamott's Bird by Bird),
#     used here to shape narrative progression.
#
# Note on ASSIGNMENT_SOURCE.md's second linked resource, "Impeccable": on inspection it is a
# frontend/UI design-vocabulary tool for AI coding agents (impeccable.style), unrelated to essay
# writing. It is not used here — flagged rather than forced in. It's relevant to the
# frontend/artifact-viewer design work instead, in a later phase.

import time
from dataclasses import dataclass

from app.agent.providers import get_model_provider
from app.config import Settings, get_settings
from app.logging_config import get_logger
from app.services.retrieval import RetrievedChunk, build_retrieval_query, format_sources_section, retrieve

logger = get_logger(__name__)

TARGET_WORD_COUNT = 1250
# ~1,250 words is roughly 1,600-1,700 tokens on its own; Markdown formatting (headings, tables,
# bold, blockquotes) adds meaningful overhead on top of that. providers.py's default max_tokens
# (tuned for a Q&A answer) truncated essays before their Ending/takeaway section in testing —
# this must stay comfortably above the raw word-count-to-token estimate.
MAX_OUTPUT_TOKENS = 3000

# --- Named principle: the Hook -----------------------------------------------------------------
# NOTE: an earlier version of this principle asked for an "opening headline" and models rendered
# that as a long, multi-clause, ALL-CAPS H1 title — closer to a listicle headline than Ship
# 30/30's actual atomic-essay hook. Tightened to explicitly demand ONE short prose line instead.
HOOK_PRINCIPLE = """THE HOOK — your first line is the hook, not a title:
- Write ONE short, punchy opening line (under ~20 words) of ordinary prose — not a formatted \
title, not ALL CAPS, not a long multi-clause headline stacked with bold/italic.
- That single line must still imply all five of Ship 30/30's headline elements through what it \
says, not through an explicit list: who it's for, what it's about, how it should make the reader \
feel, the payoff, and enough scope that the reader commits to the next line.
- Do not render the hook as a Markdown heading (no leading `#`). It is the first sentence of the \
essay's body, nothing more."""

# --- Named principle: Structure & narrative progression -----------------------------------------
STRUCTURE_PRINCIPLE = """STRUCTURE & NARRATIVE PROGRESSION — this is narrative prose, not a \
wiki article or listicle:
- Do NOT structure the essay as a numbered sequence of sections (no "1. ...", "2. ..." section \
headers) and do NOT use Markdown tables anywhere — both read as a structured explainer, not an \
atomic essay, and are explicitly disallowed here regardless of how "organized" they'd make the \
content look.
- Write short, punchy paragraphs that build on each other in prose — momentum comes from how one \
paragraph sets up the next, not from headers dividing the essay into topics.
- Use the ABCDE arc to shape that momentum: Action (drop the reader into the moment, no \
throat-clearing), Background (why this matters, once you have their attention), Development \
(raise the stakes, build toward something), Climax (the turning point — the non-obvious \
insight), Ending (what it means, the lesson, resolved plainly).
- The essay should read as ONE throughline you could read aloud, not a list of disconnected \
observations under headings."""

# --- Named principle: Skimmability ---------------------------------------------------------------
# Reconciled with STRUCTURE_PRINCIPLE above: skimmability here comes from short paragraphs and
# selective bold, NOT from headers or tables — those two mechanisms were pulling the model toward
# a listicle/wiki structure even though "skimmable" only asked for readability, not that specific
# shape.
SKIMMABILITY_PRINCIPLE = """SKIMMABILITY — earned through short paragraphs and selective bold, \
never through headers or tables:
- Keep paragraphs short (2-4 sentences) — a skimmer should get the throughline from paragraph \
starts alone, without needing headers to navigate.
- Bold ONE key phrase per paragraph at most, never the whole paragraph — it should mark the one \
thing a skimmer catches even reading nothing else.
- At most one bulleted list in the entire essay, and only if the content is a genuine enumerable \
list (e.g., three concrete steps) — never use a list or table to organize the essay's own \
sections.
- Section headers are optional and should be used sparingly if at all (at most one, e.g. to mark \
the turn into the takeaway) — do not header every paragraph's topic."""

# --- Named principle: The takeaway ----------------------------------------------------------------
TAKEAWAY_PRINCIPLE = """THE TAKEAWAY — end with the Ending step of the ABCDE arc made explicit:
- State one specific, actionable thing the reader should do or think differently as a result of \
this essay — not a vague "food for thought" close.
- The takeaway must follow from what was actually argued in the essay, not be a generic \
platitude bolted onto the end.
- Deliver it in prose, as the essay's final paragraph — not as a labeled "Takeaway:" section or \
heading."""

# --- Named principle: Grounding (non-negotiable, overrides style choices where they conflict) ---
# NOTE: an earlier version required the full (Guest Name, "Episode Title") parenthetical after
# EVERY claim. On a single-episode context this produced the same ~15-word parenthetical
# repeated verbatim 13 times — technically cited, but unreadable and not how real writing
# attributes a source it already introduced. Tightened to a first-mention-full / after-that-short
# rule, matching how the ABCDE/narrative-prose principles above already expect the essay to read.
GROUNDING_PRINCIPLE = """GROUNDING (non-negotiable — overrides the style principles above where \
they conflict):
- Every substantive claim must be traceable to the CONTEXT below. Do not introduce outside \
knowledge or invented anecdotes, even to make the story flow better.
- The FIRST time you cite a given source, use the full form: (Guest Name, "Episode Title"), using \
the EXACT guest name and episode title from that claim's "[Source: Guest Name, "Episode Title"]" \
tag in CONTEXT.
- EVERY SUBSEQUENT claim from that SAME source should use a short natural-language attribution \
instead of repeating the full parenthetical — e.g. "Dan explains...", "he argues...", "as she \
puts it later...", or simply "Dan's point here is...". Vary the phrasing; do not reuse the same \
attributive phrase every time either. Only repeat the full (Guest Name, "Episode Title") form \
again if you switch to citing a DIFFERENT source, or after several paragraphs have passed since \
the last mention and the reader would benefit from being reminded who's speaking.
- Never write a generic placeholder like "(source)" or "(citation needed)" — always use the real \
name and title from the CONTEXT tag. If you are unsure which CONTEXT block a claim came from, \
re-read CONTEXT rather than guess or omit the citation.
- CONTEXT blocks are transcript excerpts and may contain BOTH the guest's turns and the podcast \
host's turns (e.g. lines starting "Lenny:"), since chunking preserves the natural back-and-forth. \
Attribute every claim to the GUEST named in that block's "[Source: Guest Name, ...]" tag ONLY — \
never name the host as the source of a claim, even when the CONTEXT text shows the host's own \
turn making that exact point. If an idea worth using appears only in a host turn (a question or \
framing observation), either find the guest's own elaboration of it elsewhere in CONTEXT and cite \
that instead, or leave that specific idea out — do not cite the host, and do not misattribute the \
host's words to the guest either.
- If the CONTEXT doesn't support a strong enough essay on the requested topic, say so explicitly \
instead of inventing supporting material."""

SYSTEM_PROMPT_TEMPLATE = """You are writing a Ship 30 for 30-style atomic essay for The Lenny \
Growth Assistant, grounded strictly in Lenny's Podcast transcripts provided as CONTEXT below.

Target length: approximately {target_words} words. Format the essay as Markdown.

{hook}

{structure}

{skimmability}

{takeaway}

{grounding}

CONTEXT:
{context}
"""


@dataclass
class EssayResult:
    content: str
    provider_used: str | None
    model_name: str | None
    latency_ms: int
    word_count: int
    sources: list[RetrievedChunk]


def _format_context(chunks: list[RetrievedChunk]) -> str:
    blocks = []
    for c in chunks:
        guest = c.guest_name or "Unknown guest"
        blocks.append(f'[Source: {guest}, "{c.episode_title}"]\n{c.content}')
    return "\n\n---\n\n".join(blocks)


def generate_essay(topic: str, history: list[dict] | None = None, settings: Settings | None = None) -> EssayResult:
    settings = settings or get_settings()
    started = time.monotonic()

    # Wider net than plain Q&A (top_k * 2): sustaining ~1,250 words of grounded narrative needs
    # more source material than a single direct-answer chunk set would provide.
    retrieval_query = build_retrieval_query(topic, history)
    chunks = retrieve(retrieval_query, top_k=settings.retrieval_top_k * 2, min_score=settings.retrieval_min_score)

    if not chunks:
        latency_ms = round((time.monotonic() - started) * 1000)
        logger.info("essay_generated", outcome="no_grounding", latency_ms=latency_ms, num_sources=0)
        return EssayResult(
            content=(
                "I don't have enough information in Lenny's Podcast transcripts to write a "
                "grounded essay on that topic."
            ),
            provider_used=None,
            model_name=None,
            latency_ms=latency_ms,
            word_count=0,
            sources=[],
        )

    system_prompt = SYSTEM_PROMPT_TEMPLATE.format(
        target_words=TARGET_WORD_COUNT,
        hook=HOOK_PRINCIPLE,
        structure=STRUCTURE_PRINCIPLE,
        skimmability=SKIMMABILITY_PRINCIPLE,
        takeaway=TAKEAWAY_PRINCIPLE,
        grounding=GROUNDING_PRINCIPLE,
        context=_format_context(chunks),
    )
    messages = [*(history or []), {"role": "user", "content": f"Write the essay. Topic: {topic}"}]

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
            "essay_generated",
            outcome="provider_error",
            provider=settings.model_provider,
            model=model_name,
            latency_ms=latency_ms,
        )
        raise

    word_count = len(content.split())
    content = f"{content.rstrip()}\n\n---\n{format_sources_section(chunks)}"

    latency_ms = round((time.monotonic() - started) * 1000)
    logger.info(
        "essay_generated",
        outcome="success",
        provider=settings.model_provider,
        model=model_name,
        latency_ms=latency_ms,
        num_sources=len(chunks),
        word_count=word_count,
    )

    return EssayResult(
        content=content,
        provider_used=settings.model_provider,
        model_name=model_name,
        latency_ms=latency_ms,
        word_count=word_count,
        sources=chunks,
    )
