#!/usr/bin/env bash
# Fetches the Lenny's Podcast transcript corpus into data/raw/ (gitignored).
# See PROJECT_BRIEF.md section 1 and architecture.md section 4 ("Ingestion").
#
# A small committed sample lives in data/sample/ (episodes/{guest}/transcript.md layout,
# same as the full corpus) so the repo works out-of-the-box without running this script.
# Run this only if you want the full corpus. Then run scripts/ingest.py to chunk/embed/index it.

set -euo pipefail

PRIMARY_REPO="https://github.com/ChatPRD/lennys-podcast-transcripts.git"
FALLBACK_REPO="https://github.com/thisisavs/lennys-transcripts.git"
TARGET_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/data/raw"

if [ -d "$TARGET_DIR/.git" ]; then
  echo "Corpus already present at $TARGET_DIR — pulling latest."
  git -C "$TARGET_DIR" pull --ff-only
  exit 0
fi

mkdir -p "$(dirname "$TARGET_DIR")"

echo "Cloning transcript corpus from $PRIMARY_REPO ..."
if git clone --depth 1 "$PRIMARY_REPO" "$TARGET_DIR" 2>/dev/null; then
  echo "Fetched from primary source."
else
  echo "Primary source unreachable — falling back to $FALLBACK_REPO ..."
  rm -rf "$TARGET_DIR"
  git clone --depth 1 "$FALLBACK_REPO" "$TARGET_DIR"
  echo "Fetched from fallback source."
fi

if [ ! -d "$TARGET_DIR/episodes" ]; then
  echo "ERROR: expected an episodes/ directory in the fetched corpus, but none was found." >&2
  exit 1
fi

echo "Done. $(find "$TARGET_DIR/episodes" -maxdepth 1 -mindepth 1 -type d | wc -l | tr -d ' ') episode folders in $TARGET_DIR/episodes."
echo "Next: run scripts/ingest.py (inside the backend container) to chunk, embed, and index the corpus."
