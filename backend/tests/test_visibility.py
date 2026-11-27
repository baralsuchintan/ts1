from app.access import is_visible

FALCON = {
    "collection": "contracts",
    "access_roles": ["corporate_counsel", "general_counsel"],
    "matter_id": "MTR-017",
}
NDA = {
    "collection": "contracts",
    "access_roles": ["corporate_counsel", "paralegal", "general_counsel"],
    "matter_id": "NONE",
}
SETTLEMENT = {
    "collection": "litigation",
    "access_roles": ["litigation_counsel", "general_counsel"],
    "matter_id": "NONE",
}
HARBOR = {
    "collection": "compliance",
    "access_roles": ["compliance_officer", "general_counsel"],
    "matter_id": "MTR-023",
}
NOVAGEN = {
    "collection": "ip",
    "access_roles": ["litigation_counsel", "general_counsel"],
    "matter_id": "MTR-044",
}
MERIDIAN = {
    "collection": "litigation",
    "access_roles": ["litigation_counsel", "general_counsel"],
    "matter_id": "MTR-031",
}


def test_matter_assignment_does_not_grant_a_missing_role():
    assert is_visible(FALCON, "paralegal", ["MTR-017"]) is False


def test_same_role_different_matters():
    assert is_visible(FALCON, "corporate_counsel", ["MTR-017"]) is True
    assert is_visible(FALCON, "corporate_counsel", ["MTR-031"]) is False
    assert is_visible(NDA, "corporate_counsel", ["MTR-031"]) is True


def test_paralegal_cannot_see_litigation_at_all():
    assert is_visible(SETTLEMENT, "paralegal", ["MTR-017"]) is False


def test_compliance_matter_wall():
    assert is_visible(HARBOR, "compliance_officer", ["MTR-023"]) is True
    assert is_visible(HARBOR, "compliance_officer", []) is False


def test_litigation_pair_and_narrow_ip_note():
    assert is_visible(MERIDIAN, "litigation_counsel", ["MTR-031", "MTR-044"]) is True
    assert is_visible(MERIDIAN, "litigation_counsel", ["MTR-044"]) is False
    assert is_visible(NOVAGEN, "litigation_counsel", ["MTR-044"]) is True
    assert is_visible(NOVAGEN, "corporate_counsel", ["MTR-017"]) is False


def test_general_counsel_sees_everything():
    for chunk in (FALCON, NDA, SETTLEMENT, HARBOR, NOVAGEN, MERIDIAN):
        assert is_visible(chunk, "general_counsel", ["*"]) is True
