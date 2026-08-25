# Phase 5 — real bug: follow-up requests silently lost all grounding

**Date:** 2026-08-25/26. **Context:** building the frontend + wiring `generate_artifact` into
the UI, then verifying the full round trip in an actual headless browser (Playwright), not just
by reading the code.

## What I was doing

Backend `generate_artifact` skill was already built and unit-tested. Task was to build the React
frontend (two-pane chat + Artifact Viewer) and verify a full round trip: ask a question → cited
answer → request an artifact → see it rendered — end to end, in a real browser.

## The test that found the bug

Playwright script asked a grounded question first (succeeded, cited answer rendered correctly),
then sent a natural follow-up:

```js
await page.locator("#composer-input").fill("Make an HTML one-pager on marketplace growth models");
await page.locator('button[aria-label="Send message"]').click();
await page.waitForSelector('section[aria-label="Artifact viewer"] iframe', { timeout: 60000 });
```

This timed out. No artifact viewer ever appeared.

## Diagnosis — read the backend logs, didn't guess

```
{"session_id": "...", "intent": "generate_artifact", "matched_keyword": "one-pager", "event": "intent_classified", ...}
{"outcome": "empty", "query_preview": "Make an HTML one-pager summarizing this", "top_k": 2, "min_score": 0.35, "num_candidates": 2, "num_results": 0, "top_score": null, "latency_ms": 18, "event": "retrieval_completed", ...}
{"outcome": "no_grounding", "type": "html", "latency_ms": 18, "event": "artifact_generated", ...}
```

Intent routing worked correctly (`generate_artifact`, matched on `"one-pager"`). Retrieval
returned **zero results** in 18ms. That's not a timeout or a crash — it's `retrieve()` doing
exactly what it's designed to do (return nothing below the similarity threshold) on a query that
genuinely has no topical content of its own: *"Make an HTML one-pager summarizing this"* — the
word "this" refers to the prior turn's topic, but nothing in `retrieve()` ever looked at the
prior turn. It only ever embedded the current message.

## Root cause

`qa.py`, `ship30_essay.py`, and `artifact_gen.py` all called `retrieve(current_message, ...)` —
history was passed into the *model's* message list for conversational continuity, but never used
to build the *retrieval* query. Any follow-up phrased as a reference to prior context, without
restating the topic, would score near-zero similarity against the transcript corpus and correctly
(from `retrieve()`'s own narrow point of view) return nothing — silently downgrading a perfectly
answerable follow-up into a false "not enough information."

## Fix

Added `build_retrieval_query()` to `retrieval.py`:

```python
def build_retrieval_query(message: str, history: list[dict] | None) -> str:
    if not history:
        return message
    prior_user_turns = [h["content"] for h in history if h.get("role") == "user"]
    if not prior_user_turns:
        return message
    return f"{prior_user_turns[-1]}\n\n{message}"
```

Wired into all three call sites (`qa.py`, `ship30_essay.py`, `artifact_gen.py`) — each now
builds its retrieval query as `build_retrieval_query(current_message, history)` instead of
embedding `current_message` alone.

## Re-verification (not just "should work now")

Re-ran the same Playwright flow after the fix. Backend log for the identical follow-up:

```
{"outcome": "grounded", "query_preview": "How should I think about building a growth model for a marketplace business?\n\nMake an HTML one-pager...", "top_k": 4, "num_results": 4, "top_score": 0.6009, ...}
```

Query now correctly carries the prior turn's topic; retrieval succeeds; the artifact generated
and rendered in the sandboxed iframe as expected. Added a permanent regression test:

```python
def test_build_retrieval_query_prepends_last_user_turn_for_followups():
    history = [
        {"role": "user", "content": "How should I think about marketplace growth models?"},
        {"role": "assistant", "content": "Here's a grounded answer..."},
    ]
    query = build_retrieval_query("turn this into an essay", history)
    assert "How should I think about marketplace growth models?" in query
    assert "turn this into an essay" in query
```

## Why this mattered

This directly broke PRD.md Flow C's acceptance criterion — "a follow-up that depends on an
unresolved pronoun/reference from the previous turn is answered correctly" — in exactly the way
a real user would trigger it. It was found only because the verification step actually drove a
browser through the real conversational flow instead of testing each skill with a
topic-complete, self-contained prompt (which is what every prior manual test had used, so the
bug never surfaced until a genuinely natural phrasing was tried).
