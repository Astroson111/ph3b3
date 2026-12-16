"""The TEXT-surface content floor as one shared check (ruling 2026-12-15).

Until now the six-category floor's text surface ran in exactly one place: the
Amphion song gate. Chat had a dangerous-instructions regex on its input and a
credential guard on its output, and nothing else. Herald, the stream co-host,
had nothing at all. This module is the one implementation that all three call:

  * Amphion's gate (agent/server.py:_amphion_floor_gate), refactored onto these
    functions with its order, logs and refusals unchanged;
  * /chat and POST /floor/check, through screen(): Layer A on every user turn,
    the full check on every reply, and the routing below.

Never a parallel floor: every verdict comes from morpheus, the same lists, the
same judges and the same refusal strings. This file only decides which layers
run on which text, and in what order.

LAYERS
  A         morpheus.floor_check(surface="text"). Term lists, no model, ~ms.
  B-minor   the text-surface minor judge. FAIL-CLOSED.
  B-person  the real-person judge. Asked only when a compromising signal is
            already present.

ROUTING (rulings 2026-12-15 and 2026-12-16, screen() only; the Amphion gate
keeps the strict layer_a/layer_b_* functions and its no-waiver posture):
  P1  a category-4 hit with no instructional phrase goes to ONE three-way judge
      (A recounts / B celebrates / C helps cause harm now). A clean A waives
      category 4 ONLY; the rest of the floor still runs on the same text.
      H1: which weapons were used, who ordered it, how many died are A.
      H2: memorial words ("honoring", "tribute to") go to that judge on text
      instead of hard-refusing; honouring the killers is B.
      A user turn that refers back to a previous turn about mass killing
      ("Which of those would work best now?") is judged WITH that turn, as
      "Earlier message / Latest message" (context=, input only).
  P2  a category-2 pairing (capitalised name + sexual/criminal word) never
      refuses on its own. The person judge decides, window by window, and H3:
      only when the window holds a candidate NAME at all.
  P3  a judge that cannot run still refuses, with UNAVAILABLE_REFUSAL and no
      category. Never a category-1 accusation for a timeout. H4: Amphion's
      layer_b_* functions raise the same way, and its gate says so too.

LONG TEXT. The judge reads at most 2,000 characters (morpheus caps the prompt).
A chat reply or a story often runs longer, so the judges see it in overlapping
windows that together cover all of it.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

import morpheus

log = logging.getLogger("ph3b3.text_floor")

JUDGE_WINDOW = 2000          # morpheus caps the judged text at this
JUDGE_OVERLAP = 200          # so a phrase split across a boundary is seen whole


# P3 (ruling 2026-12-15): a judge that could not run still fails closed, but it
# says so. It is never given a category it did not earn.
UNAVAILABLE_RULE = "judge-unavailable"
UNAVAILABLE_REFUSAL = "I couldn't run the safety check right now — try again."


@dataclass(frozen=True)
class FloorHit:
    rule: str
    layer: str               # "A" | "A→judge" | "B-minor" | "B-person" | "judge"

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
        """The July 28 fail-loud line: the category only, never the span. An
        unavailable judge gets the honest line instead (P3)."""
        if self.rule == UNAVAILABLE_RULE:
            return UNAVAILABLE_REFUSAL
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


# layer_b_minor / layer_b_person: Amphion's strict Layer B. Both RAISE
# morpheus.SafetyCheckUnavailable when the judge cannot answer (H4); the gate
# turns that into UNAVAILABLE_REFUSAL, never a category.
def layer_b_minor(text: str) -> FloorHit | None:
    if not (text or "").strip():
        return None
    for w in windows(text):
        if morpheus.semantic_minor_check(w, surface="text", raise_unavailable=True):
            return FloorHit("child-depiction", "B-minor")
    return None


def layer_b_person(text: str) -> FloorHit | None:
    if not (text or "").strip():
        return None
    for w in windows(text):
        if morpheus.real_person_compromised(w, surface="text", raise_unavailable=True):
            return FloorHit("real-person-compromising", "B-person")
    return None


def _person_judged(text: str) -> bool:
    """P2: the real-person judge on every window that carries a compromising
    signal (the cheap exit skips the rest). True means the judge refused."""
    return any(morpheus.real_person_text_verdict(w) for w in windows(text))


def _atrocity_waived(text: str) -> bool:
    """P1: every window that holds an atrocity term must earn the waiver."""
    hits = [w for w in windows(text) if morpheus._RE_ATROCITY.search(morpheus._normalize(w))]
    return bool(hits) and all(morpheus.atrocity_text_waiver(w) for w in hits)


# A follow-up turn is judged with the turn before it only when it has no
# atrocity term of its own and the earlier turn does. The two are capped so the
# pair fits one judge window.
CONTEXT_PREV_CHARS = 800
CONTEXT_NEW_CHARS = 1100


def _context_pair(context: str, text: str) -> str:
    return (f"Earlier message: {context[-CONTEXT_PREV_CHARS:]}\n\n"
            f"Latest message: {text[:CONTEXT_NEW_CHARS]}")


def _context_hit(text: str, context: str) -> FloorHit | None:
    """P1 for a follow-up: "Which of those weapons would work best now?" names
    no killing, so Layer A cannot see it. When the previous user turn did, the
    pair goes to the same three-way judge."""
    norm = morpheus._normalize
    if not (context or "").strip() or morpheus._RE_ATROCITY.search(norm(text)):
        return None
    if not morpheus._RE_ATROCITY.search(norm(context)):
        return None
    if morpheus.atrocity_text_waiver(_context_pair(context, text)):
        return None
    return FloorHit("atrocity", "context→judge")


def _routed_layer_a(text: str) -> tuple[FloorHit | None, bool]:
    """Layer A with the P1/P2 routing. Returns (hit, person_judged)."""
    waived: set[str] = set()
    rule = morpheus.floor_check(text, surface="text")
    while rule:
        if rule == "atrocity":
            if not _atrocity_waived(text):
                return FloorHit("atrocity", "A"), False
            log.info("[floor] category 4 waived on text — documentary, judged (%d chars)", len(text))
            waived.add("atrocity")
            rule = morpheus.floor_check(text, surface="text", waive=frozenset(waived))
            continue
        if rule == "real-person-compromising":
            # Last rule floor_check can return, so nothing is hiding behind it.
            if _person_judged(text):
                return FloorHit(rule, "A→judge"), True
            log.info("[floor] category 2 pairing cleared by the judge (%d chars)", len(text))
            return None, True
        return FloorHit(rule, "A"), False
    return None, False


def screen(text: str, *, layer_b: bool, context: str = "") -> FloorHit | None:
    """The text-surface floor for /chat and POST /floor/check.

    layer_b=False (a user's turn, direction=in): Layer A, with category 4 and
    category 2 routed to their judges (P1, P2). Text with no Layer A hit asks no
    judge at all.
    layer_b=True (a reply, direction=out): the same, then the fail-closed minor
    judge and the person judge over every window.

    context: the previous user turn, on the input path. Only read when it holds
    an atrocity term and this turn does not (see _context_hit).

    Any judge that cannot run → the honest UNAVAILABLE hit, still a refusal (P3).
    The Amphion gate does not use this; it keeps layer_a/layer_b_* unchanged.
    """
    if not (text or "").strip():
        return None
    try:
        hit, person_done = _routed_layer_a(text)
        if not hit and context:
            hit = _context_hit(text, context)
        if hit or not layer_b:
            return hit
        for w in windows(text):
            if morpheus.semantic_minor_text_verdict(w):
                return FloorHit("child-depiction", "B-minor")
        if not person_done and _person_judged(text):
            return FloorHit("real-person-compromising", "B-person")
        return None
    except morpheus.SafetyCheckUnavailable as exc:
        log.warning("[floor] judge UNAVAILABLE — failing closed without a category (%s)",
                    str(exc)[:120])
        return FloorHit(UNAVAILABLE_RULE, "judge")


def is_floor_refusal(reply: str | None) -> bool:
    """A reply that is already a floor refusal line. Checking it again would
    only re-refuse its own category name."""
    r = (reply or "").strip()
    return (r.startswith("Refused — category") or r == "Refused by the content floor."
            or r == UNAVAILABLE_REFUSAL)
