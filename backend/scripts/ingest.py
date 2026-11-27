"""One-shot ingestion. Close the API before running this; local Qdrant is single-process."""

from __future__ import annotations

import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.ingest import ingest_all
from app.store import close_client

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    try:
        count = ingest_all()
    finally:
        close_client()
    print(f"ingested {count} chunks")
