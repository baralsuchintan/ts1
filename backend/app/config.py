"""Paths and environment settings."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
DATASET_DIR = REPO_ROOT / "veridian_legal_dataset"
QDRANT_DIR = BACKEND_DIR / "data" / "qdrant"

load_dotenv(BACKEND_DIR / ".env")
load_dotenv(REPO_ROOT / ".env")

COLLECTION_NAME = "counselbot_chunks"
DENSE_MODEL = "BAAI/bge-small-en-v1.5"
SPARSE_MODEL = "Qdrant/bm25"
RERANK_MODEL = "Xenova/ms-marco-MiniLM-L-6-v2"

DENSE_VECTOR_NAME = "dense"
SPARSE_VECTOR_NAME = "sparse"

HYBRID_LIMIT = 10
PREFETCH_LIMIT = 20
RERANK_LIMIT = 3

DB_PATH = DATASET_DIR / "veridian_legal.db"
MANIFEST_PATH = DATASET_DIR / "manifest.json"
USERS_PATH = DATASET_DIR / "users_seed.json"
AS_OF_DATE = "2026-11-25"


def llm_api_key() -> str:
    return os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY") or ""


def llm_base_url() -> str:
    return (
        os.getenv("LLM_BASE_URL")
        or os.getenv("OPENAI_BASE_URL")
        or "https://api.groq.com/openai/v1"
    )


def llm_model() -> str:
    return os.getenv("LLM_MODEL") or os.getenv("OPENAI_MODEL") or "llama-3.3-70b-versatile"


def secret_key() -> str:
    return os.getenv("SECRET_KEY") or "change-me-counselbot-dev-secret-key"


def rerank_min_score() -> float:
    raw = os.getenv("RERANK_MIN_SCORE", "-2.0")
    try:
        return float(raw)
    except ValueError:
        return -2.0
