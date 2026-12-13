import json
from pathlib import Path

from backend.app.config import Settings
from backend.app.database import connect
from backend.app.main import create_app
from backend.tests.test_api import ASGIClient


def _txn(source_id, *, amount=1200, category="Food", direction="DEBIT", txn_type="PURCHASE", date="2025-03-10", merchant="Cafe"):
    return {
        "source_message_id": source_id,
        "direction": direction,
        "amount_paise": amount,
        "currency": "INR",
        "txn_date": date,
        "merchant_raw": merchant,
        "merchant_norm": merchant.upper() if merchant else None,
        "reference_id": f"ref-{source_id}",
        "category": category,
        "txn_type": txn_type,
    }


def _setup(tmp_path):
    settings = Settings(tmp_path / "db.sqlite3", tmp_path / "metrics.json", "admin-secret", {})
    client = ASGIClient(create_app(settings))
    admin = {"Authorization": "Bearer admin-secret"}
    p1 = client.post("/api/v1/profiles", headers=admin, json={"name": "P1", "source_type": "sample"}).json()["id"]
    p2 = client.post("/api/v1/profiles", headers=admin, json={"name": "P2", "source_type": "sample"}).json()["id"]
    settings.profile_tokens.update({"tok-1": p1, "tok-2": p2})
    h1 = {"Authorization": "Bearer tok-1"}
    h2 = {"Authorization": "Bearer tok-2"}

    rows_p1 = [
        _txn("sal-feb", amount=500000, category="Other", direction="CREDIT", txn_type="SALARY", date="2025-02-01", merchant="Employer"),
        _txn("gro-feb", amount=40000, category="Groceries", date="2025-02-05", merchant="Market"),
        _txn("sal-mar", amount=600000, category="Other", direction="CREDIT", txn_type="SALARY", date="2025-03-01", merchant="Employer"),
        _txn("bill-jan", amount=10000, category="Utilities", txn_type="BILL", date="2025-01-10", merchant="Metro Power"),
        _txn("bill-feb", amount=10500, category="Utilities", txn_type="BILL", date="2025-02-10", merchant="Metro Power"),
        _txn("bill-mar", amount=11000, category="Utilities", txn_type="BILL", date="2025-03-10", merchant="Metro Power"),
        _txn("bill-apr", amount=18000, category="Utilities", txn_type="BILL", date="2025-04-10", merchant="Metro Power"),
        _txn("food-mar", amount=25000, category="Food", date="2025-03-12", merchant="Bistro"),
    ]
    assert client.post("/api/v1/import/sample", headers=h1, json={"profile_id": p1, "transactions": rows_p1}).status_code == 201
    assert client.post("/api/v1/import/sample", headers=h2, json={
        "profile_id": p2,
        "transactions": [_txn("p2-1", amount=999900, category="Travel", date="2025-03-15", merchant="Secret Airline")],
    }).status_code == 201
    return client, p1, p2, h1, h2


def test_chat_monthly_expense_income_net_and_category_queries(tmp_path):
    client, p1, _, h1, _ = _setup(tmp_path)

    exp = client.post("/api/v1/chat/query", headers=h1, json={"profile_id": p1, "question": "How much did I spend in 2025-03?"})
    assert exp.status_code == 200
    assert exp.json()["intent"] == "MONTHLY_SUMMARY"
    assert exp.json()["data"]["expense_paise"] == 36000
    assert exp.json()["currency"] == "INR"
    # Evidence is scoped to the expense rows that feed the total, not unrelated
    # income/context rows in the same period.
    assert len(exp.json()["evidence_transaction_ids"]) == 2

    inc = client.post("/api/v1/chat/query", headers=h1, json={"profile_id": p1, "question": "What was my income in 2025-02?"})
    assert inc.status_code == 200
    assert inc.json()["data"]["income_paise"] == 500000

    net = client.post("/api/v1/chat/query", headers=h1, json={"profile_id": p1, "question": "What is my net cash flow in 2025-03?"})
    assert net.status_code == 200
    assert net.json()["data"]["net_paise"] == 564000

    top_cat = client.post("/api/v1/chat/query", headers=h1, json={"profile_id": p1, "question": "Which category had highest expenses in 2025-03?"})
    assert top_cat.status_code == 200
    assert top_cat.json()["intent"] == "CATEGORY_SPENDING"
    assert top_cat.json()["data"]["highest_category"] == {"category": "Food", "expense_paise": 25000}

    category_list = client.post("/api/v1/chat/query", headers=h1, json={
        "profile_id": p1,
        "question": "Show my spending categories in 2025-03",
    })
    assert category_list.status_code == 200
    assert category_list.json()["intent"] == "CATEGORY_SPENDING"
    assert category_list.json()["data"]["top_categories"][0]["category"] == "Food"
    assert "Utilities" in category_list.json()["answer"]


