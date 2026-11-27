"""SQL RAG over matter-scoped copies of the registers.

The generated statement never runs on the raw tables. Visible rows are copied
into an in-memory database, and only that database is queried.

Signature required by the brief:
    sql_rag_chain(question: str, allowed_matters: list[str]) -> str

Which registers exist in that database depends on the role set by the API
from the session token. Corporate counsel are given the contracts view only.
"""

from __future__ import annotations

import json
import re
import sqlite3
from contextvars import ContextVar

from app.access import MATTER_CODENAMES, NEUTRAL_MESSAGE
from app.config import AS_OF_DATE, DB_PATH
from app.llm import complete

_sql_role: ContextVar[str] = ContextVar("sql_role", default="corporate_counsel")

_MATTER_RE = re.compile(r"^MTR-\d{3}$")
_FORBIDDEN_SQL = re.compile(
    r"\b("
    r"insert|update|delete|drop|alter|attach|detach|pragma|create|replace|"
    r"vacuum|grant|revoke|truncate|exec|execute|copy|load_extension|"
    r"writefile|readfile|into"
    r")\b",
    re.IGNORECASE,
)

_HIDDEN_TOKENS = {
    "MTR-017": ("project falcon", "falcon", "northwind", "fr-7"),
    "MTR-023": ("project harbor", "harbor", "hbr-88421", "nashik"),
    "MTR-031": ("meridian arbitration", "meridian"),
    "MTR-044": ("novagen", "nc-3", "in 998877"),
}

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


def set_sql_role(role: str) -> None:
    _sql_role.set(role)


def matter_predicate(allowed_matters: list[str]) -> str:
    if any(str(item).strip() == "*" for item in allowed_matters):
        return "1=1"
    ids: list[str] = []
    for item in allowed_matters:
        matter_id = str(item).strip()
        if not matter_id or matter_id == "NONE":
            continue
        if not _MATTER_RE.match(matter_id):
            raise ValueError(f"Refusing unexpected matter id: {matter_id}")
        ids.append(matter_id)
    if not ids:
        return "matter_id = 'NONE'"
    quoted = ", ".join(f"'{matter_id}'" for matter_id in ids)
    return f"matter_id = 'NONE' OR matter_id IN ({quoted})"


def views_for_role(role: str) -> list[str]:
    if role == "general_counsel":
        return ["v_contracts_register", "v_litigation_cases"]
    if role == "corporate_counsel":
        return ["v_contracts_register"]
    return []


def schema_for_prompt(role: str) -> str:
    blocks = []
    if "v_contracts_register" in views_for_role(role):
        blocks.append(
            """v_contracts_register (
  contract_id TEXT,
  title TEXT,
  counterparty TEXT,
  business_unit TEXT,  -- Pharma, Manufacturing, Infrastructure, Corporate
  contract_type TEXT,
  value_lakh REAL,     -- Indian rupees in lakh. 1 crore = 100 lakh.
  status TEXT,         -- Active, Under Review, Expired, Executed
  start_date TEXT,     -- ISO date YYYY-MM-DD
  expiry_date TEXT,
  risk_tier TEXT,      -- Low, Medium, High
  owner TEXT,
  matter_id TEXT
)"""
        )
    if "v_litigation_cases" in views_for_role(role):
        blocks.append(
            """v_litigation_cases (
  case_id TEXT,
  case_title TEXT,
  forum TEXT,
  our_role TEXT,           -- Plaintiff or Defendant
  claim_amount_lakh REAL,  -- Indian rupees in lakh. 1 crore = 100 lakh.
  status TEXT,             -- Open, Closed, Settled
  next_hearing TEXT,       -- ISO date or null
  exposure_category TEXT,  -- Low, Medium, High, Remote
  business_unit TEXT,
  matter_id TEXT
)"""
        )
    return "\n\n".join(blocks)


def _readonly_uri(path) -> str:
    return "file:///" + path.resolve().as_posix() + "?mode=ro"


def open_scoped_database(allowed_matters: list[str], role: str) -> sqlite3.Connection:
    """Copy only the rows this caller may see. Base tables are not attached."""
    predicate = matter_predicate(allowed_matters)
    source = sqlite3.connect(_readonly_uri(DB_PATH), uri=True)
    source.row_factory = sqlite3.Row
    scoped = sqlite3.connect(":memory:")
    try:
        if "v_contracts_register" in views_for_role(role):
            _copy_table(
                source,
                scoped,
                "contracts_register",
                "v_contracts_register",
                CONTRACT_COLUMNS,
                predicate,
            )
        if "v_litigation_cases" in views_for_role(role):
            _copy_table(
                source,
                scoped,
                "litigation_cases",
                "v_litigation_cases",
                CASE_COLUMNS,
                predicate,
            )
        scoped.execute("PRAGMA query_only = ON")
    finally:
        source.close()
    return scoped


