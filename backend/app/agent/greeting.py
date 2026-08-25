# Greeting/small-talk reply: no retrieval, no model provider call, no citation requirement.
# See router.py for how "greeting" is classified — this module only handles the response once
# that classification has already been made.
#
# Deliberately skips retrieval and the model entirely: a "hello" or "thanks" has no question to
# ground, so routing it through the Q&A path would either waste a model call or risk the model
# inventing content to fill a system prompt built for answering questions. This keeps the
# anti-hallucination guarantee simple to reason about — only answer_question, write_essay, and
# generate_artifact ever touch retrieval or a model provider; greeting never does, by construction
# rather than by convention.

from dataclasses import dataclass, field

GREETING_REPLY = (
    "Hey! I'm the Lenny Growth Assistant. Ask me a product or growth question and I'll answer "
    "it strictly from Lenny's Podcast transcripts, with citations — and if the transcripts don't "
    "cover it, I'll say so instead of guessing. I can also turn a grounded answer into a Ship "
    "30/30-style essay, or generate a Markdown/HTML artifact you can view alongside the chat — "
    "just ask."
)


@dataclass
class GreetingResult:
    content: str = GREETING_REPLY
    provider_used: str | None = None
    model_name: str | None = None
    latency_ms: int = 0
    sources: list = field(default_factory=list)


def greeting_reply() -> GreetingResult:
    return GreetingResult()