def test_chat_recurring_anomalies_and_forecast_queries(tmp_path):
    client, p1, _, h1, _ = _setup(tmp_path)

    rec = client.post("/api/v1/chat/query", headers=h1, json={"profile_id": p1, "question": "Show my recurring payments."})
    assert rec.status_code == 200
    assert rec.json()["intent"] == "RECURRING_PAYMENTS"
    assert rec.json()["data"]["count"] == 1
    assert rec.json()["data"]["items"][0]["merchant_norm"] == "METRO POWER"
    assert len(rec.json()["evidence_transaction_ids"]) == 4

    anom = client.post("/api/v1/chat/query", headers=h1, json={"profile_id": p1, "question": "What anomalies were detected?"})
    assert anom.status_code == 200
    assert anom.json()["intent"] == "ANOMALIES"
    assert anom.json()["data"]["count"] == 1
    assert anom.json()["data"]["items"][0]["anomaly_type"] == "BILL_INCREASE"
    assert len(anom.json()["evidence_transaction_ids"]) == 1

    fc = client.post("/api/v1/chat/query", headers=h1, json={"profile_id": p1, "question": "What does my expense forecast look like?"})
    assert fc.status_code == 200
    assert fc.json()["intent"] == "FORECAST"
    assert fc.json()["data"]["is_estimate"] is True
    assert fc.json()["data"]["count"] == 6
    assert any("estimate" in note.lower() for note in fc.json()["limitations"])


def test_chat_explicit_dates_inclusive_filter_and_ambiguous_period(tmp_path):
    client, p1, _, h1, _ = _setup(tmp_path)

    dated = client.post("/api/v1/chat/query", headers=h1, json={
        "profile_id": p1,
        "question": "How much did I spend?",
        "from": "2025-03-10",
        "to": "2025-03-12",
    })
    assert dated.status_code == 200
    assert dated.json()["period"] == {"from": "2025-03-10", "to": "2025-03-12"}
    assert dated.json()["data"]["expense_paise"] == 36000

    amb = client.post("/api/v1/chat/query", headers=h1, json={
        "profile_id": p1,
        "question": "Compare my spending in March and April",
    })
    assert amb.status_code == 200
    assert amb.json()["intent"] == "AMBIGUOUS"


