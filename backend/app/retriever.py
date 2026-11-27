"""Hybrid retrieval. Dense and sparse branches are filtered inside one Qdrant query."""

from __future__ import annotations

from qdrant_client import models

from app.access import qdrant_access_filter
from app.config import (
    COLLECTION_NAME,
    DENSE_VECTOR_NAME,
    HYBRID_LIMIT,
    PREFETCH_LIMIT,
    SPARSE_VECTOR_NAME,
)
from app.embeddings import embed_dense, embed_sparse
from app.store import get_client


def _sparse_query(indices: list[int], values: list[float]) -> models.SparseVector:
    return models.SparseVector(indices=indices, values=values)


def hybrid_search(question: str, role: str, matters: list[str], limit: int = HYBRID_LIMIT) -> list[dict]:
    """One query_points call. The access filter is attached to each prefetch branch."""
    access_filter = qdrant_access_filter(role, matters)
    dense = embed_dense([question])[0]
    indices, values = embed_sparse([question])[0]
    response = get_client().query_points(
        collection_name=COLLECTION_NAME,
        prefetch=[
            models.Prefetch(
                query=dense,
                using=DENSE_VECTOR_NAME,
                filter=access_filter,
                limit=PREFETCH_LIMIT,
            ),
            models.Prefetch(
                query=_sparse_query(indices, values),
                using=SPARSE_VECTOR_NAME,
                filter=access_filter,
                limit=PREFETCH_LIMIT,
            ),
        ],
        query=models.FusionQuery(fusion=models.Fusion.RRF),
        limit=limit,
        with_payload=True,
    )
    return [_hit_to_chunk(point) for point in response.points]


def dense_search(question: str, role: str, matters: list[str], limit: int = HYBRID_LIMIT) -> list[dict]:
    """Dense-only branch, still filtered. Used for the retrieval comparison."""
    access_filter = qdrant_access_filter(role, matters)
    dense = embed_dense([question])[0]
    response = get_client().query_points(
        collection_name=COLLECTION_NAME,
        query=dense,
        using=DENSE_VECTOR_NAME,
        query_filter=access_filter,
        limit=limit,
        with_payload=True,
    )
    return [_hit_to_chunk(point) for point in response.points]


def _hit_to_chunk(point) -> dict:
    payload = point.payload or {}
    return {
        "text": payload.get("text", ""),
        "source_document": payload.get("source_document", ""),
        "section_title": payload.get("section_title", ""),
        "collection": payload.get("collection", ""),
        "access_roles": payload.get("access_roles", []),
        "matter_id": payload.get("matter_id", "NONE"),
        "chunk_type": payload.get("chunk_type", "text"),
        "score": getattr(point, "score", None),
    }
