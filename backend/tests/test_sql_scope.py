import pytest

from app.sql_rag import execute_scoped, validate_sql


def test_under_review_count_depends_on_the_matter_wall():
    sql = "SELECT COUNT(*) AS n FROM v_contracts_register WHERE status = 'Under Review'"
    rao = execute_scoped(sql, ["MTR-017"], "corporate_counsel")
    nair = execute_scoped(sql, ["MTR-031"], "corporate_counsel")
    gc = execute_scoped(sql, ["*"], "general_counsel")
    assert rao[0]["n"] == 5
    assert nair[0]["n"] == 3
    assert gc[0]["n"] == 5


def test_portfolio_value_hides_the_walled_deal():
    sql = "SELECT SUM(value_lakh) AS total FROM v_contracts_register"
    rao = execute_scoped(sql, ["MTR-017"], "corporate_counsel")[0]["total"]
    nair = execute_scoped(sql, ["MTR-031"], "corporate_counsel")[0]["total"]
    assert rao == 88755
    assert nair == 3555
    assert 84000 not in (nair,)


def test_empty_matter_list_sees_only_unrestricted_rows():
    sql = "SELECT COUNT(*) AS n FROM v_contracts_register WHERE matter_id != 'NONE'"
    rows = execute_scoped(sql, [], "corporate_counsel")
    assert rows[0]["n"] == 0


def test_corporate_counsel_cannot_read_the_case_view():
    with pytest.raises(ValueError):
        execute_scoped("SELECT COUNT(*) AS n FROM v_litigation_cases", ["*"], "corporate_counsel")


def test_general_counsel_defendant_exposure_includes_walled_cases():
    sql = (
        "SELECT SUM(claim_amount_lakh) AS total FROM v_litigation_cases "
        "WHERE status = 'Open' AND our_role = 'Defendant'"
    )
    total = execute_scoped(sql, ["*"], "general_counsel")[0]["total"]
    visible_to_nobody_special = execute_scoped(sql, [], "general_counsel")[0]["total"]
    assert total == 28280
    assert visible_to_nobody_special == 180


def test_sql_rag_chain_answers_four_questions_and_they_differ(monkeypatch):
    """The function the brief asks for, with the cloud model stubbed at the HTTP boundary.

    The stub returns fenced SQL, then echoes the rows the scoped database actually
    produced. Different matter lists must produce different figures, and a
    corporate-counsel question about cases must not reveal a walled claim.
    """
    from app.sql_rag import set_sql_role, sql_rag_chain

    queries = {
        "under review": (
            "```sql\n"
            "SELECT COUNT(*) AS n FROM v_contracts_register "
            "WHERE status = 'Under Review'\n```"
        ),
        "portfolio": "SELECT SUM(value_lakh) AS total FROM v_contracts_register",
        "next quarter": (
            "SELECT COUNT(*) AS n FROM v_contracts_register "
            "WHERE expiry_date >= '2027-01-01' AND expiry_date <= '2027-03-31'"
        ),
        "defendant": (
            "SELECT SUM(claim_amount_lakh) AS total FROM v_litigation_cases "
            "WHERE status = 'Open' AND our_role = 'Defendant'"
        ),
    }

    def fake_complete(system, user, temperature=0.1):
        if "SQL result" in user:
            return "Figures: " + user.split("SQL result (JSON):", 1)[1].strip()
        lowered = user.lower()
        for key, sql in queries.items():
            if key in lowered:
                return sql
        raise AssertionError(user)

    monkeypatch.setattr("app.sql_rag.complete", fake_complete)

    set_sql_role("corporate_counsel")
    rao_review = sql_rag_chain("How many contracts are under review?", ["MTR-017"])
    nair_review = sql_rag_chain("How many contracts are under review?", ["MTR-031"])
    assert '"n": 5' in rao_review
    assert '"n": 3' in nair_review
    assert "northwind" not in nair_review.lower()

    rao_value = sql_rag_chain("What is the total portfolio value?", ["MTR-017"])
    nair_value = sql_rag_chain("What is the total portfolio value?", ["MTR-031"])
    assert "88755" in rao_value
    assert "3555" in nair_value
    assert "88755" not in nair_value

    rao_expiry = sql_rag_chain(
        "How many contracts expire in the next quarter?", ["MTR-017"]
    )
    nair_expiry = sql_rag_chain(
        "How many contracts expire in the next quarter?", ["MTR-031"]
    )
    assert '"n": 7' in rao_expiry
    assert '"n": 5' in nair_expiry

    set_sql_role("general_counsel")
    gc_exposure = sql_rag_chain(
        "What is our total exposure in open cases where we are the defendant?",
        ["*"],
    )
    walled_exposure = sql_rag_chain(
        "What is our total exposure in open cases where we are the defendant?",
        [],
    )
    assert "28280" in gc_exposure
    assert "180" in walled_exposure
    assert "28280" not in walled_exposure

    set_sql_role("corporate_counsel")
    blocked = sql_rag_chain(
        "What is our total exposure in open cases where we are the defendant?",
        ["MTR-017"],
    )
    assert "18600" not in blocked
    assert "28280" not in blocked


def test_writes_and_raw_tables_are_rejected():
    with pytest.raises(ValueError):
        validate_sql("DELETE FROM v_contracts_register", "general_counsel")
    with pytest.raises(ValueError):
        validate_sql(
            "SELECT * FROM contracts_register; SELECT * FROM v_litigation_cases",
            "general_counsel",
        )
    with pytest.raises(ValueError):
        validate_sql("SELECT * FROM contracts_register", "general_counsel")