def test_chat_unsupported_empty_missing_fields_and_invalid_input(tmp_path):
    client, p1, _, h1, _ = _setup(tmp_path)
    admin = {"Authorization": "Bearer admin-secret"}
    p3 = client.post("/api/v1/profiles", headers=admin, json={"name": "Empty", "source_type": "sample"}).json()["id"]
    client.app.state.settings.profile_tokens["tok-3"] = p3
    h3 = {"Authorization": "Bearer tok-3"}

    unsup_merchant = client.post("/api/v1/chat/query", headers=h1, json={"profile_id": p1, "question": "Show top merchants"})
    assert unsup_merchant.status_code == 200
    assert unsup_merchant.json()["intent"] == "UNSUPPORTED"

    unsup_trend = client.post("/api/v1/chat/query", headers=h1, json={"profile_id": p1, "question": "What is my spending trend?"})
    assert unsup_trend.status_code == 200
    assert unsup_trend.json()["intent"] == "UNSUPPORTED"

    empty = client.post("/api/v1/chat/query", headers=h3, json={"profile_id": p3, "question": "How much did I spend in 2025-03?"})
    assert empty.status_code == 200
    assert empty.json()["evidence_transaction_ids"] == []
    assert "No transactions" in empty.json()["answer"]

    # Missing merchant fields in DB still work cleanly
    no_merch = _txn("no-merch", amount=1500, category="Other", date="2025-03-15", merchant=None)
    assert client.post("/api/v1/import/sample", headers=h3, json={"profile_id": p3, "transactions": [no_merch]}).status_code == 201
    res_no_merch = client.post("/api/v1/chat/query", headers=h3, json={"profile_id": p3, "question": "How much did I spend in 2025-03?"})
    assert res_no_merch.status_code == 200
    assert res_no_merch.json()["data"]["expense_paise"] == 1500

    # Invalid inputs
    assert client.post("/api/v1/chat/query", headers=h1, json={"profile_id": p1, "question": "   "}).status_code == 422
    assert client.post("/api/v1/chat/query", headers=h1, json={"profile_id": p1, "question": "Spend?", "from": "2025-04-01", "to": "2025-03-01"}).status_code == 422


def test_chat_auth_isolation_sqli_no_mutation_and_no_external_network(tmp_path, monkeypatch):
    client, p1, p2, h1, _ = _setup(tmp_path)

    # Auth required & cross-profile blocked
    assert client.post("/api/v1/chat/query", json={"profile_id": p1, "question": "How much did I spend?"}).status_code == 401
    assert client.post("/api/v1/chat/query", headers=h1, json={"profile_id": p2, "question": "How much did I spend?"}).status_code == 404

    # Block any accidental external HTTP call
    import urllib.request
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **kw: (_ for _ in ()).throw(AssertionError("no external network")))

    conn = connect(client.app.state.settings.database_path)
    try:
        before_count = conn.execute("SELECT COUNT(*) FROM transactions WHERE profile_id=?", (p1,)).fetchone()[0]
    finally:
        conn.close()

    # SQL injection attempt does not execute SQL or mutate DB
    sqli = client.post("/api/v1/chat/query", headers=h1, json={
        "profile_id": p1,
        "question": "How much did I spend? '; DROP TABLE transactions; --",
    })
    assert sqli.status_code == 200
    assert "Secret Airline" not in sqli.text

    conn = connect(client.app.state.settings.database_path)
    try:
        after_count = conn.execute("SELECT COUNT(*) FROM transactions WHERE profile_id=?", (p1,)).fetchone()[0]
        assert after_count == before_count
    finally:
        conn.close()


def test_kubi_conversational_intents_and_unrecognised_query(tmp_path):
    client, p1, _, h1, _ = _setup(tmp_path)

    cases = [
        ("Hi, Kubi!", "GREETING", "Hello! I'm Kubi"),
        ("Who are you?", "IDENTITY", "I'm Kubi"),
        ("What can you do?", "CAPABILITIES", "largest recorded expenses"),
        ("Thanks, Kubi!", "THANKS", "You're welcome"),
        ("Who created you?", "CREATOR", "built for KubIQ"),
    ]
    for question, expected_intent, answer_fragment in cases:
        response = client.post("/api/v1/chat/query", headers=h1, json={"profile_id": p1, "question": question})
        assert response.status_code == 200
        payload = response.json()
        assert payload["intent"] == expected_intent
        assert answer_fragment.lower() in payload["answer"].lower()
        assert payload["period"]["label"] == "Not applicable"
        assert payload["evidence_transaction_ids"] == []
        assert payload["limitations"] == []

    unknown = client.post("/api/v1/chat/query", headers=h1, json={
        "profile_id": p1,
        "question": "Can you book a restaurant table for me?",
    })
    assert unknown.status_code == 200
    assert unknown.json()["intent"] == "UNRECOGNISED"
    assert unknown.json()["limitations"] == []
    assert unknown.json()["evidence_transaction_ids"] == []

    # Kubi conversational replies still pass through the protected route.
    assert client.post("/api/v1/chat/query", json={"profile_id": p1, "question": "Hi"}).status_code == 401


