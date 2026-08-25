# Local embedding service using sentence-transformers/all-MiniLM-L6-v2.
# Shared by scripts/ingest.py (offline, batched) and retrieval.py (runtime query embedding).
# Loaded lazily and cached so importing this module doesn't pull in torch/the model
# until an embedding is actually requested (keeps FastAPI startup fast).

from functools import lru_cache

from app.config import get_settings

EMBEDDING_DIM = 384  # all-MiniLM-L6-v2 output dimensionality — must match transcript_chunks.embedding


@lru_cache
def _get_model():
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(get_settings().embedding_model)


def embed(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []
    model = _get_model()
    vectors = model.encode(texts, normalize_embeddings=True, show_progress_bar=False)
    return [vector.tolist() for vector in vectors]


def embed_one(text: str) -> list[float]:
    return embed([text])[0]
