import pytest
from fastapi.testclient import TestClient

from backend import insights
from backend.main import app

client = TestClient(app)

SUMMARY = {
    "month": "2026-12",
    "total_spending": 230.91,
    "transaction_count": 8,
    "category_totals": {"Groceries": 121.09, "Shopping": 43.18, "Subscriptions": 27.48,
                        "Transport": 21.30, "Restaurants": 17.86},
    "subscription_count": 3,
    "subscription_monthly_total": 37.47,
}


@pytest.fixture(autouse=True)
def _clean_state(monkeypatch):
    insights._cache.clear()
    insights._rate_buckets.clear()
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_MODEL", raising=False)


def test_no_key_falls_back_to_rules():
    r = client.post("/api/insights/llm", json=SUMMARY)
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "rules"
    assert "Groceries" in body["insight"]


def test_llm_success_path(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-real")
    seen = {}

    def fake_call(summary, api_key, model):
        seen["model"] = model
        return {"insight": "Groceries are your biggest category at $121.09, about 52% of $230.91.",
                "action": "Review the 3 subscriptions totaling $37.47 before they renew."}

    monkeypatch.setattr(insights, "_call_anthropic", fake_call)
    r = client.post("/api/insights/llm", json=SUMMARY)
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "llm"
    assert body["model"] == seen["model"]
    assert body["action"].startswith("Review")


def test_api_error_falls_back_to_rules(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-real")

    def boom(summary, api_key, model):
        raise RuntimeError("provider down")

    monkeypatch.setattr(insights, "_call_anthropic", boom)
    r = client.post("/api/insights/llm", json=SUMMARY)
    assert r.status_code == 200
    assert r.json()["source"] == "rules"


def test_ungrounded_numbers_fall_back(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-real")
    monkeypatch.setattr(insights, "_call_anthropic", lambda s, k, m: {
        "insight": "You spent $9,999 on groceries and could save $500 easily.",
        "action": "Cancel everything."})
    r = client.post("/api/insights/llm", json=SUMMARY)
    assert r.json()["source"] == "rules"


def test_raw_transaction_fields_rejected():
    payload = {**SUMMARY, "transactions": [{"merchant": "NETFLIX", "date": "2026-12-07", "amount": 15.49}]}
    assert client.post("/api/insights/llm", json=payload).status_code == 422
    payload = {**SUMMARY, "merchant": "NETFLIX"}
    assert client.post("/api/insights/llm", json=payload).status_code == 422


def test_oversized_and_invalid_payloads_rejected():
    assert client.post("/api/insights/llm", json={**SUMMARY, "total_spending": 10**9}).status_code == 422
    assert client.post("/api/insights/llm", json={**SUMMARY, "month": "Dec 2026"}).status_code == 422
    assert client.post("/api/insights/llm", json={**SUMMARY, "category_totals": {"Casino": 10}}).status_code == 422
    # Category totals that don't add up to the total are inconsistent aggregates.
    assert client.post("/api/insights/llm", json={**SUMMARY, "total_spending": 10}).status_code == 422


def test_cache_and_rate_limit(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-real")
    calls = {"n": 0}

    def fake_call(summary, api_key, model):
        calls["n"] += 1
        return {"insight": "Groceries lead at $121.09 of $230.91.", "action": "Check subscriptions."}

    monkeypatch.setattr(insights, "_call_anthropic", fake_call)
    first = client.post("/api/insights/llm", json=SUMMARY).json()
    second = client.post("/api/insights/llm", json=SUMMARY).json()
    assert first["cached"] is False and second["cached"] is True
    assert calls["n"] == 1  # identical aggregates served from cache, no second API call
