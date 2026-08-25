"""CLI smoke test for the retrieval service: embeds a real question, runs the pgvector
cosine-similarity search, and prints the actual retrieved chunks with their relevance scores
and source attribution — not just a success/failure flag.

Usage:
    python scripts/test_retrieval.py "your question here" [--top-k 6] [--min-score 0.35]
"""

import argparse
import sys
from pathlib import Path

_SCRIPT_DIR = Path(__file__).resolve().parent
for _candidate in (_SCRIPT_DIR.parent, _SCRIPT_DIR.parent / "backend"):
    if (_candidate / "app").is_dir():
        sys.path.insert(0, str(_candidate))
        break

from app.services.retrieval import retrieve  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query", help="The question to retrieve transcript chunks for.")
    parser.add_argument("--top-k", type=int, default=None)
    parser.add_argument("--min-score", type=float, default=None)
    args = parser.parse_args()

    print(f"Query: {args.query!r}\n")
    results = retrieve(args.query, top_k=args.top_k, min_score=args.min_score)

    if not results:
        print("No chunks cleared the relevance threshold — would respond with "
              "'not enough information in the transcripts'.")
        return

    for i, r in enumerate(results, 1):
        print(f"--- Result {i} | score={r.relevance_score:.4f} ---")
        print(f"Episode:  {r.episode_title}")
        print(f"Guest:    {r.guest_name}")
        print(f"Source:   {r.source_file} (chunk {r.chunk_index})")
        preview = r.content if len(r.content) <= 500 else r.content[:500] + "..."
        print(f"Content:  {preview}\n")


if __name__ == "__main__":
    main()