def test_kubi_merchant_and_largest_expense_queries_are_profile_scoped(tmp_path):
    client, p1, p2, h1, _ = _setup(tmp_path)

    merchant = client.post("/api/v1/chat/query", headers=h1, json={
        "profile_id": p1,
        "question": "How much did I spend at Bistro in 2025-03?",
    })
    assert merchant.status_code == 200
    merchant_payload = merchant.json()
    assert merchant_payload["intent"] == "MERCHANT_SPENDING"
    assert merchant_payload["data"]["spend_paise"] == 25000
    assert merchant_payload["data"]["transaction_count"] == 1
    assert len(merchant_payload["evidence_transaction_ids"]) == 1

    largest = client.post("/api/v1/chat/query", headers=h1, json={
        "profile_id": p1,
        "question": "What were my largest expenses in 2025-03?",
    })
    assert largest.status_code == 200
    largest_payload = largest.json()
    assert largest_payload["intent"] == "LARGEST_EXPENSES"
    assert largest_payload["data"]["items"][0]["merchant"] == "BISTRO"
    assert largest_payload["data"]["items"][0]["amount_paise"] == 25000
    assert largest_payload["evidence_transaction_ids"]
    assert "Secret Airline" not in largest_payload["answer"]

    # Cross-profile query remains denied even for the newly added intents.
    assert client.post("/api/v1/chat/query", headers=h1, json={
        "profile_id": p2,
        "question": "What were my largest expenses?",
    }).status_code == 404

    missing_merchant = client.post("/api/v1/chat/query", headers=h1, json={
        "profile_id": p1,
        "question": "Check merchant spending",
    })
    assert missing_merchant.status_code == 200
    assert "Which merchant" in missing_merchant.json()["answer"]


def test_independent_analytics_insights_route_is_authenticated_profile_scoped_and_read_only(tmp_path):
    client, p1, p2, h1, _ = _setup(tmp_path)

    from backend.app.database import connect
    conn = connect(client.app.state.settings.database_path)
    try:
        before = conn.execute("SELECT COUNT(*) FROM transactions WHERE profile_id=?", (p1,)).fetchone()[0]
    finally:
        conn.close()

    response = client.get("/api/v1/independent-insights", headers=h1, params={"profile_id": p1})
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["profile_id"] == p1
    assert payload["summary"]["input_transactions"] == before
    assert payload["summary"]["processed_transactions"] == before
    assert payload["summary"]["insights"] == len(payload["insights"])
    assert all(item["evidence_transaction_ids"] for item in payload["insights"])

    # Evidence details travel with the response so rows outside the active date
    # filter still render, and they never cross the profile boundary.
    evidence = payload["evidence_transactions"]
    referenced = {eid for item in payload["insights"] for eid in item["evidence_transaction_ids"]}
    assert {row["id"] for row in evidence} == referenced
    assert all(row["merchant"] and row["txn_date"] and row["currency"] and isinstance(row["amount_paise"], int) for row in evidence)

    conn = connect(client.app.state.settings.database_path)
    try:
        own_ids = {row["id"] for row in conn.execute("SELECT id FROM transactions WHERE profile_id=?", (p1,))}
        other_ids = {row["id"] for row in conn.execute("SELECT id FROM transactions WHERE profile_id=?", (p2,))}
    finally:
        conn.close()
    assert {row["id"] for row in evidence} <= own_ids
    assert not ({row["id"] for row in evidence} & other_ids)

    assert client.get("/api/v1/independent-insights", params={"profile_id": p1}).status_code == 401
    assert client.get("/api/v1/independent-insights", headers=h1, params={"profile_id": p2}).status_code == 404

    conn = connect(client.app.state.settings.database_path)
    try:
        after = conn.execute("SELECT COUNT(*) FROM transactions WHERE profile_id=?", (p1,)).fetchone()[0]
        assert after == before
    finally:
        conn.close()


