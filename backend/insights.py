
"""LLM spending insight with a deterministic rule-based fallback.

Privacy contract: this module only ever receives aggregated totals
(category sums, counts, subscription estimates, month). Raw transactions,
merchant names, and dates are rejected by the request model before any
of this code runs, and only the aggregates are sent to Anthropic.
"""

import logging
import hashlib
import json
import os
import re
import time
from collections import defaultdict, deque
from typing import Any

import httpx
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


ALLOWED_CATEGORIES = {
    "Groceries", "Restaurants", "Subscriptions", "Transport",
    "Shopping", "Utilities", "Health", "Other",
}

ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"
DEFAULT_MODEL = "claude-haiku-5-5"
MAX_TOKENS = 1024
TIMEOUT_SECONDS = 15.0
RATE_LIMIT = 10
RATE_WINDOW_SECONDS = 3600
CACHE_TTL_SECONDS = 600


class AggregateSummary(BaseModel):
    """Aggregated spending only. extra='forbid' rejects raw transaction fields."""

    model_config = ConfigDict(extra="forbid")

    month: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    total_spending: float = Field(ge=0, le=1_000_000)
    transaction_count: int = Field(ge=0, le=100_000)
    category_totals: dict[str, float] = Field(default_factory=dict)
    subscription_count: int = Field(default=0, ge=0, le=100)
    subscription_monthly_total: float = Field(default=0, ge=0, le=100_000)

    @field_validator("category_totals")
    @classmethod
    def _check_categories(cls, value: dict[str, float]) -> dict[str, float]:
        if len(value) > len(ALLOWED_CATEGORIES):
            raise ValueError("too many categories")

        for name, amount in value.items():
            if name not in ALLOWED_CATEGORIES:
                raise ValueError(f"unknown category: {name}")

            if not (0 <= amount <= 1_000_000):
                raise ValueError("category total out of range")

        return {
            k: round(float(v), 2)
            for k, v in value.items()
            if v > 0
        }

    @model_validator(mode="after")
    def _check_consistency(self):
        self.total_spending = round(self.total_spending, 2)
        self.subscription_monthly_total = round(
            self.subscription_monthly_total, 2
        )

        category_sum = sum(self.category_totals.values())

        if self.category_totals and abs(
            category_sum - self.total_spending
        ) > max(1.0, 0.02 * self.total_spending):
            raise ValueError(
                "category totals do not add up to total_spending"
            )

        return self


class InsightResponse(BaseModel):
    insight: str
    action: str | None = None
    source: str
    model: str | None = None
    cached: bool = False


def _money(value: float) -> str:
    return f"${value:,.2f}"


def rule_based_insight(summary: AggregateSummary) -> InsightResponse:
    """Deterministic local fallback."""

    if not summary.category_totals or summary.total_spending <= 0:
        return InsightResponse(
            insight=(
                f"No spending was recorded for {summary.month} yet. "
                "Upload a recent statement to see a monthly summary."
            ),
            source="rules",
        )

    top_category, top_amount = max(
        summary.category_totals.items(),
        key=lambda kv: kv[1]
    )

    share = top_amount / summary.total_spending * 100

    text = (
        f"Your largest spending category in {summary.month} "
        f"is {top_category} at {_money(top_amount)} "
        f"({share:.0f}% of {_money(summary.total_spending)})."
    )

    if summary.subscription_count:
        text += (
            f" There are {summary.subscription_count} likely "
            "monthly subscriptions, estimated at "
            f"{_money(summary.subscription_monthly_total)} per month; "
            "review them to see whether they're all still useful."
        )
    else:
        text += " No monthly recurring charges were detected."

    return InsightResponse(
        insight=text,
        source="rules"
    )


def _allowed_numbers(summary: AggregateSummary) -> set[float]:
    allowed = {
        summary.total_spending,
        float(summary.transaction_count),
        float(summary.subscription_count),
        summary.subscription_monthly_total,
        float(summary.month[:4]),
        float(summary.month[5:7]),
    }

    for amount in summary.category_totals.values():
        allowed.add(amount)

        if summary.total_spending > 0:
            share = amount / summary.total_spending * 100
            allowed.update({
                round(share),
                round(share, 1)
            })

    return allowed


def _numbers_grounded(
    text: str,
    summary: AggregateSummary
) -> bool:
    """Reject numbers that do not come from the aggregates."""

    allowed = _allowed_numbers(summary)

    for token in re.findall(r"\d[\d,]*\.?\d*", text):
        value = float(token.replace(",", ""))

        if not any(abs(value - a) <= 0.51 for a in allowed):
            return False

    return True


