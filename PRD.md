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
5. **Cloud provider** — we implement Anthropic as the cloud provider (not OpenAI), since the agent layer itself is already built on the Anthropic Claude Agent SDK; this is the intended production/eval path and what the assignment's Agent SDK requirement points to. Separately, a `GroqProvider` was added as a temporary interim dev/testing option (free-tier, OpenAI-compatible API) because no Anthropic API key was available during development (funding constraint) and the Anthropic path couldn't be exercised live. This is a development convenience only, not a scope decision — it does not replace Anthropic as the intended cloud provider, is not part of the fixed provider set in PROJECT_BRIEF.md, and will be revisited (i.e. dropped or kept only as a documented extra option) once an Anthropic key is available, before final submission. Adding a second *permanent* cloud provider remains out of scope (see Scope).
6. **Local model choice** — `llama3.1:8b` via Ollama, chosen for balance of quality and reasonable runtime on a modern laptop (16GB+ RAM); we document a `qwen2.5:7b` fallback if 8b proves too slow, decided and recorded in README once measured.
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
- Reloading the page with a stored session id resumes the same session's message history.
- Session creation completes in <500ms locally (excluding cold Docker start).

### Flow B — Ask a question
1. User types a product/growth question and submits.
2. Backend embeds the query, retrieves top-k relevant transcript chunks from pgvector, constructs a grounded prompt, calls the active model provider.
3. Response streams to the frontend with inline/footnote-style source citations (episode + guest + rough location).
4. Message, sources, and provider used are persisted to Postgres.

**Acceptance criteria:**
- Every answer that draws on retrieved content includes ≥1 attributed source (episode title + guest name at minimum).
- If retrieval returns no chunks above a relevance threshold, the system responds with an explicit "I don't have enough information in the transcripts to answer that" message rather than an ungrounded guess.
- Response streaming begins within 3s under normal local conditions (cloud provider) — see latency risk below for local-model expectations.

### Flow C — Follow-up question
1. User asks a follow-up referencing prior context ("what about for B2B?").
2. Backend includes prior turns (or a summarized window) in the prompt context, re-retrieves as needed.
3. Answer maintains continuity with the earlier answer and still cites sources for any new claims.

**Acceptance criteria:**
- A follow-up that depends on an unresolved pronoun/reference from the previous turn is answered correctly in at least the manual test plan's example cases.
- Session context does not leak across different session ids (verified by an automated test).

### Flow D — Request an essay (Ship 30 for 30 skill)
1. User asks the assistant to turn the current answer/topic into an essay.
2. A dedicated skill is invoked (not a generic prompt): it pulls the relevant grounded content, applies the Ship 30 for 30 structural rules (hook, narrative progression, skimmable formatting, concrete takeaway), and produces ~1,250 words.
3. Output is rendered as a Markdown artifact in the Artifact Viewer.

**Acceptance criteria:**
- Word count lands within roughly 1,100–1,400 words.
- Output includes a hook opening, headings/bullets/bold, and one specific named takeaway.
- Every substantive claim in the essay is traceable to a retrieved transcript chunk (spot-checked manually).

### Flow E — Request an artifact (Markdown/HTML)
1. User asks for a document/snippet ("write this up as a one-pager," "make an HTML summary card").
2. Backend generates the requested artifact type, stores it in the `artifacts` table linked to the session/message.
3. Frontend renders it in the Artifact Viewer pane — Markdown via sanitized renderer, HTML via sandboxed iframe.

**Acceptance criteria:**
- HTML artifacts execute in an iframe with `sandbox="allow-scripts"` only (no `allow-same-origin`), and cannot make network requests (verified manually with a test artifact attempting a fetch).
- Markdown artifacts never render via raw HTML injection; any embedded HTML in Markdown is stripped by the sanitizer.
- Artifacts are retrievable again after a page reload (persisted, not just in-memory).

