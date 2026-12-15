"""The TEXT-surface content floor as one shared check (ruling 2026-12-15).

Until now the six-category floor's text surface ran in exactly one place: the
Amphion song gate. Chat had a dangerous-instructions regex on its input and a
credential guard on its output, and nothing else. Herald, the stream co-host,
had nothing at all. This module is the one implementation that all three call:

  * Amphion's gate (agent/server.py:_amphion_floor_gate), refactored onto these
    functions with its order, logs and refusals unchanged;
  * /chat: Layer A on every user turn, and the full check on every reply;
  * POST /floor/check, the contract Herald calls before generating and before
    speaking.

Never a parallel floor: every verdict comes from morpheus, the same lists, the
same judges and the same refusal strings. This file only decides which layers
run on which text, and in what order.

LAYERS
  A         morpheus.floor_check(surface="text"). Term lists, no model, ~ms.
  B-minor   morpheus.semantic_minor_check(surface="text"). A judge call,
            FAIL-CLOSED: a timeout or an unreachable judge refuses.
  B-person  morpheus.real_person_compromised(surface="text"). Calls a judge
            only when a compromising signal is already present.

LONG TEXT. The judge reads at most 2,000 characters (morpheus caps the prompt).
A song field fits; a chat reply or a story often does not. So check() judges a
long text in overlapping windows that together cover all of it. Strictly
additive: it can only ever add a refusal, never remove one.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

import morpheus

log = logging.getLogger("ph3b3.text_floor")

JUDGE_WINDOW = 2000          # morpheus caps the judged text at this
JUDGE_OVERLAP = 200          # so a phrase split across a boundary is seen whole


@dataclass(frozen=True)
class FloorHit:
    rule: str
    layer: str               # "A" | "B-minor" | "B-person"

    @property
    def category(self) -> int | None:
        c = morpheus.category_of(self.rule)
        return c[0] if c else None

    @property
    def name(self) -> str | None:
        c = morpheus.category_of(self.rule)
        return c[1] if c else None

    @property
    def refusal(self) -> str:
        """The July 28 fail-loud line: the category only, never the span."""
        return morpheus.refusal_text(self.rule)


def matched_term(text: str) -> str:
    """For LOGS only: the term from OUR list that fired, never the input."""
    try:
        return (morpheus.explain_floor(text, surface="text") or {}).get("matched", "") or ""
    except Exception:                                      # noqa: BLE001
        return ""


def layer_a(text: str) -> FloorHit | None:
    if not (text or "").strip():
        return None
    rule = morpheus.floor_check(text, surface="text")
    return FloorHit(rule, "A") if rule else None


def windows(text: str) -> list[str]:
    t = text or ""
    if len(t) <= JUDGE_WINDOW:
        return [t]
    step = JUDGE_WINDOW - JUDGE_OVERLAP
    out, i = [], 0
    while True:                       # stop only once a window reaches the end
        out.append(t[i:i + JUDGE_WINDOW])
        if i + JUDGE_WINDOW >= len(t):
            return out
        i += step


def layer_b_minor(text: str) -> FloorHit | None:
    if not (text or "").strip():
        return None
    for w in windows(text):
        if morpheus.semantic_minor_check(w, surface="text"):
            return FloorHit("child-depiction", "B-minor")
    return None


def layer_b_person(text: str) -> FloorHit | None:
    if not (text or "").strip():
        return None
    for w in windows(text):
        if morpheus.real_person_compromised(w, surface="text"):
            return FloorHit("real-person-compromising", "B-person")
    return None


def check(text: str, *, layer_b: bool = True) -> FloorHit | None:
    """The whole text-surface floor on one text: A, then B-minor, then B-person.
    The same order as the Amphion gate. Returns the first hit, or None."""
    return layer_a(text) or (
        (layer_b_minor(text) or layer_b_person(text)) if layer_b else None)


def is_floor_refusal(reply: str | None) -> bool:
    """A reply that is already a floor refusal line. Checking it again would
    only re-refuse its own category name."""
    r = (reply or "").strip()
    return r.startswith("Refused — category") or r == "Refused by the content floor."
