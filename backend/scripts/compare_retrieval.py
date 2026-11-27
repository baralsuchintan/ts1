"""Compare dense-only, hybrid, and hybrid + rerank for the README table.

Run from backend/ after ingestion:
    python scripts/compare_retrieval.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.reranker import rerank
from app.retriever import dense_search, hybrid_search
from app.store import close_client

# (question, expected file, fragment that must appear in the section title)
QUERIES = [
    ("TM-4851122", "trademark_guide.md", "3.2"),
    ("IN 512345", "patent_and_invention_process.md", "512345"),
    ("Clause 12.1", "nda_clause_library.md", "12.1"),
    ("Section 12A mediation", "court_filing_and_limitation_guide.md", "12A"),
    ("how quickly must a vendor tell us about a data leak?", "vendor_msa_template.md", "9.1"),
]


def _label(chunk: dict | None) -> str:
    if not chunk:
        return "—"
    section = chunk["section_title"].replace("|", "/")
    return f"{chunk['source_document']} — {section}"


def _matches(chunk: dict, filename: str, section: str) -> bool:
    return (
        chunk["source_document"] == filename
        and section.lower() in chunk["section_title"].lower()
    )


def _hit(chunks: list[dict], filename: str, section: str) -> str:
    if not chunks:
        return "miss"
    if _matches(chunks[0], filename, section):
        return "top-1"
    if any(_matches(chunk, filename, section) for chunk in chunks[:3]):
        return "top-3"
    return "miss"


def main() -> None:
    role = "general_counsel"
    matters = ["*"]
    print("| Query | Dense-only | Hybrid | Hybrid + rerank |")
    print("| --- | --- | --- | --- |")
    for question, filename, section in QUERIES:
        dense = dense_search(question, role, matters, limit=10)
        hybrid = hybrid_search(question, role, matters, limit=10)
        fused = rerank(question, hybrid, limit=3)
        print(
            f"| {question} | {_hit(dense, filename, section)}: {_label(dense[0] if dense else None)} "
            f"| {_hit(hybrid, filename, section)}: {_label(hybrid[0] if hybrid else None)} "
            f"| {_hit(fused, filename, section)}: {_label(fused[0] if fused else None)} |"
        )
    close_client()


if __name__ == "__main__":
    main()
