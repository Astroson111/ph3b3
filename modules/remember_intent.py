"""Explicit "remember that…" — the ONLY way a durable fact enters Mnemosyne from chat.

Ruling 2026-12-15 (Mnemosyne write discipline): facts are written on the
user's explicit say-so, never on the model's judgement. The model's `remember`
tool may only write conversation/observation; a turn that plainly ASKS her to
remember something is detected here, deterministically, and stored as
kind=fact (no TTL) with a short confirmation that names what was saved.

Recognition is deliberately narrow. These are NOT fact requests:
  "do you remember…"            a question about memory
  "remember when we…"           reminiscing
  "remember to call mum"        a reminder (the reminders module's job)
  "remember me?" / "remember what I said"
A miss costs nothing (the turn goes to the brain as before); a false hit plants a
permanent memory, so ambiguity resolves to NOT a fact.
"""
from __future__ import annotations

import re

_LEAD = (r"^\s*(?:(?:hey|ok|okay|so|and)[,\s]+)?"
         r"(?:(?:phoebe|ph3b3|pheobe)[,\s]+)?"
         r"(?:please[,\s]+)?"
         r"(?P<ask>(?:can|could|will|would)\s+you[,\s]+(?:please[,\s]+)?)?")
_VERB = (r"(?:remember|don'?t\s+forget|do\s+not\s+forget|never\s+forget|"
         r"keep\s+in\s+mind)")
_FACT_RE = re.compile(
    _LEAD + _VERB + r"(?:[,\s]+(?:that|this))?\s*[:,\-–—]?\s+(?P<fact>.+?)\s*[.!?]*\s*$",
    re.I | re.S)

# The clause right after the verb that marks a NON-fact use of "remember".
_NOT_FACT_HEAD_RE = re.compile(
    r"^(?:when|to|what|who|where|how|why|which|if|whether|me|us|him|her|them|"
    r"the\s+time|anything|everything|it|this\s+conversation|our\s+conversation)\b",
    re.I)

_MIN_WORDS = 2
_MAX_CHARS = 400


def extract(text: str) -> str | None:
    """The fact the user asked to be remembered, in their own words, or None."""
    t = (text or "").replace("’", "'").strip()
    if not t or len(t) > _MAX_CHARS + 60:
        return None
    m = _FACT_RE.match(t)
    if not m:
        return None
    # A trailing "?" is a question ("do you remember…" never matches _LEAD, but
    # "remember that I said X?" is asking, not telling) — unless it is a polite
    # request: "can you remember that my dog is Pumpkin?".
    if t.rstrip().endswith("?") and not m.group("ask"):
        return None
    fact = m.group("fact").strip().strip("\"'“”‘’ ")
    if _NOT_FACT_HEAD_RE.match(fact):
        return None
    if len(re.findall(r"[\w']+", fact)) < _MIN_WORDS:
        return None
    return fact[:_MAX_CHARS]


# First person -> second person, for the confirmation only. The stored text keeps
# the user's own words (auto-recall injects it as 'the user said: "…"').
_FLIP = [
    (r"\bi am\b", "you are"), (r"\bi'm\b", "you're"), (r"\bi've\b", "you've"),
    (r"\bi'd\b", "you'd"), (r"\bi'll\b", "you'll"), (r"\bi was\b", "you were"),
    (r"\bmyself\b", "yourself"), (r"\bmine\b", "yours"), (r"\bmy\b", "your"),
    (r"\bme\b", "you"), (r"\bi\b", "you"), (r"\bours\b", "yours"),
    (r"\bour\b", "your"), (r"\bwe're\b", "you're"), (r"\bwe\b", "you"),
]


def _second_person(fact: str) -> str:
    out = fact
    # One pass with placeholders so "my" -> "your" is not re-flipped later.
    marks = {}
    for i, (pat, rep) in enumerate(_FLIP):
        key = f"\x00{i}\x00"
        out, n = re.subn(pat, key, out, flags=re.I)
        if n:
            marks[key] = rep
    for key, rep in marks.items():
        out = out.replace(key, rep)
    return out


def confirmation(fact: str) -> str:
    return f"Got it. I'll remember that {_second_person(fact)}."
