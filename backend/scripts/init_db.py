"""Create veridian_legal.db from registers.json."""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import DATASET_DIR, DB_PATH

CONTRACT_COLUMNS = [
    "contract_id",
    "title",
    "counterparty",
    "business_unit",
    "contract_type",
    "value_lakh",
    "status",
    "start_date",
    "expiry_date",
    "risk_tier",
    "owner",
    "matter_id",
]
CASE_COLUMNS = [
    "case_id",
    "case_title",
    "forum",
    "our_role",
    "claim_amount_lakh",
    "status",
    "next_hearing",
    "exposure_category",
    "business_unit",
    "matter_id",
]


def build() -> None:
    payload = json.loads((DATASET_DIR / "registers.json").read_text(encoding="utf-8"))
    if DB_PATH.exists():
        DB_PATH.unlink()
    connection = sqlite3.connect(DB_PATH)
    connection.execute(
        """
        CREATE TABLE contracts_register (
            contract_id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            counterparty TEXT NOT NULL,
            business_unit TEXT NOT NULL,
            contract_type TEXT NOT NULL,
            value_lakh REAL NOT NULL,
            status TEXT NOT NULL,
            start_date TEXT NOT NULL,
            expiry_date TEXT NOT NULL,
            risk_tier TEXT NOT NULL,
            owner TEXT NOT NULL,
            matter_id TEXT NOT NULL
        )
        """
    )
    connection.execute(
        """
        CREATE TABLE litigation_cases (
            case_id TEXT PRIMARY KEY,
            case_title TEXT NOT NULL,
            forum TEXT NOT NULL,
            our_role TEXT NOT NULL,
            claim_amount_lakh REAL NOT NULL,
            status TEXT NOT NULL,
            next_hearing TEXT,
            exposure_category TEXT NOT NULL,
            business_unit TEXT NOT NULL,
            matter_id TEXT NOT NULL
        )
        """
    )
    _insert(connection, "contracts_register", CONTRACT_COLUMNS, payload["contracts_register"])
    _insert(connection, "litigation_cases", CASE_COLUMNS, payload["litigation_cases"])
    connection.commit()
    connection.close()
    print(f"wrote {DB_PATH}")


def _insert(connection, table: str, columns: list[str], rows: list[dict]) -> None:
    placeholders = ", ".join("?" for _ in columns)
    column_sql = ", ".join(columns)
    connection.executemany(
        f"INSERT INTO {table} ({column_sql}) VALUES ({placeholders})",
        [tuple(row[column] for column in columns) for row in rows],
    )


if __name__ == "__main__":
    build()
