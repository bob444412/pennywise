import csv
import io
import os
import re
from collections import Counter
from datetime import date
from typing import Any

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from backend.insights import AggregateSummary, InsightResponse, generate_insight

app = FastAPI(title="Pennywise API", version="0.1.0")
_cors_origins = [o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials="*" not in _cors_origins,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

DATABASE_URL = os.getenv("DATABASE_URL")
engine = None
transactions_table = None

if DATABASE_URL:
    from sqlalchemy import Column, Date, Float, Integer, MetaData, String, Table, create_engine

    # Render/Heroku hand out postgres:// URLs; SQLAlchemy + psycopg need the driver spelled out.
    _db_url = DATABASE_URL
    if _db_url.startswith("postgres://"):
        _db_url = "postgresql+psycopg://" + _db_url[len("postgres://"):]
    elif _db_url.startswith("postgresql://"):
        _db_url = "postgresql+psycopg://" + _db_url[len("postgresql://"):]
    engine = create_engine(_db_url, pool_pre_ping=True)
    metadata = MetaData()
    transactions_table = Table(
        "transactions", metadata,
        Column("id", Integer, primary_key=True),
        Column("date", Date, nullable=False),
        Column("merchant", String(255), nullable=False),
        Column("amount", Float, nullable=False),
        Column("category", String(80), nullable=False),
        Column("source_file", String(255), nullable=True),
    )
    try:
        metadata.create_all(engine)
    except Exception:  # DB unreachable at boot: keep serving analysis without persistence.
        engine = None
        transactions_table = None


# Ordered by preference: the first candidate present in the CSV wins.
DATE_COLUMNS = ("transaction date", "posted date", "posting date", "date")
MERCHANT_COLUMNS = ("merchant", "description", "payee", "name", "transaction", "memo")
AMOUNT_COLUMNS = ("amount", "transaction amount", "debit", "withdrawal", "charge")
CREDIT_COLUMNS = ("credit", "deposit")
# Rows that are money in, not spending, whatever sign convention the bank uses.
INCOME_MARKERS = ("payroll", "direct deposit", "salary", "refund", "interest payment",
                  "payment received", "transfer from", "venmo cashout", "zelle from")


def normalize_header(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip().lower().replace("_", " "))


def choose_column(headers: list[str], candidates: tuple[str, ...]) -> str | None:
    normalized = {normalize_header(header): header for header in headers}
    for candidate in candidates:
        if candidate in normalized:
            return normalized[candidate]
    return None


def parse_date(value: str) -> str | None:
    value = (value or "").strip()
    for fmt in ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y/%m/%d",
                "%m/%d/%Y", "%m/%d/%y", "%m-%d-%Y", "%d/%m/%Y",
                "%b %d, %Y", "%B %d, %Y", "%d %b %Y"):
        try:
            from datetime import datetime
            return datetime.strptime(value, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def categorize(merchant: str) -> str:
    name = merchant.lower()
    rules = [
        ("Subscriptions", ("netflix", "spotify", "hulu", "disney", "max.com", "adobe", "icloud", "openai", "youtube premium", "prime video", "amazon prime", "gym")),
        ("Groceries", ("whole foods", "trader joe", "jewel", "kroger", "aldi", "costco", "safeway", "grocery", "market")),
        ("Restaurants", ("restaurant", "cafe", "coffee", "starbucks", "sweetgreen", "chipotle", "doordash", "grubhub", "ubereats", "uber eats", "pizza")),
        ("Transport", ("uber", "lyft", "transit", "cta", "parking", "gas station", "shell", "chevron")),
        ("Shopping", ("target", "amazon", "walmart", "sephora", "ulta", "store")),
        ("Utilities", ("electric", "comcast", "internet", "phone bill", "water utility")),
        ("Health", ("pharmacy", "cvs", "walgreens", "hospital", "clinic")),
    ]
    for category, keywords in rules:
        if any(keyword in name for keyword in keywords):
            return category
    return "Other"


def parse_csv(content: bytes) -> list[dict[str, Any]]:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HTTPException(status_code=400, detail="Please upload a UTF-8 CSV file.") from exc
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise HTTPException(status_code=400, detail="The CSV needs a header row.")
    date_col = choose_column(reader.fieldnames, DATE_COLUMNS)
    merchant_col = choose_column(reader.fieldnames, MERCHANT_COLUMNS)
    amount_col = choose_column(reader.fieldnames, AMOUNT_COLUMNS)
    credit_col = choose_column(reader.fieldnames, CREDIT_COLUMNS)
    if not date_col or not merchant_col or not amount_col:
        raise HTTPException(status_code=400, detail="Could not identify date, merchant/description, and amount columns. Try headers like Date, Description, Amount.")

    rows: list[dict[str, Any]] = []
    for row in reader:
        merchant = (row.get(merchant_col) or "").strip()
        if any(marker in merchant.lower() for marker in INCOME_MARKERS):
            continue
        # Separate Debit/Credit exports: a filled Credit cell means money in.
        if credit_col and (row.get(credit_col) or "").strip() not in ("", "0", "0.00"):
            continue
        parsed_date = parse_date(row.get(date_col, ""))
        raw_amount = (row.get(amount_col) or "").strip().replace("$", "").replace(",", "").replace("(", "-").replace(")", "")
        try:
            amount = abs(float(raw_amount))
        except ValueError:
            continue
        if merchant and parsed_date and amount > 0:
            rows.append({"date": parsed_date, "merchant": merchant[:255], "amount": round(amount, 2), "category": categorize(merchant)})
    if not rows:
        raise HTTPException(status_code=400, detail="No valid spending transactions were found. Check the date and amount formats.")
    return rows


@app.get("/health")
@app.get("/api/health")
def health():
    return {"status": "ok", "database_connected": engine is not None, "insights": "local"}


@app.post("/api/analyze")
async def analyze(file: UploadFile = File(...)):
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="Upload a .csv file.")
    content = await file.read()
    if len(content) > 5_000_000:
        raise HTTPException(status_code=413, detail="CSV must be smaller than 5 MB.")
    rows = parse_csv(content)
    if engine is not None:
        from sqlalchemy import insert
        with engine.begin() as connection:
            connection.execute(insert(transactions_table), [{**row, "date": date.fromisoformat(row["date"]), "source_file": file.filename[:255]} for row in rows])
    return {"transactions": rows, "count": len(rows), "database_saved": engine is not None}


@app.post("/api/insights/llm", response_model=InsightResponse)
def llm_insight(summary: AggregateSummary, request: Request):
    """AI insight from aggregated totals only; rule-based fallback without a key.

    The request model forbids raw transaction fields, so merchants/dates can
    never reach the LLM provider through this endpoint.
    """
    client_ip = request.client.host if request.client else "unknown"
    return generate_insight(summary, client_ip=client_ip)


