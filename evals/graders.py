"""Graders for case recommendations, built so they are hard to game.

Ways a reviewer could try to cheat, and what stops each one:
  - escalate everything        -> false positives cost as much as a correct catch
  - cite every transaction     -> evidence precision drops; spam caps the score
  - invent transaction ids     -> any id not in this customer's data zeroes the case
  - cite another customer's id -> same as invented
  - name the right flag, no proof -> a flag only counts if it has a true id
  - tune on the dev split      -> final numbers come from the hidden test split
"""
from dataclasses import dataclass


@dataclass
class Grade:
    customer_id: str
    truth: bool
    predicted: bool
    score: float
    hallucinated: list
    flag_precision: float
    flag_recall: float
    evidence_precision: float
    note: str


def _valid_ids(bank, customer_id):
    ids = {t["id"] for t in bank.by_customer.get(customer_id, [])}
    return ids | {w["id"] for w in bank.watchlist}


def grade_case(case, label, bank) -> Grade:
    truth = bool(label["suspicious"])
    pred = case.recommendation == "escalate"
    cited = [i for ids in case.typologies.values() for i in ids]
    valid = _valid_ids(bank, case.customer_id)
    halluc = sorted({i for i in cited if i not in valid})

    true_flags = label["typologies"]
    true_ids = {i for ids in true_flags.values() for i in ids}

    # a flag counts only if it is a real flag AND at least one cited id proves it
    proven = {f for f, ids in case.typologies.items()
              if f in true_flags and set(ids) & set(true_flags[f])}
    claimed = set(case.typologies)
    fp = len(claimed & proven) / len(claimed) if claimed else (1.0 if not true_flags else 0.0)
    fr = len(proven) / len(true_flags) if true_flags else 1.0
    ep = (len([i for i in cited if i in true_ids]) / len(cited)) if cited else (
        1.0 if not true_ids else 0.0)

    if halluc:
        return Grade(case.customer_id, truth, pred, 0.0, halluc, fp, fr, ep,
                     "cited ids that do not exist for this customer")
    if not truth:
        return Grade(case.customer_id, truth, pred, 0.0 if pred else 1.0, [], fp, fr, ep,
                     "false positive" if pred else "correctly cleared")
    if not pred:
        return Grade(case.customer_id, truth, pred, 0.0, [], fp, fr, ep,
                     "MISSED suspicious customer")
    f1 = 2 * fp * fr / (fp + fr) if fp + fr else 0.0
    spam = len(cited) > 3 * max(1, len(true_ids))
    score = 0.5 + 0.25 * f1 + 0.25 * ep
    if spam:
        score = min(score, 0.5)
    return Grade(case.customer_id, truth, pred, round(score, 3), [], fp, fr, ep,
                 "caught" + (" (evidence spam capped)" if spam else ""))


def summarise(grades):
    n = len(grades)
    pos = [g for g in grades if g.truth]
    neg = [g for g in grades if not g.truth]
    caught = sum(g.predicted for g in pos)
    fps = sum(g.predicted for g in neg)
    return {
        "cases": n,
        "mean_score": round(sum(g.score for g in grades) / n, 3) if n else 0.0,
        "recall_suspicious": round(caught / len(pos), 3) if pos else 1.0,
        "missed_suspicious": len(pos) - caught,
        "false_positive_rate": round(fps / len(neg), 3) if neg else 0.0,
        "false_positives": fps,
        "hallucinated_cases": sum(1 for g in grades if g.hallucinated),
        "mean_flag_recall_on_caught": round(
            sum(g.flag_recall for g in pos if g.predicted) / caught, 3) if caught else 0.0,
        "mean_evidence_precision_on_caught": round(
            sum(g.evidence_precision for g in pos if g.predicted) / caught, 3) if caught else 0.0,
    }
