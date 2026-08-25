"""Ingestion pipeline: chunk transcripts, embed locally, index into pgvector.

See architecture.md section 4 for the full ingestion -> chunking -> embedding -> retrieval flow.

Reads from data/raw/ (full corpus, gitignored, fetched via scripts/fetch_transcripts.sh) if
present, else falls back to the committed data/sample/ (same episodes/{guest}/transcript.md
layout). Each transcript file has YAML frontmatter (guest, title, publish_date, ...) followed
by a "## Transcript" section of speaker turns shaped like:

    Bob Moesta (00:00:00):
    <paragraph of text>

Chunking groups consecutive speaker turns into ~500-800 "token" chunks (estimated via word
count, since we don't need exact tokenizer parity for a similarity-search corpus) with overlap
between chunks, splitting on turn boundaries so a chunk never starts or ends mid-sentence.
Chunking never splits a turn unless the turn itself exceeds the max chunk size.

Idempotent: for a given source_file, existing chunks are deleted and replaced on every
(re)ingest of that file — safe to rerun. With --refresh, a local manifest (content hash per
file) is used to skip files that haven't changed since the last run.

Usage:
    python scripts/ingest.py              # full ingest of every discovered file
    python scripts/ingest.py --refresh    # only (re)ingest files whose content hash changed
"""

import argparse
import hashlib
import json
import logging
import re
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import yaml

# --- sys.path bootstrap: make `app.*` importable whether run on the host (repo_root/backend)
# or inside the backend container (where backend's contents are copied to /app, so `app` sits
# directly under the same root as this mounted scripts/ directory's parent). ---
_SCRIPT_DIR = Path(__file__).resolve().parent
for _candidate in (_SCRIPT_DIR.parent, _SCRIPT_DIR.parent / "backend"):
    if (_candidate / "app").is_dir():
        sys.path.insert(0, str(_candidate))
        break

from app.db import SessionLocal  # noqa: E402
from app.models import TranscriptChunk  # noqa: E402
from app.services.embedding import embed  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("ingest")

REPO_ROOT = _SCRIPT_DIR.parent
DATA_RAW = REPO_ROOT / "data" / "raw"
DATA_SAMPLE = REPO_ROOT / "data" / "sample"
MANIFEST_PATH = REPO_ROOT / "data" / ".ingest_manifest.json"

# ~500-800 "token" chunks: TARGET_MAX_TOKENS is enforced (chunks never exceed it); the ~500
# floor is a natural byproduct of greedily filling each chunk up to the max, not a separate
# enforced minimum — the true tail chunk of a file may legitimately land under it.
TARGET_MAX_TOKENS = 800
OVERLAP_TOKENS = 100

TURN_PATTERN = re.compile(r"^(?P<speaker>[^\n(]{1,80}?)\s*\((?P<ts>\d{1,2}:\d{2}:\d{2})\):[ \t]*\n", re.MULTILINE)


@dataclass
class Turn:
    speaker: str
    timestamp: str
    text: str

    def as_line(self) -> str:
        return f"{self.speaker}: {self.text}"


@dataclass
class Chunk:
    index: int
    content: str


def resolve_data_root() -> Path:
    if DATA_RAW.is_dir() and (DATA_RAW / "episodes").is_dir():
        return DATA_RAW
    if DATA_SAMPLE.is_dir():
        return DATA_SAMPLE
    raise FileNotFoundError(
        f"No transcript corpus found. Expected {DATA_RAW}/episodes or {DATA_SAMPLE}/*."
    )


def iter_transcript_files(data_root: Path):
    yield from sorted(data_root.glob("*/transcript.md"))


def parse_frontmatter(raw_text: str) -> tuple[dict, str]:
    if not raw_text.startswith("---"):
        return {}, raw_text
    parts = raw_text.split("---", 2)
    if len(parts) < 3:
        return {}, raw_text
    _, frontmatter_raw, body = parts
    metadata = yaml.safe_load(frontmatter_raw) or {}
    return metadata, body


def parse_turns(body: str) -> list[Turn]:
    matches = list(TURN_PATTERN.finditer(body))
    turns: list[Turn] = []
    for i, match in enumerate(matches):
        start = match.end()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(body)
        text = body[start:end].strip()
        if not text:
            continue
        turns.append(Turn(speaker=match.group("speaker").strip(), timestamp=match.group("ts"), text=text))
    return turns


def estimate_tokens(text: str) -> int:
    # Rough words -> tokens heuristic (no tokenizer dependency needed for similarity search).
    return max(1, round(len(text.split()) * 1.3))


def split_long_turn(turn: Turn, target_tokens: int, overlap_tokens: int) -> list[list[Turn]]:
    """Splits a single over-long turn into several sub-turns by sentence boundary."""
    sentences = re.split(r"(?<=[.!?])\s+", turn.text)
    groups: list[list[Turn]] = []
    current: list[str] = []
    current_tokens = 0
    for sentence in sentences:
        sentence_tokens = estimate_tokens(sentence)
        if current_tokens + sentence_tokens > target_tokens and current:
            groups.append(current)
            overlap_sentences: list[str] = []
            overlap_count = 0
            for s in reversed(current):
                overlap_count += estimate_tokens(s)
                overlap_sentences.insert(0, s)
                if overlap_count >= overlap_tokens:
                    break
            current = overlap_sentences.copy()
            current_tokens = sum(estimate_tokens(s) for s in current)
        current.append(sentence)
        current_tokens += sentence_tokens
    if current:
        groups.append(current)
    return [[Turn(turn.speaker, turn.timestamp, " ".join(g))] for g in groups]


