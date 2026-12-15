"""Score a reviewer on a split.

    python -m evals.run_eval --reviewer rules  --split dev
    python -m evals.run_eval --reviewer claude --split dev  --limit 10
    python -m evals.run_eval --reviewer claude --split test       # final numbers

Writes results/<reviewer>_<split>.json and prints a summary.
"""
import argparse
import json
from dataclasses import asdict
from pathlib import Path

from kyc.baseline import review_rules
from kyc.case import Case
from kyc.tools import DATA, Bank

from .graders import grade_case, summarise


def load_labels(split):
    return json.loads((DATA / split / "labels.json").read_text())


def reviewer_fn(name, bank, split, model=None, verbose=False):
    if name == "rules":
        return lambda cid: review_rules(bank, cid)
    if name == "claude":
        from kyc.agent import DEFAULT_MODEL, review_customer
        m = model or DEFAULT_MODEL

        def run(cid):
            try:
                return review_customer(cid, split=split, bank=bank, model=m, verbose=verbose)
            except Exception as e:   # network, auth, rate limit
                return Case.failed(cid, f"{type(e).__name__}: {e}")
        return run
    raise SystemExit(f"unknown reviewer {name}")


def evaluate(reviewer, split, limit=None, model=None, verbose=False):
    bank = Bank(split)
    labels = load_labels(split)
    ids = sorted(labels)[:limit] if limit else sorted(labels)
    review = reviewer_fn(reviewer, bank, split, model, verbose)
    cases, grades = [], []
    for cid in ids:
        case = review(cid)
        g = grade_case(case, labels[cid], bank)
        cases.append(case)
        grades.append(g)
        flag = "OK " if g.score >= 0.75 or (not g.truth and g.score == 1) else "-- "
        print(f"{flag}{cid}  truth={'S' if g.truth else '.'}  pred={case.recommendation:8s}"
              f"  score={g.score:.2f}  {g.note}")
    s = summarise(grades)
    out = Path("results")
    out.mkdir(exist_ok=True)
    (out / f"{reviewer}_{split}.json").write_text(json.dumps(
        {"summary": s, "cases": [asdict(c) for c in cases],
         "grades": [asdict(g) for g in grades]}, indent=1))
    return s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reviewer", default="rules", choices=["rules", "claude"])
    ap.add_argument("--split", default="dev", choices=["dev", "test"])
    ap.add_argument("--limit", type=int)
    ap.add_argument("--model")
    ap.add_argument("--verbose", action="store_true")
    a = ap.parse_args()
    s = evaluate(a.reviewer, a.split, a.limit, a.model, a.verbose)
    print("\nSUMMARY")
    for k, v in s.items():
        print(f"  {k:36s} {v}")


if __name__ == "__main__":
    main()
