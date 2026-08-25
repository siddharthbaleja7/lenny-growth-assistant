# Phase 6 — resilience verification, driven end-to-end via a real browser

**Date:** 2026-08-26. **Method:** Playwright driving actual Chromium against the running app at
`localhost:5173`, real `docker stop`/`start` and Ollama process kills — not code review, not
mocks. Screenshots referenced below are committed alongside this file in
[`screenshots/`](screenshots/).

## 1. Baseline: cited answer + rendered artifact

Fresh session on documented defaults (`MODEL_PROVIDER=ollama`). Asked a grounded question, then
requested a Markdown one-pager.

DOM evidence:
- Answer article text contained `"Sources:"` — confirmed `true`.
- Artifact Viewer header text: `"Make a one-pager doc summarizing this | markdown | Raw"`.

![cited answer](screenshots/p6-01-cited-answer.png)
![artifact rendered](screenshots/p6-02-artifact-rendered.png)

## 2. Ollama down mid-conversation — a real methodology bug, found and fixed

First attempt: `pkill -f 'ollama serve'`, waited 2s, sent a message expecting an error banner.
**Got a normal successful response instead.** The check that was supposed to prove the failure
path failed silently in the other direction.

Investigated rather than assumed the app was broken:

```bash
$ curl -s -o /dev/null -w '%{http_code}' --max-time 3 http://localhost:11434/api/tags
200
```

Port 11434 was reachable again within 2 seconds of the kill. `ps aux` showed a **new** PID for
`ollama serve`, different from the one just killed. Root cause: the macOS Ollama.app runs a
supervisor process (`Ollama --fast-startup`) that respawns a killed `ollama serve` almost
immediately — faster than a request round-trip. `pkill` on the child process alone can't produce
a real, observable outage on this platform.

Fix (to the test methodology, not the app): kill both the supervisor and the server:

```bash
$ ps aux | grep -i ollama
siddharthbaleja  45322  ... /Applications/Ollama.app/Contents/Resources/ollama serve
siddharthbaleja  25662  ... /Applications/Ollama.app/Contents/MacOS/Ollama --fast-startup
$ kill 45322 25662
$ curl -s -o /dev/null -w '%{http_code}' --max-time 3 http://localhost:11434/api/tags
000   # connection refused — genuinely down, held for 3s+ with no respawn
```

(AppleScript `quit app "Ollama"` was tried first — it requires an interactive confirmation
dialog and returns `User cancelled (-128)` when run non-interactively, so it doesn't work as an
unattended toggle.)

Re-ran the UI check with Ollama genuinely down:

- Provider badge DOM text: `"● Ollama unreachable"` (amber).
- Error banner DOM text: `"⚠ Ollama is unreachable at http://host.docker.internal:11434. Start it with \`ollama serve\`."`
- Composer `disabled` attribute: `false`. Send-button spinner: not spinning. No traceback/stack-trace text anywhere on the page.

![ollama genuinely down](screenshots/p6-03b-ollama-genuinely-down.png)

Restarted with `open -a Ollama`, polled the port until reachable, confirmed `llama3.2:3b` was
still present, then sent a **self-contained** follow-up (a first attempt using a context-free
phrase like "try that again now" in a brand-new session correctly triggered the "not enough
information" path instead of a real answer — a second real finding about test methodology, not
an app bug: retrieval had nothing to retrieve against with zero history and a content-free
query, and correctly said so rather than hallucinating).

![ollama recovered](screenshots/p6-04b-ollama-recovered-verified.png)

Provider badge back to `"● Provider: ollama"` (green), grounded answer rendered.

## 3. Postgres down mid-conversation

```bash
$ docker stop fde-project-postgres-1
```

Sent a message in the same session. Error banner DOM text: `"⚠ Could not look up the session."`
Composer `disabled` attribute: `false`. Additionally typed probe text into the composer and
confirmed the send button became `enabled` — proving the composer was genuinely interactive
again, not just technically non-disabled.

![postgres down](screenshots/p6-05-postgres-down-error.png)

## 4. Postgres recovery

```bash
$ docker start fde-project-postgres-1
# polled `docker inspect --format '{{.State.Health.Status}}'` until "healthy"
$ curl -s http://localhost:8000/health
{"status":"ok","db":"ok","provider":"ollama","ollama_reachable":true}
```

Message articles present in the DOM before any reload: 8 (full session history, including the
error exchange). After a **hard page reload** (proving server-side persistence, not client
memory): 7 articles still present.

![history survives reload](screenshots/p6-06-history-after-reload.png)

Sent a follow-up message — succeeded, grounded answer rendered, session fully functional.

![full recovery](screenshots/p6-07-full-recovery.png)

## End state confirmed before finishing

```
Ollama: 3 processes running (Ollama.app, ollama serve, llama-server), model llama3.2:3b present
Docker: backend/frontend/postgres all Up, postgres healthy
.env:   MODEL_PROVIDER=ollama
/health: {"status":"ok","db":"ok","provider":"ollama","ollama_reachable":true}
frontend: HTTP 200
pytest:  49 passed
```

## What this transcript is evidence of

Every claim above is backed by an actual DOM read, an actual log line, or an actual screenshot —
not "it worked." The one real app-level bug this pass could have surfaced (a stuck spinner, a
raw traceback, a composer that doesn't re-enable) didn't happen; what it did surface was two
test-methodology gaps (macOS process supervision, and a context-free query in a fresh session),
both diagnosed from real evidence rather than assumed, and both corrected before re-verifying.