def build_chunks(turns: list[Turn]) -> list[Chunk]:
    # First pass: split any individual turn that alone exceeds the max chunk size, so every
    # atomic unit fed to the second pass is guaranteed to fit within TARGET_MAX_TOKENS on its own.
    atomic_turns: list[Turn] = []
    for turn in turns:
        if estimate_tokens(turn.text) > TARGET_MAX_TOKENS:
            for sub_turns in split_long_turn(turn, TARGET_MAX_TOKENS, OVERLAP_TOKENS):
                atomic_turns.extend(sub_turns)
        else:
            atomic_turns.append(turn)

    # Second pass: greedily fill each chunk up to TARGET_MAX_TOKENS. Flushing is gated only on
    # "would this addition exceed the max" (never on "is the buffer past the min yet") — gating
    # on the min as well previously let a small buffer silently absorb a large atomic turn far
    # past the max before the next flush check finally fired.
    chunks: list[Chunk] = []
    buffer: list[Turn] = []
    buffer_tokens = 0

    def flush() -> list[Turn]:
        nonlocal buffer, buffer_tokens
        if not buffer:
            return []
        content = "\n\n".join(t.as_line() for t in buffer)
        chunks.append(Chunk(index=len(chunks), content=content))

        # Overlap carries whole turns backward from the tail of this chunk. If the very last
        # turn alone already meets/exceeds the overlap budget, carrying it whole would hand the
        # next chunk a near-full-size head start (defeating the max-size check right after).
        # In that case skip overlap for this boundary rather than carry an oversized turn.
        overlap: list[Turn] = []
        if estimate_tokens(buffer[-1].text) < OVERLAP_TOKENS:
            overlap_count = 0
            for t in reversed(buffer):
                t_tokens = estimate_tokens(t.text)
                if overlap and overlap_count + t_tokens > OVERLAP_TOKENS:
                    break
                overlap.insert(0, t)
                overlap_count += t_tokens

        buffer = []
        buffer_tokens = 0
        return overlap

    for turn in atomic_turns:
        turn_tokens = estimate_tokens(turn.text)

        if buffer and buffer_tokens + turn_tokens > TARGET_MAX_TOKENS:
            carry = flush()
            buffer = carry
            buffer_tokens = sum(estimate_tokens(t.text) for t in carry)

        buffer.append(turn)
        buffer_tokens += turn_tokens

    flush()
    return chunks


def load_manifest() -> dict:
    if MANIFEST_PATH.exists():
        return json.loads(MANIFEST_PATH.read_text())
    return {}


def save_manifest(manifest: dict) -> None:
    MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2))


def file_hash(raw_bytes: bytes) -> str:
    return hashlib.sha256(raw_bytes).hexdigest()


def ingest_file(path: Path, data_root: Path, session) -> int:
    raw_bytes = path.read_bytes()
    raw_text = raw_bytes.decode("utf-8")
    metadata, body = parse_frontmatter(raw_text)

    guest_name = metadata.get("guest")
    episode_title = metadata.get("title") or path.parent.name
    source_file = str(path.relative_to(data_root))

    turns = parse_turns(body)
    if not turns:
        logger.warning("No speaker turns found in %s — skipping.", source_file)
        return 0

    chunks = build_chunks(turns)
    embeddings = embed([c.content for c in chunks])

    session.query(TranscriptChunk).filter_by(source_file=source_file).delete()
    for chunk, vector in zip(chunks, embeddings):
        session.add(
            TranscriptChunk(
                episode_title=episode_title,
                guest_name=guest_name,
                source_file=source_file,
                chunk_index=chunk.index,
                content=chunk.content,
                embedding=vector,
            )
        )
    session.commit()

    logger.info("Ingested %s: %d turns -> %d chunks", source_file, len(turns), len(chunks))
    return len(chunks)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Only (re)ingest files whose content hash changed since the last run.",
    )
    args = parser.parse_args()

    data_root = resolve_data_root()
    logger.info("Using corpus at %s", data_root)

    manifest = load_manifest() if args.refresh else {}
    files = list(iter_transcript_files(data_root))
    if not files:
        logger.warning("No transcript.md files found under %s", data_root)
        return

    seen_source_files = set()
    files_processed = 0
    files_skipped = 0
    total_chunks = 0

    session = SessionLocal()
    try:
        for path in files:
            source_file = str(path.relative_to(data_root))
            seen_source_files.add(source_file)
            raw_bytes = path.read_bytes()
            digest = file_hash(raw_bytes)

            if args.refresh and manifest.get(source_file, {}).get("hash") == digest:
                files_skipped += 1
                continue

            n_chunks = ingest_file(path, data_root, session)
            manifest[source_file] = {
                "hash": digest,
                "chunk_count": n_chunks,
                "ingested_at": datetime.now(timezone.utc).isoformat(),
            }
            files_processed += 1
            total_chunks += n_chunks

        if args.refresh:
            removed = [sf for sf in manifest if sf not in seen_source_files]
            for source_file in removed:
                session.query(TranscriptChunk).filter_by(source_file=source_file).delete()
                del manifest[source_file]
            session.commit()
            if removed:
                logger.info("Removed chunks for %d deleted source file(s).", len(removed))
    finally:
        session.close()

    save_manifest(manifest)
    logger.info(
        "Ingest complete: %d file(s) processed, %d unchanged/skipped, %d chunk(s) written.",
        files_processed,
        files_skipped,
        total_chunks,
    )


if __name__ == "__main__":
    main()
