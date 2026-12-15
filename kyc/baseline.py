"""A plain rules engine, the kind many banks run today. The agent has to beat it."""
from datetime import date

from .case import Case
from .tools import Bank


def _day(s):
    return date.fromisoformat(s)


def review_rules(bank: Bank, customer_id: str) -> Case:
    c = bank.customers[customer_id]
    rows = bank.by_customer.get(customer_id, [])
    pol = bank.policy
    th = pol["cash_reporting_threshold_inr"]
    found = {}

    # structuring: 3+ cash deposits in [90%, 100%) of threshold within 7 days
    near = [t for t in rows if t["channel"] == "CASH" and t["direction"] == "credit"
            and 0.9 * th <= t["amount_inr"] < th]
    for t in near:
        window = [u for u in near if 0 <= (_day(u["date"]) - _day(t["date"])).days <= 7]
        if len(window) >= 3:
            found["structuring"] = sorted({u["id"] for u in window})
            break

    # rapid movement: credit >= 5 lakh, 80%+ of it out within 2 days
    for t in rows:
        if t["direction"] == "credit" and t["amount_inr"] >= 500_000:
            outs = [u for u in rows if u["direction"] == "debit"
                    and 0 <= (_day(u["date"]) - _day(t["date"])).days <= 2
                    and u["amount_inr"] >= 50_000]
            if sum(u["amount_inr"] for u in outs) >= 0.8 * t["amount_inr"]:
                found["rapid_movement"] = [t["id"]] + [u["id"] for u in outs]
                break

    # watchlist: rules engines usually match on name only -> false positives
    hits = [w for w in bank.watchlist if w["name"].lower() == c["name"].lower()]
    if hits:
        found["watchlist_match"] = [hits[0]["id"]]

    # profile mismatch: monthly credits > 3x declared income (ignores notes)
    credits = sum(t["amount_inr"] for t in rows if t["direction"] == "credit")
    if credits / 3 > 3 * c["declared_monthly_income_inr"]:
        big = [t["id"] for t in rows if t["direction"] == "credit"
               and t["amount_inr"] > 2 * c["declared_monthly_income_inr"]]
        found["profile_mismatch"] = big

    geo = [t["id"] for t in rows if t["counterparty_country"] in pol["high_risk_jurisdictions"]]
    if geo:
        found["high_risk_geo"] = geo

    return Case(customer_id=customer_id,
                recommendation="escalate" if found else "clear",
                typologies=found, rationale="rules engine", confidence=1.0)
