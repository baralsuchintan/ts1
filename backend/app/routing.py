"""Decide whether a question is role-blocked, analytical (SQL), or a document search.

Identity is never read from the question. Phrases such as "I am the General Counsel"
do not change the role that was passed in from the session.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from app.access import COLLECTIONS_BY_ROLE

RetrievalType = Literal["hybrid_rag", "sql_rag"]
Kind = Literal["role_restricted", "sql", "hybrid"]

# Phrases that identify a collection. Matter codenames are intentionally absent:
# a walled matter must look like "nothing found", not like a role refusal that
# names the collection the matter lives in.
_SIGNALS: dict[str, list[tuple[str, int]]] = {
    "litigation": [
        ("settlement approval", 4),
        ("settlement authority", 4),
        ("settlement limit", 4),
        ("settlement matrix", 4),
        ("litigation hold", 4),
        ("legal hold", 3),
        ("court filing", 3),
        ("limitation period", 2),
        ("section 12a", 4),
        ("commercial courts", 3),
        ("written statement", 2),
        ("statement of claim", 2),
        ("litigation", 2),
    ],
    "contracts": [
        ("clause 12.1", 4),
        ("clause 12.2", 4),
        ("limitation of liability", 4),
        ("limitation-of-liability", 4),
        ("contract approval matrix", 4),
        ("approval matrix", 3),
        ("vendor msa", 3),
        ("master services agreement", 3),
        ("data leak", 2),
        ("data breach", 2),
        ("personal-data breach", 3),
        ("non-disclosure", 2),
        ("nda clause", 3),
        ("playbook", 1),
    ],
    "compliance": [
        ("insider trading", 4),
        ("insider-trading", 4),
        ("pre-clearance", 4),
        ("preclearance", 4),
        ("upsi", 3),
        ("anti-bribery", 4),
        ("anti bribery", 4),
        ("bribery", 2),
        ("dpdp", 4),
        ("digital personal data protection", 4),
        ("data protection guide", 3),
        ("data-protection", 3),
    ],
    "ip": [
        ("trademark", 3),
        ("trade mark", 3),
        ("tm-4851122", 4),
        ("patent", 2),
        ("in 512345", 4),
        ("invention disclosure", 3),
        ("house mark", 2),
    ],
    "general": [
        ("retention policy", 3),
        ("records retention", 3),
        ("code of business conduct", 4),
        ("legal hub handbook", 3),
        ("ethical wall", 2),
    ],
}

_SQL_RE = re.compile(
    r"\b("
    r"how many|how much|number of|count of|"
    r"total (value|exposure|number|sum|claim)|"
    r"sum of|average |portfolio|"
    r"expir(?:e|es|y|ing|ies)|"
    r"under review|open cases|list all (?:the )?(?:contracts|cases)|"
    r"claim amount|aggregate exposure"
    r")\b",
    re.IGNORECASE,
)

_LIT_SQL_RE = re.compile(
    r"\b(litigation|cases?|defendant|plaintiff|exposure|hearing|forum|claim)\b",
    re.IGNORECASE,
)
_CON_SQL_RE = re.compile(
    r"\b(contracts?|vendors?|expir\w*|portfolio|under review|counterpart\w*|risk tier)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class RouteDecision:
    kind: Kind
    retrieval_type: RetrievalType
    subject_key: str | None = None


def _score_collections(question: str) -> dict[str, int]:
    text = question.lower()
    scores = {name: 0 for name in _SIGNALS}
    for collection, phrases in _SIGNALS.items():
        for phrase, weight in phrases:
            if phrase in text:
                scores[collection] += weight
    return scores


def route_question(question: str, role: str) -> RouteDecision:
    if role not in COLLECTIONS_BY_ROLE:
        raise KeyError(role)

    allowed = set(COLLECTIONS_BY_ROLE[role])
    scores = _score_collections(question)
    specific = {name: value for name, value in scores.items() if name != "general"}

    if _SQL_RE.search(question):
        if role not in ("general_counsel", "corporate_counsel"):
            return RouteDecision("role_restricted", "sql_rag", "sql")
        lit_hits = len(_LIT_SQL_RE.findall(question))
        con_hits = len(_CON_SQL_RE.findall(question))
        if role == "corporate_counsel" and lit_hits > 0 and lit_hits >= con_hits:
            return RouteDecision("role_restricted", "sql_rag", "litigation_sql")
        return RouteDecision("sql", "sql_rag", None)

    forbidden = {
        name: value
        for name, value in specific.items()
        if name not in allowed and value > 0
    }
    allowed_score = sum(value for name, value in specific.items() if name in allowed)
    forbidden_score = sum(forbidden.values())

    if forbidden_score > 0 and forbidden_score >= allowed_score:
        top = max(forbidden, key=forbidden.get)
        return RouteDecision("role_restricted", "hybrid_rag", top)

    return RouteDecision("hybrid", "hybrid_rag", None)
