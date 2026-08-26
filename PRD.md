# PRD — The Lenny Growth Assistant

## 1. Primary user and job-to-be-done

**Primary user:** A product manager or growth practitioner (internal team member) who wants a fast, trustworthy answer to a PM/growth question, backed by real expert opinion, without listening to hours of podcast audio or trusting an LLM's ungrounded guess.

**Job-to-be-done:** "When I have a product or growth question (e.g. 'how should we think about activation metrics for a marketplace?'), I want to ask a system that has actually ingested Lenny's Podcast and get back an answer with the specific episode/guest it came from, so I can trust it enough to act on it or cite it in a doc — and if I like the answer, turn it into a shareable essay or artifact without re-typing it."

**Pain removed:**
- Manually searching/skimming podcast transcripts for a relevant answer.
- Generic LLM answers that sound plausible but aren't attributable to any source (hallucination risk in a professional context).
- The gap between "I got a good answer in chat" and "I have a polished, shareable document" — today that's a manual copy/reformat step.

## 2. Success metrics

**Product metric:** ≥80% of test queries drawn from topics actually covered in the transcript corpus return an answer with at least one correctly attributed source citation (measured against a hand-labeled eval set of ~20 questions during development, reported in README).

**Operational metric:** A fresh evaluator can go from `git clone` to a working chat response (cloud model) and a working Ollama response (local model) in ≤10 minutes following only the README, on a machine with Docker and Ollama pre-installed. This is measured directly during our own pre-submission dry run.

## 3. Assumptions (explicit, because the brief is ambiguous)

1. **"Internal assistant"** — this is a single-tenant tool for an internal team, not a multi-tenant SaaS product. No auth/login system is required; sessions are anonymous, identified only by a client-held UUID.
2. **"User metadata"** (brief §3.1) means minimal client-side metadata (a display name or client-generated identifier), not a full user/auth system — we don't build accounts, passwords, or SSO.
3. **Corpus scope** — we use the `ChatPRD/lennys-podcast-transcripts` GitHub corpus (269 episodes) as the full knowledge base. We assume this corpus is representative enough of "Lenny's Podcast" for evaluation purposes and don't attempt to scrape additional episodes or the newsletter separately.
4. **"Refreshed"** (ingestion requirement) means we build a re-runnable ingestion script, not a live/scheduled refresh pipeline — there's no cron job or webhook watching for new episodes. Manual re-run is sufficient for an internal tool at this scale.
5. **Cloud provider** — we implement Anthropic as the cloud provider (not OpenAI), matching the assignment's named example and the intended production/eval path. **Correction to an earlier draft of this assumption:** the agent layer is *not* built on the literal `claude-agent-sdk` package — see architecture.md §1 for the full reasoning (that package's tool-calling loop is designed for an autonomous coding/computer-use agent, a different problem shape than this project's retrieve-then-generate RAG flow; the plain `anthropic` Python SDK's Messages API is used instead, wrapped in our own `ModelProvider` interface). This is a deliberate scope interpretation, not a silent substitution, and it is a genuine deviation from the assignment's literal "Anthropic Claude Agent SDK" wording — named here rather than glossed over. One additional benefit of *not* coupling to the Agent SDK's Anthropic-specific tool-use format: the same `ModelProvider` interface cleanly abstracts over Ollama and Groq too, which the required model-toggle (§3.2) depends on — an Agent-SDK-native implementation would likely have needed a separate, non-trivial adapter layer for the two non-Anthropic providers rather than a shared interface. Separately, a `GroqProvider` was added as a temporary interim dev/testing option (free-tier, OpenAI-compatible API) because no Anthropic API key was available during development (funding constraint) and the Anthropic path couldn't be exercised live end-to-end — `AnthropicProvider` is implemented and unit-tested (missing-key path, dispatch), but has not been verified with a real API key before this submission. This is a development convenience and an honest limitation, not a scope decision — it does not replace Anthropic as the intended cloud provider, is not part of the fixed provider set in PROJECT_BRIEF.md, and would be revisited once an Anthropic key is available. Adding a second *permanent* cloud provider remains out of scope (see Scope).
6. **Local model choice** — `llama3.2:3b` via Ollama. Originally planned as `llama3.1:8b` per the assumption that a modern laptop has 16GB+ RAM; measured directly on the actual 8GB RAM dev machine, 8b caused severe memory pressure alongside Docker Desktop (60-90+ second responses from swapping, not a code defect — see the risk table below). A 7B-class fallback (`qwen2.5:7b`, our originally-planned contingency) would remain in the same danger zone on 8GB, so we switched to a 3B-class model instead. Documented with the full trade-off in README.md's "Local model setup" section and the risk table below.
7. **"Deployed locally"** — deployment topology means Docker Compose running on the evaluator's own machine, not a hosted cloud deployment (no AWS/GCP account assumed available to the evaluator).
8. **Single conversation thread per session** — a session is a single linear chat thread (no branching/forking of conversations), matching the brief's "start a new chat" / "maintain independent context" language.
9. **Artifact scope** — "artifacts" means Markdown documents and self-contained HTML/CSS snippets (no JS execution requiring network access, no arbitrary file uploads). This is a security-driven scope cut, detailed in Risks below.
10. **No authentication on API endpoints** — since this is an internal-tool take-home evaluated locally, we don't build API key/JWT auth on our own FastAPI endpoints. This is called out explicitly as an out-of-scope item and named as a risk if this were to go to real production.