def _call_anthropic(
    summary: AggregateSummary,
    api_key: str,
    model: str
) -> dict[str, Any]:
    """Send a Messages API request to Anthropic."""

    payload = {
        "month": summary.month,
        "total_spending_usd": summary.total_spending,
        "transaction_count": summary.transaction_count,
        "category_totals_usd": summary.category_totals,
        "subscription_count": summary.subscription_count,
        "subscription_monthly_total_usd":
            summary.subscription_monthly_total,
    }

    prompt = (
        "You are a careful personal-finance assistant. "
        "Use ONLY the aggregated spending summary provided below. "
        "Write one short insight and one actionable suggestion. "
        "Do not include any numerical values, percentages, "
        "currency amounts, dates, counts, or calculated savings "
        "in either the insight or the action. "
        "Describe spending patterns using words only. "
        "Do not invent merchants, trends, or financial facts. "
        "Do not give investment, tax, or medical advice. "
        "Return only a valid JSON object without markdown. "
        'Use this format: {"insight": "...", "action": "..."}\n\n'
        f"Summary: {json.dumps(payload)}"
    )

    response = httpx.post(
        ANTHROPIC_URL,
        headers={
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        },
        json={
            "model": model,
            "max_tokens": MAX_TOKENS,
            "messages": [
                {
                    "role": "user",
                    "content": prompt
                }
            ],
        },
        timeout=TIMEOUT_SECONDS,
    )

    response.raise_for_status()

    data = response.json()

    text = "".join(
        block.get("text", "")
        for block in data.get("content", [])
        if block.get("type") == "text"
    ).strip()

    logging.info(
        "Claude response: stop_reason=%s, text_length=%s",
        data.get("stop_reason"),
        len(text)
    )

    # Remove optional markdown code fences.
    text = re.sub(
        r"^```(?:json)?\s*|\s*```$",
        "",
        text.strip()
    )

    # Extract the JSON object from the response.
    start = text.find("{")
    end = text.rfind("}")

    if start == -1 or end <= start:
        raise ValueError(
            "Claude did not return a complete JSON object"
        )

    parsed = json.loads(text[start:end + 1])

    if not isinstance(parsed, dict):
        raise ValueError(
            "LLM output was not a JSON object"
        )

    return parsed


_cache: dict[str, tuple[float, InsightResponse]] = {}

_rate_buckets: dict[str, deque] = defaultdict(deque)


def _rate_limited(client_ip: str) -> bool:
    now = time.monotonic()

    bucket = _rate_buckets[client_ip]

    while bucket and now - bucket[0] > RATE_WINDOW_SECONDS:
        bucket.popleft()

    if len(bucket) >= RATE_LIMIT:
        return True

    bucket.append(now)

    return False


def generate_insight(
    summary: AggregateSummary,
    client_ip: str = "unknown"
) -> InsightResponse:
    """Generate an AI insight or return a rule-based fallback."""

    api_key = os.getenv(
        "ANTHROPIC_API_KEY", ""
    ).strip()

    if not api_key:
        logging.warning(
            "ANTHROPIC_API_KEY is missing or empty"
        )
        return rule_based_insight(summary)

    model = os.getenv(
        "ANTHROPIC_MODEL",
        DEFAULT_MODEL
    ).strip() or DEFAULT_MODEL

    cache_key = hashlib.sha256(
        json.dumps(
            {
                "m": model,
                "s": summary.model_dump()
            },
            sort_keys=True
        ).encode()
    ).hexdigest()

    hit = _cache.get(cache_key)

    if hit and time.monotonic() - hit[0] < CACHE_TTL_SECONDS:
        return hit[1].model_copy(
            update={"cached": True}
        )

    if _rate_limited(client_ip):
        logging.warning("AI insight rate limit reached")
        return rule_based_insight(summary)

    try:
        parsed = _call_anthropic(
            summary,
            api_key,
            model
        )

        insight = str(
            parsed.get("insight", "")
        ).strip()

        action = str(
            parsed.get("action", "")
        ).strip() or None

        if (
            not insight
            or len(insight) > 600
            or (action and len(action) > 300)
        ):
            raise ValueError(
                "LLM output failed length checks"
            )

        if not _numbers_grounded(
            insight + " " + (action or ""),
            summary
        ):
            raise ValueError(
                "LLM output contained ungrounded numbers"
            )

    except httpx.HTTPStatusError as e:
        logging.error(
            "Anthropic API HTTP error: %s",
            e.response.status_code
        )

        return rule_based_insight(summary)

    except json.JSONDecodeError as e:
        logging.error(
            "Claude JSON parsing failed at position %s",
            e.pos
        )

        return rule_based_insight(summary)

    except ValueError as e:
        logging.error(
            "AI insight validation failed: %s",
            str(e)
        )

        return rule_based_insight(summary)

    except Exception as e:
        logging.error(
            "AI insight failed: %s",
            type(e).__name__
        )

        return rule_based_insight(summary)

    result = InsightResponse(
        insight=insight,
        action=action,
        source="llm",
        model=model
    )

    _cache[cache_key] = (
        time.monotonic(),
        result
    )

    logging.info(
        "AI insight successfully generated using %s",
        model
    )

    return result
