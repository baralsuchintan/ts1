"""Local Qdrant collection used for hybrid search."""

from __future__ import annotations

from qdrant_client import QdrantClient

from app.config import COLLECTION_NAME, QDRANT_DIR

_client: QdrantClient | None = None


def get_client() -> QdrantClient:
    global _client
    if _client is None:
        QDRANT_DIR.mkdir(parents=True, exist_ok=True)
        _client = QdrantClient(path=str(QDRANT_DIR))
    return _client


def close_client() -> None:
    global _client
    if _client is not None:
        _client.close()
        _client = None


def collection_count() -> int | None:
    client = get_client()
    if not client.collection_exists(COLLECTION_NAME):
        return None
    return client.count(COLLECTION_NAME, exact=True).count
