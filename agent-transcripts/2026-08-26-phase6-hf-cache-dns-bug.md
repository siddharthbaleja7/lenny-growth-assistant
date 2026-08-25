# Phase 6 — real bug: embedding model cache lost on every container recreation

**Date:** 2026-08-26. **Context:** running the final full pytest suite after adding Phase 6's
tests and the session-resume artifact-linkage fix, right after switching `.env` back to the
documented default (`MODEL_PROVIDER=ollama`) and recreating the backend container.

## What happened

```bash
docker compose up -d backend   # recreate to restore MODEL_PROVIDER=ollama
docker compose exec -T backend python -m pytest -v
```

Backgrounded the pytest run (expected ~10-30s based on every prior run this session). Checked
back after 90s — still running. Waited for it to actually finish:

```
FileNotFoundError: [Errno 2] No such file or directory:
'/root/.cache/huggingface/hub/models--sentence-transformers--all-MiniLM-L6-v2/snapshots/.../1_Pooling/config.json'
```

with `huggingface_hub` retry warnings above it:

```
'(MaxRetryError('HTTPSConnectionPool(host=\'huggingface.co\', port=443): Max retries exceeded ...
Failed to resolve \'huggingface.co\' ([Errno -5] No address associated with hostname)'))'
Retrying in 1s [Retry 1/5]. ... Retrying in 8s [Retry 5/5].
```

Total run time: **112.68s**, then failed. 1 test failed (`test_retrieve_returns_relevant_chunks_for_known_topic`), 48 passed.

## Diagnosis — didn't just retry, worked out why it happened at all

The embedding model (`sentence-transformers/all-MiniLM-L6-v2`) had loaded successfully in every
earlier test run this session — sometimes taking a few seconds, but never failing, and never
touching the network in later runs within the same container. This run failed with a DNS
resolution error trying to reach `huggingface.co` — meaning it was attempting a **fresh
download**, not reading a warm cache.

Checked `docker-compose.yml`'s backend volumes:
```yaml
volumes:
  - ./backend:/app
  - ./scripts:/app/scripts
  - ./data:/app/data
  - ./tests:/app/tests
```
No mount for `/root/.cache/huggingface`. That directory lives in the container's writable
layer — normal filesystem, not a volume — so it's wiped every time the container is recreated
(`docker compose up -d backend`, `--force-recreate`, etc.), not just on `docker compose down`.

Counted how many times the backend container had been recreated across this session for
provider-switching (`.env` changes each requiring `docker compose up -d backend` to take
effect): well over a dozen. Every one of those silently threw away the downloaded model and
required a fresh ~90MB download on the next embedding call — normally invisible because the
network was fine. This run happened to hit a transient DNS failure during that download,
surfacing a pre-existing fragility as a test failure.

## Fix

Added a named (not bind-mounted) volume:

```yaml
services:
  backend:
    volumes:
      - ./backend:/app
      # ...
      - hf_cache:/root/.cache/huggingface

volumes:
  pgdata:
  hf_cache:
```

Considered but rejected: setting `HF_HUB_OFFLINE=1` unconditionally. That would also break the
model's very first download on a fresh clone (no cache yet) — the volume fixes the actual
problem (repeated, avoidable re-downloads) without introducing a new failure mode for a
first-time setup.

## Re-verification (not just "should be fixed")

```bash
docker compose up -d backend                          # creates hf_cache volume, fresh download
docker compose exec backend python -m pytest           # 49 passed, 29.94s (one-time download cost)

docker compose up -d --force-recreate backend          # recreate again, same as before
docker compose exec backend python -m pytest           # 49 passed, 6.49s — no re-download
```

Confirmed via the timing difference itself, not just "no error this time" — 6.49s after a forced
recreation is only possible if the cache actually persisted across it.

## Why this mattered

This wasn't a one-off flaky test — it was a real, structural gap between what the architecture
docs claimed ("keeps ingestion free and offline-capable" — architecture.md §4) and what was
actually true after the first container recreation. Documented in README.md's troubleshooting
section and architecture.md §8 so a future evaluator hitting the same DNS-flakiness-during-
recreation scenario has the actual explanation, not just a "try again" shrug.