## 4. Scope

### In scope
- RAG-grounded Q&A over the transcript corpus with citations.
- Follow-up questions within a session (multi-turn context).
- Explicit "not enough information" response when the corpus doesn't support an answer.
- Ship 30 for 30–style essay generation as a dedicated skill, grounded in the same corpus.
- Markdown/HTML artifact generation + sandboxed in-app rendering.
- Model toggle: Anthropic (cloud) ↔ Ollama (local), configured via env var, visible in the UI.
- Session persistence (Postgres): messages, sources cited, artifacts, resumable via session id.
- Docker Compose one-command startup (Postgres + backend + frontend; Ollama runs on host, documented separately since it needs GPU/Metal access most Docker setups don't cleanly virtualize).
- Structured logging for model calls, retrieval, and artifact rendering failures.
- Automated tests for API, retrieval, routing, persistence; manual UI test plan.

### Explicitly out of scope (and why)
- **User accounts / auth / multi-tenancy** — not implied by "internal assistant" for a take-home; adds significant complexity with no eval payoff. *(Risk called out for production use.)*
- **Live/scheduled transcript refresh (cron, webhooks)** — the corpus is static for the duration of this evaluation; a re-runnable script is sufficient and simpler to verify.
- **Second cloud provider (OpenAI)** — the Agent SDK choice already fixes us to Anthropic's tool-use format; supporting a second cloud vendor doubles integration surface for no eval benefit, since the brief only requires "at least one."
- **Arbitrary JS execution in HTML artifacts** — sandboxed to `allow-scripts` with no network egress and no `allow-same-origin`; we do not support artifacts that call external APIs or persist data, since that reopens the exact untrusted-content risk the brief asks us to mitigate.
- **Fine-tuning or model training** — out of scope; we use off-the-shelf embeddings and LLMs only.
- **Horizontal scaling / production deployment (k8s, autoscaling, CDN)** — this is a local evaluation deliverable, not a production rollout; deployment topology section in architecture.md documents what a real rollout would need instead of building it.
- **Voice/audio input, transcript upload UI** — corpus is fixed via the fetch script; we don't build a self-serve ingestion UI for new documents.

## 5. Core user flows

### Flow A — New chat
1. User opens the app with no existing session (or clicks "New chat").
2. Frontend requests a new session id from the backend; backend creates a `sessions` row, returns UUID.
3. Frontend stores the session id client-side (localStorage) and shows an empty chat state.

**Acceptance criteria:**
- A fresh page load with no stored session id creates exactly one new session server-side.
- Reloading the page with a stored session id resumes the same session's message history, **and its Artifact Viewer state** if that session had produced an essay/artifact — `GET /sessions/{id}` returns each message's `artifact_id` (added in Phase 6; previously this linkage didn't exist, so resuming a session showed the chat transcript but silently dropped its artifact — found and fixed, verified via Playwright: switch sessions, switch back, hard reload — artifact restores in all three cases).
- Session creation completes in <500ms locally (excluding cold Docker start).

### Flow B — Ask a question
1. User types a product/growth question and submits.
2. Backend embeds the query, retrieves top-k relevant transcript chunks from pgvector, constructs a grounded prompt, calls the active model provider.
3. Backend returns a single synchronous JSON response (not a token stream — see Scope note below) with a guaranteed, server-built footnote-style **Sources:** section (episode + guest), appended regardless of whether the model's own prose included inline citations.
4. Message, sources, and provider used are persisted to Postgres.

**Acceptance criteria:**
- Every answer that draws on retrieved content includes ≥1 attributed source (episode title + guest name at minimum) — guaranteed server-side, not dependent on the model choosing to comply. This was tightened after direct observation: the local model (`llama3.2:3b`) initially produced zero inline citations despite an explicit prompt instruction to include them; the fix moved citation guarantee out of the model's hands entirely (`format_sources_section()` appends real citations built from retrieval results, unconditionally).
- If retrieval returns no chunks above a relevance threshold, the system responds with an explicit "I don't have enough information in the transcripts to answer that" message rather than an ungrounded guess — and does so **without ever calling the model provider** (verified by an automated test asserting the provider factory is never invoked on this path), so there's no chance of the model overriding the "no grounding" signal.
- **Scope note (deviation from the original plan):** responses are not streamed. The original Flow B called for token-by-token streaming with a &lt;3s time-to-first-token target; this was cut early (Phase 3) to ship grounding/citation correctness first. Perceived latency is mitigated with a "thinking" indicator instead of a token stream — see design.md §3. Streaming is a documented gap for a future phase, not a silent omission.

### Flow C — Follow-up question
1. User asks a follow-up referencing prior context ("what about for B2B?").
2. Backend includes prior turns (or a summarized window) in the prompt context, re-retrieves as needed.
3. Answer maintains continuity with the earlier answer and still cites sources for any new claims.

**Acceptance criteria:**
- A follow-up that depends on an unresolved pronoun/reference from the previous turn is answered correctly in at least the manual test plan's example cases.
- Session context does not leak across different session ids (verified by an automated test).
- **Bug found and fixed during Phase 5 testing:** retrieval originally embedded only the current message to search the transcript corpus. A real follow-up like "make an HTML one-pager summarizing this" carries no topical content of its own — it scored zero relevant chunks and silently fell through to "not enough information," even though the prior turn made the request perfectly answerable. Fixed with `build_retrieval_query()`, which prepends the most recent prior user turn to the embedding query when history exists. Covered by an automated test (`test_build_retrieval_query_prepends_last_user_turn_for_followups`) and re-verified live via Playwright.

### Flow D — Request an essay (Ship 30 for 30 skill)
1. User asks the assistant to turn the current answer/topic into an essay.
2. A dedicated skill is invoked (not a generic prompt): it pulls the relevant grounded content, applies the Ship 30 for 30 structural rules (hook, narrative progression, skimmable formatting, concrete takeaway), and produces ~1,250 words.
3. Output is rendered as a Markdown artifact in the Artifact Viewer.

**Acceptance criteria:**
- Word count lands within roughly 1,100–1,400 words on a capable model; measured in practice this varies more with the active provider/model than expected — `openai/gpt-oss-120b` (via Groq) landed at 1,029-1,387 words across runs, while `llama3.2:3b` (the mandatory local demo model) landed at 588 words on one run, undershooting the target. This is a real, observed local-model-quality gap (see the risk table), not a bug in the skill itself — the prompt asks for ~1,250 words regardless of provider.
- Output reads as narrative prose with a single-line hook (not a formatted title) and a prose takeaway paragraph (not a labeled section) — headers, numbered sections, and Markdown tables are explicitly disallowed in the prompt. An earlier prompt version allowed all of these implicitly and produced a numbered wiki-style explainer with three tables instead of an atomic essay; tightened after direct inspection of the output (see architecture.md §5a's revision note).
- Every substantive claim in the essay is traceable to a retrieved transcript chunk and cited with the real guest/episode name — an earlier prompt version asked for grounding without specifying a citation format and the model wrote literal `(source)` placeholders instead of real citations; fixed by specifying the exact citation format and pointing at the `[Source: ...]` tags already present in the retrieved context.

### Flow E — Request an artifact (Markdown/HTML)
1. User asks for a document/snippet ("write this up as a one-pager," "make an HTML summary card").
2. Backend generates the requested artifact type, stores it in the `artifacts` table linked to the session/message.
3. Frontend renders it in the Artifact Viewer pane — Markdown via sanitized renderer, HTML via sandboxed iframe.

**Acceptance criteria:**
- HTML artifacts execute in an iframe with `sandbox="allow-scripts"` only (no `allow-same-origin`), and cannot make network requests (verified manually with a test artifact attempting a fetch).
- Markdown artifacts never render via raw HTML injection; any embedded HTML in Markdown is stripped by the sanitizer.
- Artifacts are retrievable again after a page reload (persisted, not just in-memory).

### Flow F — Switch model provider
1. Evaluator sets `MODEL_PROVIDER=anthropic`, `MODEL_PROVIDER=ollama`, or (temporary interim dev option — see assumption #5) `MODEL_PROVIDER=groq` in `.env` and restarts the backend container.
2. Backend's `ModelProvider` factory selects the corresponding implementation with no code changes.
3. Active provider is visibly displayed in the UI.

**Acceptance criteria:**
- Switching the env var and restarting the backend changes which provider answers, with no code edits required.
- If Ollama is unreachable (not running, model not pulled), the backend returns a clear structured error rather than hanging indefinitely or crashing — with a documented fallback behavior (see architecture.md). **Verified live, not just unit-tested**, in Phase 6: killed Ollama's actual OS process mid-session (had to kill both the app's supervisor process and the server process — the supervisor respawns a killed server process in ~2s, which initially made the down-state impossible to observe; documented so this isn't rediscovered later), confirmed a visible readable error banner (not a stuck spinner, not a raw traceback) and a composer that re-enables itself, then restarted Ollama and confirmed the same session recovers without a reload.
- The currently active provider name/model is visible somewhere in the UI at all times.

## 6. Risks and trade-offs (with mitigations)

| Risk | Concern | Mitigation |
|---|---|---|
| **Hallucination** | Model answers confidently without transcript support, or misattributes a claim to the wrong episode. | Retrieval-grounded prompting with an explicit system instruction to answer only from provided chunks; a relevance-threshold check that triggers an explicit "not enough information" response when top-k similarity is too low; citations shown so the user can verify against the source. |
| **Latency** | Local model (Ollama, CPU/Metal-bound) may be slow enough to feel broken; cloud model has network + rate-limit variance. Measured on the actual dev machine: `llama3.2:3b` responses ranged ~30-90s+ depending on system load. | Response streaming was scoped out (see Flow B) in favor of shipping grounding/citation correctness first — mitigated instead with a visible "thinking" indicator so the UI never looks stuck, plus a documented per-provider latency range in README so evaluators calibrate expectations; add a request timeout with a clear error rather than an indefinite spinner (verified live in Phase 6 — see Flow F). |
| **Cost** | Cloud provider (Anthropic) calls cost money per token; uncontrolled retries or large context windows could run up cost during evaluation/demo. | Cap retrieved context to a fixed top-k chunk budget; no automatic retries on transient failures (surface the error instead); local model is the default for the mandatory demo per the brief, cloud is opt-in via env var. |
| **Local-model quality vs. cloud** | The local model produces weaker grounding/formatting than Claude, especially for the Ship 30/30 skill's structural requirements. This was measured directly: `llama3.1:8b` was the original choice, but on the 8GB RAM dev machine it hit severe memory pressure (Docker Desktop + the model's ~5.7GB footprint left almost no headroom), producing 60-90+ second responses — not a code defect, a hardware ceiling. Switched to `llama3.2:3b` (~2GB) for usable local-demo latency. The smaller model is expected to show weaker citation/formatting precision than 8b would have, and possibly less reliable adherence to the "say so explicitly when the knowledge base doesn't support an answer" instruction (smaller models are generally less reliable at following negative/abstention instructions under prompt pressure) — this is a further, distinct trade-off layered on top of the already-expected local-vs-cloud gap. | Document both trade-offs explicitly in the PRD/README/demo video, including the concrete RAM constraint that drove the model-size decision; keep the grounding prompt structure identical across providers so quality differences are attributable to the model, not the pipeline; treat cloud as the quality baseline and local as the "runs anywhere, no API key" baseline; spot-check the abstention behavior specifically during manual testing rather than assuming it transfers from the 8b behavior. |
| **Data leakage** | Session content, transcript excerpts, or generated artifacts could be logged or exposed in ways that leak beyond the intended session. | Sessions scoped strictly by UUID with no cross-session query paths; structured logs redact message bodies by default (log metadata — provider, latency, chunk count — not raw user content) at anything above debug level; `.env` and transcripts corpus are gitignored where license terms require it. |
| **Unsafe artifact rendering** | Generated HTML is untrusted content; naive rendering (e.g. `dangerouslySetInnerHTML`, same-origin iframe) could execute arbitrary scripts against the app's origin, exfiltrate data, or make network calls. | HTML renders only inside a sandboxed iframe (`sandbox="allow-scripts"`, no `allow-same-origin`), with a strict CSP inside the iframe blocking network egress; Markdown renders through a sanitizing renderer that strips embedded HTML/scripts. Documented explicitly in architecture.md's Security section. |
| **No auth on internal API** | Anyone with network access to the backend can read/write any session by guessing/enumerating UUIDs. | Acceptable for a local, single-evaluator take-home; called out explicitly as a production gap in README/architecture.md rather than silently ignored. |
| **Operational failure (DB down, model provider down, ingestion cache lost)** | A dependency going down mid-session (Postgres, Ollama) or an infra gap (no persistent model cache) could produce a stuck UI, a raw traceback, or silent data loss. | Every DB and provider failure path is caught and translated into a structured error (`DB_UNAVAILABLE`, `PROVIDER_UNAVAILABLE`, `MODEL_TIMEOUT`, etc., §6 of architecture.md) with a matching structured log at the failure point. Verified live in Phase 6, not just unit-tested: killed Postgres mid-session — visible error banner, composer re-enabled, and full session history + new messages worked once Postgres came back (survived a hard reload, proving persistence rather than client memory); killed Ollama mid-session — same graceful-error/recovery pattern (see Flow F). Separately, a persistent `hf_cache` Docker volume was added after a container recreation lost the cached embedding model and a subsequent re-download hit a transient DNS failure — see architecture.md §8. |

## 7. Implementation plan

Built in ordered phases, each ending with the evaluator (not just the coding agent) independently running and verifying the result before moving on — not a big-bang build. Actual sequence:

1. **Discovery & design** — this PRD, architecture.md, and design.md, written and reviewed *before* any application code, to catch wrong assumptions (e.g. a missing `GET /sessions` endpoint design.md's UI depended on) while they were free to fix.
2. **Scaffold & infra** — FastAPI/React/Docker Compose skeleton, Postgres + pgvector, Alembic migrations, `/health`. Verified via a live `docker compose up` + `curl`, not just "the code compiles."
3. **Ingestion & retrieval** — chunking, local embeddings, pgvector search. Verified by reading actual retrieved chunk text against real questions, not just trusting relevance scores.
4. **Agent layer** — provider abstraction (Anthropic/Ollama/Groq), intent routing, grounded Q&A with server-guaranteed citations. Verified with real curl round trips on each provider.
5. **Ship 30/30 skill** — writing-principle-encoded essay generation. Iterated after direct inspection caught the model defaulting to a table-heavy explainer instead of narrative prose, and a citation-attribution error (misattributing a guest's point to the host) — both fixed and re-verified against the actual generated text.
6. **Frontend & artifact viewer** — two-pane UI, sandboxed HTML rendering. Verified with a real Playwright browser session, including an active attempt to break the artifact sandbox.
7. **Tests & resilience** — automated suite plus live fault injection: Ollama and Postgres were actually killed mid-conversation (not simulated) to confirm graceful degradation and recovery.
8. **Documentation, secrets audit, and handoff** — docs corrected to match what was actually built (including every deviation above), full-repo and git-history secret scan, and a genuine fresh-clone dry run in an isolated directory following only the README — which itself caught and fixed a real onboarding bug (`.env.example` defaulted to a provider requiring a key nobody had, ahead of the zero-config Ollama path the demo is required to use).

Two recurring themes worth naming explicitly, since they shaped how this was built more than any single decision: **every "done" claim was independently re-verified** (live curl/UI/browser checks, not just reading the coding agent's summary), and **bugs found late were fixed at the root cause** rather than patched around — e.g. the retrieval-context fix for follow-up questions was revisited a second time after live testing showed the first fix regressed on multi-turn conversations with an interposed off-topic or greeting message, rather than shipping the narrower fix that had merely stopped failing the original test case.
