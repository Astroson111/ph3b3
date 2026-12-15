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


# ── The user's NAME (ruling 2026-12-15) ─────────────────────────────────────
# Asking and telling are both deterministic. The answer comes from
# about_user.name; a name the user states goes to about_user.name AND a fact
# row, so the two stores can never disagree.
_GREETING = r"^\s*(?:(?:hey|hi|hello|ok|okay|so)[,\s]+)?(?:(?:phoebe|ph3b3|pheobe)[,\s]+)?"
_NAME_QUESTION_RE = re.compile(
    _GREETING +
    r"(?:(?:what'?s|what\s+is)\s+my\s+name"
    r"|who\s+am\s+i"
    r"|do\s+you\s+(?:know|remember)\s+(?:my\s+name|who\s+i\s+am)"
    r"|what\s+do\s+you\s+call\s+me"
    r"|(?:do\s+you\s+)?remember\s+my\s+name)"
    r"(?:[,\s]+(?:phoebe|ph3b3|pheobe))?\s*[?.!]*\s*$", re.I)

# "I am X" is only a name when X is shaped like one: capitalised, one or two
# words, and not an ordinary word that happens to open a sentence.
_NOT_A_NAME = {"not", "a", "an", "the", "in", "at", "from", "here", "back", "home",
               "fine", "okay", "ok", "sorry", "so", "very", "really", "just",
               "also", "your", "you", "going", "trying", "done", "busy", "tired"}
_NAME_TOKEN = r"[A-Za-z][A-Za-z'\-]{0,30}"
_STATED_NAME_RE = re.compile(
    rf"^(?:(?P<soft>i\s+am|i'm)|(?P<hard>my\s+name\s+is|call\s+me))\s+"
    rf"(?P<n>{_NAME_TOKEN}(?:\s+{_NAME_TOKEN})?)\s*[.!]*\s*$", re.I)
_BARE_NAME_RE = re.compile(
    _GREETING + rf"(?:my\s+name\s+is|call\s+me)\s+(?P<n>{_NAME_TOKEN}(?:\s+{_NAME_TOKEN})?)"
    r"\s*[.!]*\s*$", re.I)


def is_name_question(text: str) -> bool:
    return bool(_NAME_QUESTION_RE.match((text or "").replace("’", "'")))


def _clean_name(raw: str, require_capital: bool) -> str | None:
    words = raw.split()
    if not words or any(w.lower() in _NOT_A_NAME for w in words):
        return None
    if require_capital and not all(w[0].isupper() for w in words):
        return None
    return " ".join(w[0].upper() + w[1:] for w in words)


def extract_name(text: str) -> str | None:
    """The name the user is telling her, or None.

    "remember that I am Astro", "remember that my name is Astro",
    "my name is Astro", "call me Astro". The "I am" form needs a capitalised
    name ("remember that I am tired" is a fact, not a name); "my name is" and
    "call me" are unambiguous and take any case.
    """
    t = (text or "").replace("’", "'").strip()
    fact = extract(t)
    if fact:
        m = _STATED_NAME_RE.match(fact)
        if m:
            return _clean_name(m.group("n"), require_capital=bool(m.group("soft")))
        return None
    m = _BARE_NAME_RE.match(t)
    return _clean_name(m.group("n"), require_capital=False) if m else None


# ── SUPERSEDE and FORGET by subject (ruling 2026-12-15) ─────────────────────
# The SUBJECT of a fact is the normalised text before its first " is " / " are ":
# "my dog's name is Pumpkin" -> "my dog's name". Deterministic, with no model
# decision. A new explicit fact with the same subject REPLACES the old one (hard
# delete, consistent with the Oct 7 hard-forget rule), so "my dog's name is
# Biscuit" can no longer sit beside "...is Pumpkin" and be recalled together.
# A fact with no " is "/" are " has no subject and is never superseded.
_COPULA_RE = re.compile(r"\s+(?:is|are)\s+", re.I)


def _norm(s: str) -> str:
    s = (s or "").replace("’", "'").replace("‘", "'").strip().lower()
    s = re.sub(r"[^\w' ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def subject_key(fact: str) -> str | None:
    parts = _COPULA_RE.split((fact or "").strip(), maxsplit=1)
    if len(parts) != 2 or not parts[0].strip() or not parts[1].strip():
        return None
    key = _norm(parts[0])
    return key or None


def value_of(fact: str) -> str:
    """What the fact says ABOUT its subject: "Pumpkin" from "...name is Pumpkin"."""
    parts = _COPULA_RE.split((fact or "").strip(), maxsplit=1)
    return parts[1].strip().rstrip(".!") if len(parts) == 2 else (fact or "").strip()


def updated_confirmation(new_fact: str, old_fact: str) -> str:
    return f"Updated — {_second_person(new_fact)} (was {value_of(old_fact)})."


# "forget that <subject>" / "forget my dog's name". Operator-only (the caller
# checks auth). Anchored at the start, so "don't forget that…" never matches;
# a bare pronoun ("forget it", "forget about that") is not a subject.
_FORGET_RE = re.compile(
    _GREETING + r"(?:please[,\s]+)?forget\s+(?:about\s+)?(?:that\s+)?(?P<s>.+?)\s*[.!]*\s*$",
    re.I)
_NOT_A_SUBJECT = {"it", "that", "this", "them", "him", "her", "everything", "all of it",
                  "about it", "what i said", "i said that", "i asked"}


def extract_forget(text: str) -> str | None:
    """The subject the user wants forgotten, or None."""
    m = _FORGET_RE.match((text or "").replace("’", "'"))
    if not m:
        return None
    s = m.group("s").strip()
    subj = subject_key(s) or _norm(s)          # "my dog's name is Pumpkin" -> "my dog's name"
    if not subj or subj in _NOT_A_SUBJECT or len(subj.split()) < 2:
        return None
    return subj


def forget_confirmation(subject: str, removed: int) -> str:
    said = _second_person(subject)
    if removed:
        return f"Forgotten: {said}."
    return f"I don't have anything saved about {said}."


def name_answer(name: str | None) -> str:
    if name:
        return f"You're {name}."
    return ("You haven't told me yet. Say 'remember that I am' and your name, "
            "and I'll keep it.")
