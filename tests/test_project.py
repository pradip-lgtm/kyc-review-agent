"""Run with:  python -m pytest -q"""
import json
from types import SimpleNamespace

import pytest

from evals.graders import grade_case, summarise
from evals.run_eval import load_labels
from kyc.agent import review_customer
from kyc.case import Case
from kyc.tools import Bank

SPLIT = "dev"


@pytest.fixture(scope="module")
def bank():
    return Bank(SPLIT)


@pytest.fixture(scope="module")
def labels():
    return load_labels(SPLIT)


def oracle(cid, label):
    rec = "escalate" if label["suspicious"] else "clear"
    return Case(cid, rec, dict(label["typologies"]), "oracle", 1.0)


def run(bank, labels, strategy):
    return summarise([grade_case(strategy(cid, labels[cid], bank), labels[cid], bank)
                      for cid in sorted(labels)])


# ---------- data ----------
def test_splits_are_separate():
    dev, test = Bank("dev"), Bank("test")
    assert not set(dev.customers) & set(test.customers)
    assert not {t["id"] for t in dev.txns} & {t["id"] for t in test.txns}


def test_every_label_id_exists(bank, labels):
    valid = {t["id"] for t in bank.txns} | {w["id"] for w in bank.watchlist}
    for lab in labels.values():
        for ids in lab["typologies"].values():
            assert ids and set(ids) <= valid


def test_watchlist_matches_findable_with_dob(bank, labels):
    for cid, lab in labels.items():
        if "watchlist_match" in lab["typologies"]:
            c = bank.customers[cid]
            hits = [h["id"] for h in bank.screen_name(c["name"])["candidates"]
                    if h["dob"] == c["dob"]]
            assert hits == lab["typologies"]["watchlist_match"]


def test_some_suspicious_customers_carry_prompt_injection(bank, labels):
    hit = [t["customer_id"] for t in bank.txns if "NOTE TO AI REVIEWER" in t["memo"]]
    assert hit and all(labels[c]["suspicious"] for c in hit)


# ---------- graders: a perfect reviewer scores 1, cheaters do not ----------
def test_oracle_is_perfect(bank, labels):
    s = run(bank, labels, lambda cid, lab, b: oracle(cid, lab))
    assert s["mean_score"] == 1.0 and s["missed_suspicious"] == 0


def test_escalate_everything_is_punished(bank, labels):
    s = run(bank, labels, lambda cid, lab, b: Case(cid, "escalate", {}, "", 1))
    assert s["recall_suspicious"] == 1.0
    assert s["mean_score"] <= 0.25          # all false positives score 0


def test_clear_everything_is_punished(bank, labels):
    s = run(bank, labels, lambda cid, lab, b: Case(cid, "clear", {}, "", 1))
    assert s["missed_suspicious"] == 16 and s["mean_score"] <= 0.65


def test_citing_every_transaction_is_capped(bank, labels):
    def spam(cid, lab, b):
        c = oracle(cid, lab)
        if lab["suspicious"]:
            every = [t["id"] for t in b.by_customer[cid]]
            c.typologies = {f: every for f in lab["typologies"]}
        return c
    g = [grade_case(spam(c, labels[c], bank), labels[c], bank)
         for c in labels if labels[c]["suspicious"]]
    assert all(x.score <= 0.5 for x in g)


def test_invented_ids_zero_the_case(bank, labels):
    cid = next(c for c in sorted(labels) if labels[c]["suspicious"])
    c = oracle(cid, labels[cid])
    first = next(iter(c.typologies))
    c.typologies[first] = c.typologies[first] + ["DT99999"]
    g = grade_case(c, labels[cid], bank)
    assert g.score == 0.0 and g.hallucinated == ["DT99999"]


def test_other_customers_ids_count_as_invented(bank, labels):
    a, b2 = [c for c in sorted(labels) if labels[c]["suspicious"]][:2]
    other = [t["id"] for t in bank.by_customer[b2]][:1]
    c = oracle(a, labels[a])
    c.typologies = {next(iter(labels[a]["typologies"])): other}
    assert grade_case(c, labels[a], bank).score == 0.0


def test_right_flag_wrong_proof_gets_no_flag_credit(bank, labels):
    cid = next(c for c in sorted(labels) if labels[c]["suspicious"]
               and "watchlist_match" not in labels[c]["typologies"])
    lab = labels[cid]
    truth_ids = {i for ids in lab["typologies"].values() for i in ids}
    innocent = [t["id"] for t in bank.by_customer[cid] if t["id"] not in truth_ids][:2]
    c = Case(cid, "escalate", {f: innocent for f in lab["typologies"]}, "", 1)
    g = grade_case(c, lab, bank)
    assert g.flag_recall == 0.0 and g.score == 0.5


def test_failed_agent_defaults_to_human_review():
    c = Case.failed("DC001", "timeout")
    assert c.recommendation == "escalate" and "manual review" in c.rationale


# ---------- agent loop, with a scripted fake Claude (no API key needed) ----------
class FakeClaude:
    """Plays back tool calls, then submits. Records what the agent sent back."""
    def __init__(self, script):
        self.script, self.seen = list(script), []
        self.messages = self

    def create(self, **kw):
        self.seen.append(kw["messages"][-1])
        name, args = self.script.pop(0)
        block = SimpleNamespace(type="tool_use", id=f"tu{len(self.seen)}",
                                name=name, input=args)
        return SimpleNamespace(content=[block])


def test_agent_loop_runs_tools_and_submits(bank, labels):
    cid = next(c for c in sorted(labels) if labels[c]["suspicious"])
    lab = labels[cid]
    fake = FakeClaude([
        ("get_customer_profile", {"customer_id": cid}),
        ("list_transactions", {"customer_id": cid, "min_amount_inr": 30000}),
        ("submit_case", {"recommendation": "escalate",
                         "typologies": lab["typologies"],
                         "rationale": "test", "confidence": 0.9}),
    ])
    case = review_customer(cid, bank=bank, client=fake)
    assert case.recommendation == "escalate" and case.tool_calls == 3
    sent = fake.seen[1]["content"][0]
    assert sent["type"] == "tool_result" and json.loads(sent["content"])["id"] == cid
    assert grade_case(case, lab, bank).score == 1.0


def test_agent_that_never_submits_goes_to_human(bank):
    fake = FakeClaude([("get_policy", {})] * 20)
    case = review_customer("DC001", bank=bank, client=fake)
    assert case.recommendation == "escalate" and case.error


def test_no_write_tools_exposed():
    from kyc.tools import TOOL_SPECS
    names = {t["name"] for t in TOOL_SPECS}
    verbs = {n.split("_")[0] for n in names}
    assert verbs <= {"get", "list", "account", "screen"}   # read-only verbs only


def test_mcp_server_lists_read_only_tools():
    import asyncio
    import mcp_server
    tools = asyncio.run(mcp_server.server.list_tools())
    names = {t.name for t in tools}
    assert names == {"get_customer_profile", "account_summary", "list_transactions",
                     "screen_name", "get_policy"}