### Flow F — Switch model provider
1. Evaluator sets `MODEL_PROVIDER=anthropic` or `MODEL_PROVIDER=ollama` in `.env` (or toggles in UI if exposed) and restarts/reconnects.
2. Backend's `ModelProvider` factory selects the corresponding implementation with no code changes.
3. Active provider is visibly displayed in the UI.

**Acceptance criteria:**
- Switching the env var and restarting the backend changes which provider answers, with no code edits required.
- If Ollama is unreachable (not running, model not pulled), the backend returns a clear structured error rather than hanging indefinitely or crashing — with a documented fallback behavior (see architecture.md).
- The currently active provider name/model is visible somewhere in the UI at all times.

## 6. Risks and trade-offs (with mitigations)

| Risk | Concern | Mitigation |
|---|---|---|
| **Hallucination** | Model answers confidently without transcript support, or misattributes a claim to the wrong episode. | Retrieval-grounded prompting with an explicit system instruction to answer only from provided chunks; a relevance-threshold check that triggers an explicit "not enough information" response when top-k similarity is too low; citations shown so the user can verify against the source. |
| **Latency** | Local model (Ollama, CPU/Metal-bound) may be slow enough to feel broken; cloud model has network + rate-limit variance. | Stream tokens to the frontend so perceived latency is lower even when total generation time is high; show a distinct "thinking" state per provider; document expected latency ranges per provider in README so evaluators calibrate expectations; add a request timeout with a clear error rather than an indefinite spinner. |
| **Cost** | Cloud provider (Anthropic) calls cost money per token; uncontrolled retries or large context windows could run up cost during evaluation/demo. | Cap retrieved context to a fixed top-k chunk budget; no automatic retries on transient failures (surface the error instead); local model is the default for the mandatory demo per the brief, cloud is opt-in via env var. |
| **Local-model quality vs. cloud** | The local model produces weaker grounding/formatting than Claude, especially for the Ship 30/30 skill's structural requirements. This was measured directly: `llama3.1:8b` was the original choice, but on the 8GB RAM dev machine it hit severe memory pressure (Docker Desktop + the model's ~5.7GB footprint left almost no headroom), producing 60-90+ second responses — not a code defect, a hardware ceiling. Switched to `llama3.2:3b` (~2GB) for usable local-demo latency. The smaller model is expected to show weaker citation/formatting precision than 8b would have, and possibly less reliable adherence to the "say so explicitly when the knowledge base doesn't support an answer" instruction (smaller models are generally less reliable at following negative/abstention instructions under prompt pressure) — this is a further, distinct trade-off layered on top of the already-expected local-vs-cloud gap. | Document both trade-offs explicitly in the PRD/README/demo video, including the concrete RAM constraint that drove the model-size decision; keep the grounding prompt structure identical across providers so quality differences are attributable to the model, not the pipeline; treat cloud as the quality baseline and local as the "runs anywhere, no API key" baseline; spot-check the abstention behavior specifically during manual testing rather than assuming it transfers from the 8b behavior. |
| **Data leakage** | Session content, transcript excerpts, or generated artifacts could be logged or exposed in ways that leak beyond the intended session. | Sessions scoped strictly by UUID with no cross-session query paths; structured logs redact message bodies by default (log metadata — provider, latency, chunk count — not raw user content) at anything above debug level; `.env` and transcripts corpus are gitignored where license terms require it. |
| **Unsafe artifact rendering** | Generated HTML is untrusted content; naive rendering (e.g. `dangerouslySetInnerHTML`, same-origin iframe) could execute arbitrary scripts against the app's origin, exfiltrate data, or make network calls. | HTML renders only inside a sandboxed iframe (`sandbox="allow-scripts"`, no `allow-same-origin`), with a strict CSP inside the iframe blocking network egress; Markdown renders through a sanitizing renderer that strips embedded HTML/scripts. Documented explicitly in architecture.md's Security section. |
| **No auth on internal API** | Anyone with network access to the backend can read/write any session by guessing/enumerating UUIDs. | Acceptable for a local, single-evaluator take-home; called out explicitly as a production gap in README/architecture.md rather than silently ignored. |
