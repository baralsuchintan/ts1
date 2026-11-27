"""Render the library markdown into PDFs so Docling can parse both formats.

The markdown remains the ingestion source. Headings, pipe tables and fenced
clauses survive Docling's markdown backend more faithfully than a visually
recovered PDF, and HybridChunker depends on that structure. The PDFs are the
same words, for the collections the brief describes as PDFs.
"""

from __future__ import annotations

import sys
from pathlib import Path

from fpdf import FPDF

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import DATASET_DIR
from app.ingest import load_manifest

PDF_COLLECTIONS = {"litigation", "compliance", "ip"}


def _write(pdf: FPDF, height: float, text: str) -> None:
    pdf.set_x(pdf.l_margin)
    cleaned = text.replace("₹", "Rs ").encode("latin-1", "replace").decode("latin-1")
    pdf.multi_cell(0, height, cleaned if cleaned else " ")


def _pdf_from_markdown(text: str, destination: Path) -> None:
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=18)
    pdf.add_page()
    pdf.set_font("Times", size=12)
    for raw_line in text.splitlines():
        line = raw_line.rstrip()
        if line.startswith("# "):
            pdf.ln(2)
            pdf.set_font("Times", "B", 18)
            _write(pdf, 9, line[2:].strip())
            pdf.set_font("Times", size=12)
        elif line.startswith("## "):
            pdf.ln(1)
            pdf.set_font("Times", "B", 15)
            _write(pdf, 8, line[3:].strip())
            pdf.set_font("Times", size=12)
        elif line.startswith("### "):
            pdf.set_font("Times", "B", 13)
            _write(pdf, 7, line[4:].strip())
            pdf.set_font("Times", size=12)
        elif line.startswith("|"):
            pdf.set_font("Times", size=11)
            _write(pdf, 6, " | ".join(part.strip() for part in line.strip("|").split("|")))
            pdf.set_font("Times", size=12)
        elif line.startswith("```"):
            continue
        else:
            _write(pdf, 6, line if line else " ")
    destination.parent.mkdir(parents=True, exist_ok=True)
    pdf.output(str(destination))


def main() -> None:
    written = 0
    for entry in load_manifest():
        if entry["collection"] not in PDF_COLLECTIONS:
            continue
        source = DATASET_DIR / entry["path"]
        destination = source.with_suffix(".pdf")
        _pdf_from_markdown(source.read_text(encoding="utf-8"), destination)
        written += 1
        print(destination.relative_to(DATASET_DIR))
    print(f"wrote {written} pdfs")


if __name__ == "__main__":
    main()
