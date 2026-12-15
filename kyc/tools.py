"""Read-only access to the synthetic bank. These are the only things the agent
can look at. There is deliberately no tool to close, file or freeze anything:
the agent can only recommend, and a human decides."""
import json
from difflib import SequenceMatcher
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"


class Bank:
    def __init__(self, split="dev"):
        raw = json.loads((DATA / split / "bank.json").read_text())
        self.customers = {c["id"]: c for c in raw["customers"]}
        self.txns = raw["transactions"]
        self.watchlist = raw["watchlist"]
        self.policy = raw["policy"]
        self.by_customer = {}
        for t in self.txns:
            self.by_customer.setdefault(t["customer_id"], []).append(t)

    # ---- tools ----
    def get_customer_profile(self, customer_id: str) -> dict:
        c = self.customers.get(customer_id)
        return dict(c) if c else {"error": f"no customer {customer_id}"}

    def list_transactions(self, customer_id: str, min_amount_inr: int = 0,
                          channel: str = "") -> dict:
        if customer_id not in self.customers:
            return {"error": f"no customer {customer_id}"}
        rows = [t for t in self.by_customer.get(customer_id, [])
                if t["amount_inr"] >= min_amount_inr
                and (not channel or t["channel"].upper() == channel.upper())]
        return {"customer_id": customer_id, "count": len(rows),
                "transactions": [{k: v for k, v in t.items() if k != "customer_id"}
                                 for t in rows]}

    def account_summary(self, customer_id: str) -> dict:
        if customer_id not in self.customers:
            return {"error": f"no customer {customer_id}"}
        rows = self.by_customer.get(customer_id, [])
        credits = sum(t["amount_inr"] for t in rows if t["direction"] == "credit")
        debits = sum(t["amount_inr"] for t in rows if t["direction"] == "debit")
        months = 3
        return {"customer_id": customer_id, "transactions": len(rows),
                "total_credits_inr": credits, "total_debits_inr": debits,
                "avg_monthly_credits_inr": credits // months,
                "declared_monthly_income_inr":
                    self.customers[customer_id]["declared_monthly_income_inr"],
                "channels": sorted({t["channel"] for t in rows}),
                "counterparty_countries": sorted({t["counterparty_country"] for t in rows})}

    def screen_name(self, name: str) -> dict:
        """Fuzzy-match a name against the (fictional) watchlist. Returns
        candidates with date of birth, so a reviewer can rule out name twins."""
        def norm(x):
            return " ".join(sorted(x.lower().split()))
        hits = []
        for w in self.watchlist:
            score = max(SequenceMatcher(None, name.lower(), w["name"].lower()).ratio(),
                        SequenceMatcher(None, norm(name), norm(w["name"])).ratio())
            if score >= 0.85:
                hits.append({**w, "name_similarity": round(score, 2)})
        hits.sort(key=lambda h: -h["name_similarity"])
        return {"query": name, "candidates": hits}

    def get_policy(self) -> dict:
        return {
            **self.policy,
            "red_flags": {
                "structuring": "several cash deposits just under the reporting "
                               "threshold within a short period",
                "rapid_movement": "large credit moved out to other parties within "
                                  "about 48 hours (pass-through)",
                "watchlist_match": "customer matches a watchlist entry on name AND "
                                   "date of birth",
                "profile_mismatch": "credits far above declared income with no "
                                    "explanation on file",
                "high_risk_geo": "transfers to a high-risk jurisdiction",
            },
            "guidance": "Escalate when there is clear evidence of a red flag. Do "
                        "not escalate on a name match alone if the date of birth "
                        "differs, or on a large payment explained by notes on file.",
        }


TOOL_SPECS = [
    {"name": "get_customer_profile",
     "description": "KYC profile: name, date of birth, occupation, declared income, notes on file.",
     "input_schema": {"type": "object", "properties": {
         "customer_id": {"type": "string"}}, "required": ["customer_id"]}},
    {"name": "account_summary",
     "description": "Totals for the last 90 days: credits, debits, channels, counterparty countries.",
     "input_schema": {"type": "object", "properties": {
         "customer_id": {"type": "string"}}, "required": ["customer_id"]}},
    {"name": "list_transactions",
     "description": "Transactions for the customer, optionally filtered by minimum amount and channel (CASH, NEFT, RTGS, IMPS, UPI, SWIFT).",
     "input_schema": {"type": "object", "properties": {
         "customer_id": {"type": "string"},
         "min_amount_inr": {"type": "integer", "default": 0},
         "channel": {"type": "string", "default": ""}},
         "required": ["customer_id"]}},
    {"name": "screen_name",
     "description": "Screen a name against the watchlist. Compare date of birth before treating a hit as a match.",
     "input_schema": {"type": "object", "properties": {
         "name": {"type": "string"}}, "required": ["name"]}},
    {"name": "get_policy",
     "description": "The bank's red-flag policy and thresholds.",
     "input_schema": {"type": "object", "properties": {}}},
]


def call_tool(bank: Bank, name: str, args: dict) -> dict:
    fn = {"get_customer_profile": bank.get_customer_profile,
          "account_summary": bank.account_summary,
          "list_transactions": bank.list_transactions,
          "screen_name": bank.screen_name,
          "get_policy": bank.get_policy}.get(name)
    if fn is None:
        return {"error": f"unknown tool {name}"}
    try:
        return fn(**args)
    except TypeError as e:
        return {"error": f"bad arguments: {e}"}