def _copy_table(
    source: sqlite3.Connection,
    dest: sqlite3.Connection,
    source_table: str,
    dest_table: str,
    columns: list[str],
    predicate: str,
) -> None:
    column_sql = ", ".join(columns)
    placeholders = ", ".join("?" for _ in columns)
    dest.execute(
        f"CREATE TABLE {dest_table} ({', '.join(f'{column} TEXT' if column not in {'value_lakh', 'claim_amount_lakh'} else f'{column} REAL' for column in columns)})"
    )
    rows = source.execute(
        f"SELECT {column_sql} FROM {source_table} WHERE {predicate}"
    ).fetchall()
    dest.executemany(
        f"INSERT INTO {dest_table} ({column_sql}) VALUES ({placeholders})",
        [tuple(row[column] for column in columns) for row in rows],
    )
    dest.commit()


def extract_sql(raw: str) -> str:
    text = raw.strip()
    fenced = re.search(r"```(?:sql)?\s*(.*?)```", text, flags=re.IGNORECASE | re.DOTALL)
    if fenced:
        text = fenced.group(1).strip()
    match = re.search(r"(?is)\b(with|select)\b\s+.+", text)
    if not match:
        raise ValueError("The model did not return a SELECT statement.")
    statement = match.group(0).strip().rstrip(";").strip()
    return statement


def validate_sql(sql: str, role: str) -> str:
    statement = sql.strip()
    if not statement:
        raise ValueError("Empty SQL.")
    if ";" in statement:
        raise ValueError("Only a single SELECT is allowed.")
    if "--" in statement or "/*" in statement:
        raise ValueError("SQL comments are not allowed.")
    if not re.match(r"(?is)^(select|with)\b", statement):
        raise ValueError("Only a single SELECT is allowed.")
    if _FORBIDDEN_SQL.search(statement):
        raise ValueError("Only a single read-only SELECT is allowed.")
    allowed = set(views_for_role(role))
    referenced = re.findall(
        r"\b(?:from|join)\s+([A-Za-z_][A-Za-z0-9_]*)",
        statement,
        flags=re.IGNORECASE,
    )
    if not referenced:
        raise ValueError("The SELECT must read one of the provided views.")
    unknown = [name for name in referenced if name not in allowed]
    if unknown:
        allowed_list = ", ".join(sorted(allowed)) or "(none)"
        raise ValueError(
            "Query may use only these views: "
            f"{allowed_list}. Do not use any other table."
        )
    return statement


def execute_scoped(sql: str, allowed_matters: list[str], role: str) -> list[dict]:
    statement = validate_sql(sql, role)
    connection = open_scoped_database(allowed_matters, role)
    try:
        cursor = connection.execute(statement)
        columns = [column[0] for column in cursor.description or []]
        rows = [dict(zip(columns, row)) for row in cursor.fetchall()]
    finally:
        connection.close()
    return rows[:80]


def _sql_system(role: str) -> str:
    return (
        "You translate a question about Veridian's legal registers into one SQLite SELECT. "
        "Return only the SQL. No explanation. "
        f"Today is {AS_OF_DATE}. The next calendar quarter is 2027-01-01 through 2027-03-31. "
        "The current calendar quarter is 2026-10-01 through 2026-12-31. "
        "Money columns are in ₹ lakh (1 crore = 100 lakh). "
        "Use only the views listed below. Do not use any other table name.\n\n"
        f"{schema_for_prompt(role)}"
    )


def _narrate_system() -> str:
    return (
        "You are CounselBot. Answer the question using only the SQL result. "
        "Money is in ₹ lakh unless the user asked for crore, in which case divide lakh by 100. "
        "Be concise and quote the figures you were given. "
        "Do not mention access control, filtering, ethical walls, or hidden records. "
        "Do not name a matter, a codename, or a counterparty that is not in the result. "
        "If the result is empty, or every aggregate is zero and the question was about a "
        "specific named matter, reply with exactly this sentence and nothing else: "
        f"{NEUTRAL_MESSAGE}"
    )


def scrub_answer(answer: str, allowed_matters: list[str], evidence: str) -> str:
    if "*" in allowed_matters:
        return answer
    evidence_lower = evidence.lower()
    answer_lower = answer.lower()
    for matter_id, tokens in _HIDDEN_TOKENS.items():
        if matter_id in allowed_matters:
            continue
        if any(token in answer_lower for token in tokens) and not any(
            token in evidence_lower for token in tokens
        ):
            return NEUTRAL_MESSAGE
    return answer


def sql_rag_chain(question: str, allowed_matters: list[str]) -> str:
    role = _sql_role.get()
    if role not in {"general_counsel", "corporate_counsel"}:
        raise PermissionError("SQL RAG is not available for this role.")

    sql = extract_sql(complete(_sql_system(role), question))
    try:
        rows = execute_scoped(sql, allowed_matters, role)
    except Exception as first_error:
        repair = (
            f"Question: {question}\n"
            f"Your previous SQL failed: {first_error}\n"
            "Return one corrected SELECT that uses only the views in the system message."
        )
        sql = extract_sql(complete(_sql_system(role), repair))
        try:
            rows = execute_scoped(sql, allowed_matters, role)
        except Exception:
            return (
                "I couldn't complete that analysis on the registers you are allowed to see."
            )

    payload = json.dumps(rows, default=str)
    answer = complete(
        _narrate_system(),
        f"Question: {question}\n\nSQL result (JSON):\n{payload}",
    )
    return scrub_answer(answer, allowed_matters, payload)
