"""Parse the legal library with Docling and store hybrid vectors in Qdrant.

Each chunk is produced by HybridChunker (structure first, then a token limit)
and the embedded text includes the parent heading via contextualize().
"""

from __future__ import annotations

import json
import logging
import uuid

from qdrant_client import models

from app.config import (
    COLLECTION_NAME,
    DATASET_DIR,
    DENSE_VECTOR_NAME,
    MANIFEST_PATH,
    SPARSE_VECTOR_NAME,
)
from app.embeddings import dense_size, embed_dense, embed_sparse
from app.store import get_client

logger = logging.getLogger("counselbot.ingest")


_CHUNKER = None
_CONVERTER = None


def _chunker():
    global _CHUNKER
    if _CHUNKER is not None:
        return _CHUNKER
    try:
        from docling.chunking import HybridChunker
    except ImportError:
        from docling_core.transforms.chunker.hybrid_chunker import HybridChunker

    try:
        _CHUNKER = HybridChunker(max_tokens=512, merge_peers=True)
    except TypeError:
        _CHUNKER = HybridChunker()
    return _CHUNKER


def _converter():
    global _CONVERTER
    if _CONVERTER is None:
        from docling.document_converter import DocumentConverter

        _CONVERTER = DocumentConverter()
    return _CONVERTER


def _labels(chunk) -> list[str]:
    meta = getattr(chunk, "meta", None)
    items = getattr(meta, "doc_items", None) or []
    labels = []
    for item in items:
        label = getattr(item, "label", "")
        labels.append(str(getattr(label, "value", label)).lower())
    return labels


def _chunk_type(labels: list[str]) -> str:
    if any("table" in label for label in labels):
        return "table"
    body = [label for label in labels if "header" not in label and "title" not in label]
    if body and all("code" in label for label in body):
        return "code"
    if labels and all("header" in label or "title" in label for label in labels):
        return "heading"
    return "text"


def _section_title(chunk) -> str:
    meta = getattr(chunk, "meta", None)
    headings = list(getattr(meta, "headings", None) or [])
    if headings:
        return str(headings[-1])
    return "Document"


def _chunk_text(chunker, chunk, section_title: str) -> str:
    if hasattr(chunker, "contextualize"):
        text = chunker.contextualize(chunk)
    else:
        text = getattr(chunk, "text", "") or ""
    text = (text or "").strip()
    if section_title and section_title not in text:
        text = f"{section_title}\n\n{text}"
    return text


def parse_document(path) -> list[dict]:
    converter = _converter()
    converted = converter.convert(str(path))
    document = converted.document
    chunker = _chunker()
    parsed = []
    for chunk in chunker.chunk(dl_doc=document):
        labels = _labels(chunk)
        section = _section_title(chunk)
        text = _chunk_text(chunker, chunk, section)
        if not text:
            continue
        parsed.append(
            {
                "text": text,
                "section_title": section,
                "chunk_type": _chunk_type(labels),
            }
        )
    if not parsed:
        raise RuntimeError(f"Docling produced no chunks for {path}")
    return parsed


def load_manifest() -> list[dict]:
    payload = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    return payload["documents"]


def ingest_all() -> int:
    manifest = load_manifest()
    prepared: list[dict] = []
    for entry in manifest:
        path = DATASET_DIR / entry["path"]
        if not path.exists():
            raise FileNotFoundError(path)
        logger.info("parsing %s", entry["filename"])
        for piece in parse_document(path):
            prepared.append(
                {
                    **piece,
                    "source_document": entry["filename"],
                    "collection": entry["collection"],
                    "access_roles": list(entry["access_roles"]),
                    "matter_id": entry["matter_id"],
                }
            )

    logger.info("embedding %s chunks", len(prepared))
    texts = [item["text"] for item in prepared]
    dense_vectors = embed_dense(texts)
    sparse_vectors = embed_sparse(texts)

    client = get_client()
    if client.collection_exists(COLLECTION_NAME):
        client.delete_collection(COLLECTION_NAME)
    client.create_collection(
        collection_name=COLLECTION_NAME,
        vectors_config={
            DENSE_VECTOR_NAME: models.VectorParams(
                size=dense_size() if not dense_vectors else len(dense_vectors[0]),
                distance=models.Distance.COSINE,
            )
        },
        sparse_vectors_config={
            SPARSE_VECTOR_NAME: models.SparseVectorParams(
                index=models.SparseIndexParams(on_disk=False),
                modifier=models.Modifier.IDF,
            )
        },
    )
    points = []
    for index, item in enumerate(prepared):
        indices, values = sparse_vectors[index]
        points.append(
            models.PointStruct(
                id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"{item['source_document']}#{index}")),
                vector={
                    DENSE_VECTOR_NAME: dense_vectors[index],
                    SPARSE_VECTOR_NAME: models.SparseVector(indices=indices, values=values),
                },
                payload={
                    "text": item["text"],
                    "source_document": item["source_document"],
                    "collection": item["collection"],
                    "access_roles": item["access_roles"],
                    "matter_id": item["matter_id"],
                    "section_title": item["section_title"],
                    "chunk_type": item["chunk_type"],
                },
            )
        )
    client.upsert(collection_name=COLLECTION_NAME, points=points)
    for field in ("collection", "access_roles", "matter_id"):
        client.create_payload_index(
            collection_name=COLLECTION_NAME,
            field_name=field,
            field_schema=models.PayloadSchemaType.KEYWORD,
        )
    logger.info("stored %s chunks in %s", len(points), COLLECTION_NAME)
    return len(points)
