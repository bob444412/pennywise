import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend.main import app, categorize, parse_csv, parse_date

client = TestClient(app)
SAMPLE = b"""Date,Description,Amount
2026-12-01,NETFLIX.COM,-15.49
2026-12-02,WHOLE FOODS MARKET,68.42
2026-12-03,PAYROLL DIRECT DEPOSIT,2000.00
2026-12-04,UBER EATS,-20.00
bad,row,xyz
2026-12-05,SPOTIFY USA,(11.99)
"""

def test_health():
    for path in ("/health", "/api/health"):
        r = client.get(path)
        assert r.status_code == 200 and r.json()["status"] == "ok"

def test_parse_csv_skips_income_and_bad_rows():
    rows = parse_csv(SAMPLE)
    merchants = [r["merchant"] for r in rows]
    assert "PAYROLL DIRECT DEPOSIT" not in merchants
    assert len(rows) == 4
    assert all(r["amount"] > 0 for r in rows)  # signs normalized to spending

def test_parse_csv_parenthesized_amount_and_categories():
    rows = {r["merchant"]: r for r in parse_csv(SAMPLE)}
    assert rows["SPOTIFY USA"]["amount"] == 11.99
    assert rows["UBER EATS"]["category"] == "Restaurants"
    assert rows["WHOLE FOODS MARKET"]["category"] == "Groceries"

def test_parse_csv_debit_credit_columns():
    csv = b"Transaction Date,Merchant,Debit,Credit\n12/01/2026,Target,43.18,\n12/02/2026,Refund Store,,10.00\n"
    rows = parse_csv(csv)
    assert [r["merchant"] for r in rows] == ["Target"]

def test_parse_csv_rejects_missing_columns():
    with pytest.raises(HTTPException) as e:
        parse_csv(b"Foo,Bar\n1,2\n")
    assert e.value.status_code == 400

def test_parse_csv_rejects_non_utf8_and_empty():
    for bad in (b"\xff\xfe\x00bad", b"", b"Date,Description,Amount\n"):
        with pytest.raises(HTTPException):
            parse_csv(bad)

@pytest.mark.parametrize("raw,expected", [
    ("2026-12-01", "2026-12-01"), ("12/01/2026", "2026-12-01"),
    ("2026/12/01", "2026-12-01"), ("Dec 1, 2026", "2026-12-01"),
    ("2026-12-01T10:30:00", "2026-12-01"), ("not a date", None), ("", None),
])
def test_parse_date(raw, expected):
    assert parse_date(raw) == expected

@pytest.mark.parametrize("merchant,category", [
    ("NETFLIX.COM", "Subscriptions"), ("AMAZON PRIME", "Subscriptions"),
    ("TRADER JOE S", "Groceries"), ("STARBUCKS", "Restaurants"),
    ("UBER TRIP", "Transport"), ("TARGET", "Shopping"),
    ("COMCAST INTERNET", "Utilities"), ("CVS PHARMACY", "Health"),
    ("SOME RANDOM SHOP", "Other"),
])
def test_categorize(merchant, category):
    assert categorize(merchant) == category

def test_upload_endpoint():
    r = client.post("/api/analyze", files={"file": ("sample.csv", SAMPLE, "text/csv")})
    assert r.status_code == 200
    body = r.json()
    assert body["count"] == 4 and body["database_saved"] is False

def test_upload_rejects_non_csv_and_bad_csv():
    assert client.post("/api/analyze", files={"file": ("x.txt", b"hi", "text/plain")}).status_code == 400
    assert client.post("/api/analyze", files={"file": ("x.csv", b"a,b\n1,2\n", "text/csv")}).status_code == 400
