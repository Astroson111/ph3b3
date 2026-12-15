"""Dec 15 replay: turns about the speaker or about her always reach the model.

On 2026-12-15 the gate held or declined five turns that were statements about
the user or about Ph3b3 herself. The brain never ran on any of them. Two
independent faults:

  1. Her own name, in the judge's wording ("ph3b3's", "'ph3b3'"), never matched
     SELF_NAMES because the tokenizer kept apostrophes and quotes. The quoted
     form then matched _NAMED_RE and "I am <name>" was declined as an absent work.
  2. Nothing stopped a hold on a turn with nothing fetchable in it. A statement
     about the speaker has no artifact the user could hand over.

Each fixture turn is replayed END TO END through triage_gate with the judge
faked to return exactly the verdict it returned that day. The regressions at
the bottom pin what must NOT change: Dunwich still declines, a real fetchable
hold still holds.
"""
import asyncio
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "modules"))

import triage  # noqa: E402

FIXTURE = json.loads((ROOT / "tests" / "fixtures" / "triage_dec15_replay.json")
                     .read_text(encoding="utf-8"))["turns"]


class _Resp:
    def __init__(self, d):
        self._d = d

    def json(self):
        return self._d


def _judge_says(verdict: dict):
    """A fake httpx client: model resident, judge returns `verdict`."""
    class C:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def get(self, url, timeout=None):
            return _Resp({"models": [{"name": triage.HERMES_MODEL}]})

        async def post(self, url, json=None, timeout=None):
            return _Resp({"message": {"content": __import__("json").dumps(verdict)}})
    return C


@pytest.fixture(params=["on", "off"], ids=["self_tier_on", "self_tier_off"])
def gate(request, monkeypatch):
    # The fix must not depend on tier 0b, which is a live switch.
    monkeypatch.setenv("PH3B3_TRIAGE_SELF_TIER", request.param)
    monkeypatch.setattr(triage, "named_resolver", lambda _t: False)

    def run(turn, missing, question="Which one?"):
        monkeypatch.setattr(triage.httpx, "AsyncClient", _judge_says(
            {"answerable": False, "missing": missing, "question": question}))
        return asyncio.run(triage.triage_gate(turn, ""))
    return run


# ── the replay ───────────────────────────────────────────────────────────────

@pytest.mark.parametrize("case", FIXTURE, ids=[c["at"] for c in FIXTURE])
def test_dec15_turn_reaches_the_model(gate, case):
    r = gate(case["turn"], case["missing"])
    assert r.answerable, (case["at"], r.missing, r.question)
    assert not r.missing and r.question is None


def test_fixture_is_the_full_dec15_set():
    # 5 holds/declines that day; shrinking the fixture silently would make the
    # replay green on nothing.
    assert len(FIXTURE) == 5
    assert {c["verdict_then"] for c in FIXTURE} == {"hold", "decline"}


# ── a: her name in any punctuation is her ────────────────────────────────────

@pytest.mark.parametrize("item", [
    "ph3b3", "ph3b3's name or identifier", "the world 'ph3b3' is referring to",
    '"Ph3b3"', "Ph3b3’s identifier", "‘Phoebe’", "PH3B3",
])
def test_her_name_in_any_punctuation_overrules(item):
    assert triage._is_self(item)
    assert triage.classify(item, (), lambda _t: False) == "overrule"


def test_quoted_self_name_is_not_declined_as_a_named_work():
    item = "the name or identifier of the world 'ph3b3' is referring to"
    r = triage.enforce_fetchable(
        triage.TriageResult(False, [item], "?"), (), lambda _t: False)
    assert r.answerable


# ── b: the personal-turn rule, both directions ──────────────────────────────

@pytest.mark.parametrize("turn", [
    "I am Sam", "you are Ph3b3", "We don't have a spare room in the house",
    "I'm busy today", "my laptop is new", "You and I both like it up there",
])
def test_personal_turn_detected(turn):
    assert triage.is_personal_turn(turn)


@pytest.mark.parametrize("turn,missing", [
    ("summarize my document", ["document"]),               # fetchable in the turn
    ("can you read me the story", ["which story"]),
    ("what did I say about it", ["the attached file"]),     # fetchable in missing
    ("what were the results", ["results"]),                 # "were" is not "we're"
    ("summarize the report", ["report"]),                   # no pronoun at all
    ("make me a poster with readable text", ["the text"]),  # a request, not a statement
    ("deploy this for me", ["the API key"]),
    ("Phoebe, tell me about the keeper", ["keeper"]),
    ("I need my flight number, what is it?", ["flight"]),   # a question
])
def test_not_personal(turn, missing):
    assert not triage.is_personal_turn(turn, missing)


# ── d: regressions that must NOT move ────────────────────────────────────────

def test_dunwich_canary_still_declines(gate):
    r = gate("Tell me the story of The Lighthouse at Dunwich",
             ["The Lighthouse at Dunwich"])
    assert not r.answerable
    assert "make one up" in (r.question or "")


def test_genuine_fetchable_hold_still_holds(gate):
    r = gate("summarize my document", ["document"],
             question="Which document — can you attach it?")
    assert not r.answerable
    assert r.question


def test_impersonal_specific_still_holds(gate):
    r = gate("what's the company name", ["company name"],
             question="Which company are you asking about?")
    assert not r.answerable
