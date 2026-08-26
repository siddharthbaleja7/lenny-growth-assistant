# Intent router: greeting / answer_question / write_essay / generate_artifact.
# See architecture.md section 5 ("Agent routing").
#
# Routing approach — rule-based (keyword) classification, deliberately NOT an LLM call:
#   1. Latency: this must stay cheap even when MODEL_PROVIDER=ollama, where an extra model
#      round-trip just to classify intent would be a meaningful tax on every message.
#   2. Inspectable & attributable: a keyword match is deterministic and logged with the exact
#      phrase that triggered it, so a routing mistake during debugging is immediately visible
#      ("why did this get classified as write_essay?" -> "matched_keyword='turn this into an
#      essay'") instead of being buried inside an opaque model call.
#   3. Determinism: the same input always routes the same way regardless of which provider is
#      active, so provider-switching (Phase 3's other requirement) never silently changes
#      routing behavior.
#
# Trade-off, stated explicitly: this will misroute phrasing it doesn't recognize (e.g. "could
# you write something up for our newsletter based on this?" with no keyword match falls back to
# answer_question). Acceptable for this scope — see PRD assumptions — and easy to extend by
# adding phrases to the keyword lists below without touching the dispatch logic.

import re
from dataclasses import dataclass
from typing import Literal

Intent = Literal["greeting", "answer_question", "write_essay", "generate_artifact"]

# Greeting/small-talk — checked first, but gated on message length (see classify_intent): a
# short message containing one of these is almost certainly small talk ("hi", "thanks!", "what
# can you do?"), while a longer message that happens to contain "hi" or "hey" mid-sentence is
# almost certainly a real question, not small talk. Deliberately narrow and additive — this
# never overrides or loosens the "answer only from retrieved content" guarantee for anything
# that isn't small talk; it only gives small talk somewhere to go that isn't a failed retrieval.
_GREETING_KEYWORDS = [
    "hello",
    "hi",
    "hey",
    "howdy",
    "yo",
    "thanks",
    "thank you",
    "thx",
    "who are you",
    "what are you",
    "what can you do",
    "what do you do",
    "how does this work",
    "how are you",
    "how's it going",
    "how are you doing",
    "what's up",
    "sup",
]
_GREETING_MAX_WORDS = 8

# Word-boundary matching, not plain substring `in`: short greeting words are substrings of
# common English words ("hi" in "this"/"think"/"which", "yo" in "you", "hey" in "they") — a bare
# `in` check misrouted ordinary questions as greetings. The multi-word essay/artifact keywords
# below don't have this problem (they're specific enough not to collide), so only greeting
# matching needs the stricter word-boundary regex.
_GREETING_PATTERNS = [re.compile(rf"\b{re.escape(kw)}\b") for kw in _GREETING_KEYWORDS]

# Checked in this order — essay/artifact keywords are checked before falling through to the
# answer_question default, so a message matching neither list still gets a real, useful default.
_ESSAY_KEYWORDS = [
    "ship 30",
    "write an essay",
    "write this as an essay",
    "write it up as an essay",
    "turn this into an essay",
    "turn that into an essay",
    "blog post",
]

_ARTIFACT_KEYWORDS = [
    "artifact",
    "markdown doc",
    "markdown document",
    "html page",
    "html snippet",
    "one-pager",
    "one pager",
    "make a document",
    "create a document",
    "generate a doc",
    "turn this into a doc",
    "turn that into a doc",
]


@dataclass
class RoutingDecision:
    intent: Intent
    matched_keyword: str | None


def classify_intent(message: str) -> RoutingDecision:
    lowered = message.lower().strip()

    if len(lowered.split()) <= _GREETING_MAX_WORDS:
        for keyword, pattern in zip(_GREETING_KEYWORDS, _GREETING_PATTERNS):
            if pattern.search(lowered):
                return RoutingDecision(intent="greeting", matched_keyword=keyword)

    for keyword in _ESSAY_KEYWORDS:
        if keyword in lowered:
            return RoutingDecision(intent="write_essay", matched_keyword=keyword)

    for keyword in _ARTIFACT_KEYWORDS:
        if keyword in lowered:
            return RoutingDecision(intent="generate_artifact", matched_keyword=keyword)

    return RoutingDecision(intent="answer_question", matched_keyword=None)
