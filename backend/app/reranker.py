"""Cross-encoder rerank. The query and the chunk are scored together."""

from __future__ import annotations

import logging
import re

from app.config import RERANK_LIMIT, RERANK_MODEL, rerank_min_score

logger = logging.getLogger("counselbot.rerank")

_reranker = None

# Identifiers and matter words. If the question uses one, a chunk that does not
# contain it is not an answer — it is a neighbour that survived hybrid search.
_ANCHOR_RE = re.compile(
    r"\b(?:TM-\d{3,}|IN\s*\d{5,}|HBR-\d+|FR-\d+|MQ-\d+|NC-\d+|"
    r"Clause\s+\d+(?:\.\d+)?|Section\s+\d+[A-Za-z]?|MTR-\d{3})\b",
    re.IGNORECASE,
)
_MATTER_WORDS = ("falcon", "harbor", "meridian", "novagen", "northwind", "nashik")


def _model():
    global _reranker
    if _reranker is None:
        from fastembed.rerank.cross_encoder import TextCrossEncoder

        _reranker = TextCrossEncoder(RERANK_MODEL)
    return _reranker


def _score_pairs(question: str, texts: list[str]) -> list[float]:
    model = _model()
    raw = list(model.rerank(question, texts))
    scores: list[float] = []
    for item in raw:
        if isinstance(item, (int, float)):
            scores.append(float(item))
        elif hasattr(item, "score"):
            scores.append(float(item.score))
        else:
            scores.append(float(item))
    if len(scores) != len(texts):
        # Some builds return ranked (index, score) pairs instead of aligned scores.
        if raw and hasattr(raw[0], "index"):
            aligned = [0.0] * len(texts)
            for item in raw:
                aligned[int(item.index)] = float(item.score)
            return aligned
    return scores


def anchors_in(question: str) -> list[str]:
    found = []
    for match in _ANCHOR_RE.finditer(question):
        found.append(re.sub(r"\s+", "", match.group(0).lower()))
    lowered = question.lower()
    for word in _MATTER_WORDS:
        if word in lowered:
            found.append(word)
    return found


def _contains_anchor(text: str, anchors: list[str]) -> bool:
    if not anchors:
        return True
    compact = re.sub(r"\s+", "", text.lower())
    lowered = text.lower()
    return any(anchor in compact or anchor in lowered for anchor in anchors)


def _title_bonus(question: str, chunk: dict) -> float:
    """Prefer the section that is the cited clause, not a sibling that mentions it."""
    title = re.sub(r"\s+", "", (chunk.get("section_title") or "").lower())
    if not title:
        return 0.0
    for anchor in anchors_in(question):
        # A codename in the document title should not outrank the section that
        # actually answers the question. The bonus is for clause and identifier headings.
        if anchor in _MATTER_WORDS:
            continue
        if anchor in title:
            return 3.0
        tail = re.sub(r"^(clause|section)", "", anchor)
        if len(tail) >= 2 and tail in title:
            return 3.0
    return 0.0


def rerank(question: str, chunks: list[dict], limit: int = RERANK_LIMIT) -> list[dict]:
    if not chunks:
        return []
    texts = [chunk["text"] for chunk in chunks]
    scores = _score_pairs(question, texts)
    ordered = sorted(
        (
            (score + _title_bonus(question, chunk), score, chunk)
            for score, chunk in zip(scores, chunks)
        ),
        key=lambda item: item[0],
        reverse=True,
    )
    for rank, (adjusted, score, chunk) in enumerate(ordered, start=1):
        logger.info(
            "rerank #%s score=%.4f adjusted=%.4f source=%s section=%s",
            rank,
            score,
            adjusted,
            chunk.get("source_document"),
            chunk.get("section_title"),
        )

    anchors = anchors_in(question)
    kept: list[dict] = []
    floor = rerank_min_score()
    for _adjusted, score, chunk in ordered:
        if anchors and not _contains_anchor(chunk["text"], anchors):
            continue
        if not anchors and score < floor:
            continue
        enriched = dict(chunk)
        enriched["rerank_score"] = score
        kept.append(enriched)
        if len(kept) >= limit:
            break
    return kept
