"""Role and matter rules. Both checks are required; either one failing hides the chunk."""

from __future__ import annotations

ROLES = (
    "corporate_counsel",
    "litigation_counsel",
    "compliance_officer",
    "paralegal",
    "general_counsel",
)

ROLE_LABELS = {
    "corporate_counsel": "corporate counsel",
    "litigation_counsel": "litigation counsel",
    "compliance_officer": "compliance officer",
    "paralegal": "paralegal",
    "general_counsel": "general counsel",
}

ROLE_TEAMS = {
    "corporate_counsel": "Corporate & Commercial",
    "litigation_counsel": "Litigation & Disputes",
    "compliance_officer": "Compliance & Governance",
    "paralegal": "Support",
    "general_counsel": "Office of the GC",
}

COLLECTION_ORDER = ("general", "contracts", "litigation", "compliance", "ip")

COLLECTIONS_BY_ROLE: dict[str, list[str]] = {
    "corporate_counsel": ["general", "contracts", "ip"],
    "litigation_counsel": ["general", "litigation", "ip"],
    "compliance_officer": ["general", "compliance"],
    "paralegal": ["general", "contracts"],
    "general_counsel": ["general", "contracts", "litigation", "compliance", "ip"],
}

MATTER_CODENAMES = {
    "MTR-017": "Project Falcon",
    "MTR-023": "Project Harbor",
    "MTR-031": "Meridian Arbitration",
    "MTR-044": "NovaGen Patent Dispute",
}

SQL_ROLES = frozenset({"general_counsel", "corporate_counsel"})

NEUTRAL_MESSAGE = (
    "I couldn't find anything relevant in the documents you are authorised to access."
)

COLLECTION_SUBJECT = {
    "litigation": "litigation documents",
    "contracts": "contracts documents",
    "compliance": "compliance documents",
    "ip": "intellectual property documents",
    "sql": "the contract portfolio and litigation registers",
    "litigation_sql": "litigation documents or the litigation case register",
}


def collections_for(role: str) -> list[str]:
    try:
        return list(COLLECTIONS_BY_ROLE[role])
    except KeyError as exc:
        raise KeyError(f"Unknown role: {role}") from exc


def human_collections(role: str) -> str:
    cols = [name for name in COLLECTION_ORDER if name in COLLECTIONS_BY_ROLE[role]]
    if len(cols) == 1:
        return cols[0]
    if len(cols) == 2:
        return f"{cols[0]} and {cols[1]}"
    return ", ".join(cols[:-1]) + f" and {cols[-1]}"


def role_restricted_message(role: str, subject_key: str) -> str:
    label = ROLE_LABELS[role]
    subject = COLLECTION_SUBJECT[subject_key]
    pretty = human_collections(role)
    return (
        f"As a {label}, you don't have access to {subject}. "
        f"I can only answer questions from the {pretty} collections."
    )


def matter_allows(matter_id: str, matters: list[str]) -> bool:
    if "*" in matters:
        return True
    if matter_id == "NONE":
        return True
    return matter_id in matters


def is_visible(chunk: dict, role: str, matters: list[str]) -> bool:
    """Oracle for the brief. Retrieval must enforce the same rule inside Qdrant."""
    if chunk.get("collection") not in COLLECTIONS_BY_ROLE.get(role, []):
        return False
    if role not in (chunk.get("access_roles") or []):
        return False
    return matter_allows(str(chunk.get("matter_id") or "NONE"), matters)


def assigned_matters_for_display(matters: list[str]) -> list[dict]:
    """Codenames are returned only for matters this user is actually staffed on."""
    if "*" in matters:
        rows = [
            {"id": matter_id, "codename": codename}
            for matter_id, codename in MATTER_CODENAMES.items()
        ]
        rows.append({"id": "*", "codename": "All matters"})
        return rows
    return [
        {"id": matter_id, "codename": MATTER_CODENAMES.get(matter_id, matter_id)}
        for matter_id in matters
        if matter_id and matter_id != "NONE"
    ]


def qdrant_access_filter(role: str, matters: list[str]):
    """Filter applied to every dense and sparse branch before fusion."""
    from qdrant_client import models

    must: list = [
        models.FieldCondition(
            key="collection",
            match=models.MatchAny(any=collections_for(role)),
        ),
        models.FieldCondition(
            key="access_roles",
            match=models.MatchAny(any=[role]),
        ),
    ]
    if "*" not in matters:
        should = [
            models.FieldCondition(
                key="matter_id",
                match=models.MatchValue(value="NONE"),
            )
        ]
        for matter_id in matters:
            if matter_id and matter_id != "*":
                should.append(
                    models.FieldCondition(
                        key="matter_id",
                        match=models.MatchValue(value=matter_id),
                    )
                )
        must.append(models.Filter(should=should))
    return models.Filter(must=must)