def test_independent_analytics_empty_profile_returns_zeroed_payload(tmp_path):
    client, _, _, h1, _ = _setup(tmp_path)

    empty = client.post("/api/v1/profiles", headers={"Authorization": "Bearer admin-secret"}, json={"name": "Empty", "source_type": "sample"}).json()["id"]
    response = client.get("/api/v1/independent-insights", headers=h1, params={"profile_id": empty})
    if response.status_code == 404:
        # The profile token is scoped to its own profile; use the admin token instead.
        response = client.get("/api/v1/independent-insights", headers={"Authorization": "Bearer admin-secret"}, params={"profile_id": empty})

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["insights"] == []
    assert payload["evidence_transactions"] == []
    assert set(payload["summary"].values()) == {0}


def test_kubi_recognises_greeting_and_thanks_variations(tmp_path):
    client, p1, _, h1, _ = _setup(tmp_path)

    greetings = [
        "Hello there",
        "Hey there",
        "Hi Kubi",
        "Good morning Kubi",
        "Hi, how are you?",
        "hi there kubi",
        "Hello there, how are you doing?",
        "Good evening",
        "hey",
        "hello!",
    ]
    for question in greetings:
        payload = client.post("/api/v1/chat/query", headers=h1, json={"profile_id": p1, "question": question}).json()
        assert payload["intent"] == "GREETING", (question, payload["intent"])
        assert payload["evidence_transaction_ids"] == []
        assert payload["limitations"] == []

    thanks = [
        "Thank you",
        "Thanks a lot!",
        "Thanks so much, Kubi",
        "ok thanks",
        "That's helpful",
        "I appreciate it",
        "much appreciated",
        "cheers",
    ]
    for question in thanks:
        payload = client.post("/api/v1/chat/query", headers=h1, json={"profile_id": p1, "question": question}).json()
        assert payload["intent"] == "THANKS", (question, payload["intent"])
        assert payload["evidence_transaction_ids"] == []

    # Exact matching still governs the capability command.
    capabilities = client.post("/api/v1/chat/query", headers=h1, json={"profile_id": p1, "question": "help"}).json()
    assert capabilities["intent"] == "CAPABILITIES"

    # A conversational prefix must not hijack a real financial question.
    spend = client.post("/api/v1/chat/query", headers=h1, json={
        "profile_id": p1, "question": "Hi, how much did I spend in 2025-03?",
    }).json()
    assert spend["intent"] == "MONTHLY_SUMMARY"
    assert spend["data"]["expense_paise"] == 36000


def test_merchant_ranking_questions_are_explicitly_unsupported(tmp_path):
    client, p1, _, h1, _ = _setup(tmp_path)

    questions = [
        "Which merchant did I spend the most at?",
        "Which merchant has the highest spending?",
        "Where did I spend the most?",
        "What is my most expensive merchant?",
        "Show the top merchants by spend.",
        "which merchant did i spend the least at",
    ]
    for question in questions:
        response = client.post("/api/v1/chat/query", headers=h1, json={"profile_id": p1, "question": question})
        assert response.status_code == 200, question
        payload = response.json()
        assert payload["intent"] == "UNSUPPORTED", (question, payload["intent"])
        assert "ranking" in payload["answer"].lower()
        assert payload["data"]["supported_examples"]
        assert payload["evidence_transaction_ids"] == []
        assert "BISTRO" not in payload["answer"]


