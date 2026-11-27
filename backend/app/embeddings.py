"""Dense and sparse (BM25) embeddings computed at index time and at query time."""

from __future__ import annotations

from fastembed import SparseTextEmbedding, TextEmbedding

from app.config import DENSE_MODEL, SPARSE_MODEL

_dense: TextEmbedding | None = None
_sparse: SparseTextEmbedding | None = None


def dense_model() -> TextEmbedding:
    global _dense
    if _dense is None:
        _dense = TextEmbedding(DENSE_MODEL)
    return _dense


def sparse_model() -> SparseTextEmbedding:
    global _sparse
    if _sparse is None:
        _sparse = SparseTextEmbedding(SPARSE_MODEL)
    return _sparse


def embed_dense(texts: list[str]) -> list[list[float]]:
    return [vector.tolist() for vector in dense_model().embed(texts)]


def embed_sparse(texts: list[str]) -> list[tuple[list[int], list[float]]]:
    vectors = []
    for embedding in sparse_model().embed(texts):
        vectors.append((embedding.indices.tolist(), embedding.values.tolist()))
    return vectors


def dense_size() -> int:
    return len(embed_dense(["dimension probe"])[0])
