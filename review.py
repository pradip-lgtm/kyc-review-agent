"""Human-in-the-loop review: Claude investigates and recommends; you decide.

    python review.py DC004            # review one customer
    python review.py --queue 5        # the first 5 customers in the dev split

Every decision is appended to results/decisions.jsonl with both the agent's
recommendation and the human's final call, so agreement can be measured later.
"""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from kyc.agent import review_customer
from kyc.tools import Bank


def show(case):
    print(f"\nCustomer {case.customer_id}")
    print(f"  Agent recommends: {case.recommendation.upper()}  "
          f"(confidence {case.confidence:.2f}, {case.tool_calls} tool calls)")
    for flag, ids in case.typologies.items():
        print(f"  - {flag}: {', '.join(ids)}")
    print(f"  Why: {case.rationale}")


def decide(case):
    while True:
        a = input("  Your decision - [e]scalate, [c]lear, [s]kip: ").strip().lower()
        if a in ("e", "c", "s"):
            break
    if a == "s":
        return None
    note = input("  Note for the file (optional): ").strip()
    return {"time": datetime.now(timezone.utc).isoformat(),
            "customer_id": case.customer_id,
            "agent": case.recommendation, "agent_flags": case.typologies,
            "human": "escalate" if a == "e" else "clear",
            "agreed": (a == "e") == (case.recommendation == "escalate"),
            "note": note}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("customer_id", nargs="?")
    ap.add_argument("--queue", type=int)
    ap.add_argument("--split", default="dev")
    a = ap.parse_args()
    bank = Bank(a.split)
    ids = [a.customer_id] if a.customer_id else sorted(bank.customers)[:a.queue or 5]
    log = Path("results")
    log.mkdir(exist_ok=True)
    for cid in ids:
        case = review_customer(cid, split=a.split, bank=bank)
        show(case)
        d = decide(case)
        if d:
            with open(log / "decisions.jsonl", "a") as f:
                f.write(json.dumps(d) + "\n")


if __name__ == "__main__":
    main()