def test_merchant_extraction_rejects_sentence_fragments(tmp_path):
    client, p1, _, h1, _ = _setup(tmp_path)

    fragment = client.post("/api/v1/chat/query", headers=h1, json={
        "profile_id": p1, "question": "How much did I spend at the place I visited the most?",
    }).json()
    assert fragment["intent"] == "MERCHANT_SPENDING"
    assert "Which merchant" in fragment["answer"]
    assert fragment["data"] == {}

    explicit = client.post("/api/v1/chat/query", headers=h1, json={
        "profile_id": p1, "question": "merchant: Bistro in 2025-03",
    }).json()
    assert explicit["intent"] == "MERCHANT_SPENDING"
    assert explicit["data"]["spend_paise"] == 25000

    specific = client.post("/api/v1/chat/query", headers=h1, json={
        "profile_id": p1, "question": "How much did I spend at Bistro in 2025-03?",
    }).json()
    assert specific["intent"] == "MERCHANT_SPENDING"
    assert specific["data"]["spend_paise"] == 25000


def test_supported_examples_are_period_and_merchant_neutral():
    from backend.app.chat_service import _SUPPORTED_EXAMPLES

    assert _SUPPORTED_EXAMPLES == [
        "How much did I spend?",
        "What was my income?",
        "Which category had highest expenses?",
        "What were my largest expenses?",
        "Show my recurring payments.",
        "What anomalies were detected?",
        "What does my expense forecast look like?",
    ]
    for example in _SUPPORTED_EXAMPLES:
        lowered = example.lower()
        assert "this month" not in lowered and "last month" not in lowered
        assert "swiggy" not in lowered


def test_supported_examples_match_frontend_chat_page():
    import re

    from backend.app.chat_service import _SUPPORTED_EXAMPLES

    chat_page = Path(__file__).resolve().parents[2] / "frontend" / "src" / "pages" / "Chat.jsx"
    if not chat_page.is_file():
        return
    source = chat_page.read_text(encoding="utf-8")
    block = re.search(r"const EXAMPLES = \[(.*?)\];", source, re.S)
    assert block is not None, "Chat.jsx no longer defines an EXAMPLES array"
    assert re.findall(r'"([^"]+)"', block.group(1)) == _SUPPORTED_EXAMPLES


def test_kubi_conversational_variants_never_return_a_blank_answer(tmp_path):
    client, p1, _, h1, _ = _setup(tmp_path)

    cases = [
        ("hi", "GREETING"),
        ("hello Kubi", "GREETING"),
        ("hi there", "GREETING"),
        ("good morning", "GREETING"),
        ("how are you?", "GREETING"),
        ("who are you?", "IDENTITY"),
        ("tell me about yourself", "IDENTITY"),
        ("what can you do?", "CAPABILITIES"),
        ("what can you do for me?", "CAPABILITIES"),
        ("thanks a lot", "THANKS"),
        ("got it thanks", "THANKS"),
        ("I", "CLARIFICATION"),
        ("I'm confused", "CLARIFICATION"),
    ]
    for question, expected_intent in cases:
        response = client.post("/api/v1/chat/query", headers=h1, json={"profile_id": p1, "question": question})
        assert response.status_code == 200, question
        payload = response.json()
        assert payload["intent"] == expected_intent, (question, payload["intent"])
        assert payload["answer"].strip(), question
        assert payload["evidence_transaction_ids"] == []
        assert payload["limitations"] == []


def test_kubi_conversational_turns_do_not_query_the_database():
    from backend.app.chat_service import answer_chat_query

    # No connection is supplied: a conversational turn must not reach SQL.
    for question in ("hello Kubi", "who are you?", "what can you do?", "thanks a lot", "I"):
        result = answer_chat_query(None, 1, question)
        assert result["answer"].strip(), question
        assert result["evidence_transaction_ids"] == []
