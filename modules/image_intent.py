"""A picture asked for in chat starts a real render (brief 2026-12-16).

At 16:55 that day she was asked for a picture of an animal, asked a follow-up
question instead of rendering, and on the answer replied with a bracketed line
saying the image was displayed. Nothing ran:
chat had no image tool at all (only the Morpheus tab's route), and her
self-knowledge told her she "generates images locally". So she improvised.

This is the song path's shape (amphion.set_pending_style / take_pending_style):

  * an explicit request WITH a subject renders, deterministically, with no model
    in the loop to describe a picture it never made;
  * an explicit request WITHOUT one asks ONE question and opens a five-minute,
    same-session slot; a short answer fills it and renders;
  * anything else drops the slot and the turn goes on as normal.

The render goes through the same floor, interlock and profile gate as the tab.
It lands in the Morpheus gallery. Chat cannot show a picture, so the reply says
where it went and never says "here it is".
"""
from __future__ import annotations

import re
import time

import intent_registry as _ir

_NOUN = r"(?:image|picture|pic|drawing|painting|illustration|portrait|artwork|sketch)"
_VERB = (r"(?:generate|make|create|draw|render|paint|sketch|illustrate|produce|"
         r"give\s+me|do)")

# The same leading politeness the music claim accepts, anchored to the start of
# a sentence, so "did you make a picture?" and "I made a picture" are not asks.
_LEAD = (
    r"(?:^|[.!?]\s+)\s*"
    r"(?:(?:hey|ok|okay|so|well|and|now|alright|then)[,\s]+)*"
    r"(?:(?:phoebe|ph3b3|pheobe)[,\s]+)?"
    r"(?:please[,\s]+)?"
    r"(?:(?:can|could|would|will)\s+you\s+(?:please\s+)?)?"
    r"(?:(?:i\s+want|i'd\s+like|i\s+would\s+like)\s+you\s+to\s+)?"
    r"(?:(?:i\s+want|i'd\s+like|i\s+would\s+like)\s+)?"
    r"(?:let'?s\s+)?(?:go\s+ahead\s+and\s+)?")

# "make me a picture of a fox", "generate an oil painting of a harbour",
# "draw me a picture showing a lighthouse", "I'd like an image of a cat".
# Determiners are a/an/another/one only: "make the image brighter" and "make
# this picture bigger" are edits to a picture that exists, not new ones.
REQUEST_RE = re.compile(
    _LEAD
    + r"(?:" + _VERB + r"\s+)?(?:me\s+|us\s+)?"
    + r"(?:a|an|another|one)\s+"
    + r"(?P<style>(?:[\w'-]+\s+){0,3}?)"
    + _NOUN + r"\b"
    + r"(?:\s+(?:of|showing|depicting|with)\s+(?P<subject>.+))?",
    re.IGNORECASE)

# "generate images of foxes" — plural is a request only when it says of what.
# "Can you generate images?" is a question about what she can do.
PLURAL_RE = re.compile(
    _LEAD + _VERB + r"\s+(?:me\s+|us\s+)?(?:some\s+)?"
    + r"(?P<style>(?:[\w'-]+\s+){0,3}?)" + _NOUN + r"s\s+(?:of|showing|depicting)\s+"
    + r"(?P<subject>.+)", re.IGNORECASE)

# Asked with no verb at all ("I'd like an image of a cat") still needs a
# leading want: a bare "a picture of a cat" mid-sentence is not an ask.
_WANT_RE = re.compile(r"\b(?:i\s+want|i'd\s+like|i\s+would\s+like)\b", re.IGNORECASE)
_HAS_VERB_RE = re.compile(r"\b" + _VERB + r"\b", re.IGNORECASE)

# Not ours:
#  - a picture of the room / of me is the CAMERA (tool_groups.capture_requested);
#  - talking ABOUT a request is not one (negation, past tense, someone else);
#  - a style word that is really a capture or an edit.
_NOT_OURS_RE = re.compile(
    r"\b(?:don'?t|do\s+not|never|stop|didn'?t|did\s+you|have\s+you|you\s+made|"
    r"you\s+drew|you\s+generated|you\s+created|i\s+made|i\s+drew|she|he|they)\b"
    r"|\bof\s+(?:me|myself|us|this|that|the\s+room|my\s+(?:face|room|desk))\b"
    r"|\b(?:take|snap|capture|edit|crop|upscale|resize|export|convert|fix)\b",
    re.IGNORECASE)

_TRAIL_RE = re.compile(r"[\s,.!?;:]+$|\s+(?:please|for\s+me|thanks|thank\s+you)\s*[.!?]*$",
                       re.IGNORECASE)

SUBJECT_QUESTION = "Sure — what should the picture show?"
SUBJECT_MAX_WORDS = 12


def _clean(subject: str) -> str:
    s = (subject or "").strip()
    for _ in range(3):
        s = _TRAIL_RE.sub("", s).strip()
    return s


def parse(text: str):
    """An explicit image request → (subject or "", style). None when the turn
    is not one. subject "" means: asked for a picture, said not of what."""
    t = (text or "").strip()
    if not t or _NOT_OURS_RE.search(t):
        return None
    m = PLURAL_RE.search(t) or REQUEST_RE.search(t)
    if not m:
        return None
    if m.re is REQUEST_RE and not (_HAS_VERB_RE.search(m.group(0)) or _WANT_RE.search(t)):
        return None
    subject = _clean(m.group("subject") or "")
    style = (m.group("style") or "").strip()
    return subject, style


def prompt_for(subject: str, style: str = "") -> str:
    """The positive prompt: the subject as asked, then any style named
    ("an oil painting of a harbour" → "a harbour, oil painting")."""
    return f"{subject}, {style}".strip(", ") if style else subject


def started_line(subject: str) -> str:
    return (f"Rendering {tidy(subject)} now. It'll be in the image gallery shortly — "
            "I can't show pictures here in chat.")


# ── the one-question slot ────────────────────────────────────────────────────
_PENDING: dict = {}
PENDING_TTL_S = 300

_CANCEL_RE = re.compile(r"^\s*(?:never\s*mind|nevermind|forget\s+it|cancel|no\b|nope|"
                        r"nothing|stop|don'?t\s+bother|not\s+now)", re.IGNORECASE)
# A short answer that is plainly something else: a question, or a command of
# its own ("tell me a joke", "what's the weather").
_NOT_A_SUBJECT_RE = re.compile(
    r"\?\s*$|^\s*(?:what|who|why|when|where|how|is|are|can|could|would|will|do|"
    r"does|did|tell|play|set|turn|search|look|remember|forget|read|sing|stop|"
    r"start|open|close|thanks|thank|hi|hello|hey)\b", re.IGNORECASE)
_SUBJECT_LEAD_RE = re.compile(r"^\s*(?:make\s+it|let'?s\s+(?:do|go\s+with)|how\s+about|"
                              r"maybe|um+|uh+|just)\s+", re.IGNORECASE)


def set_pending(session_id: str) -> None:
    _PENDING[session_id or "default"] = time.time()


def pending(session_id: str) -> bool:
    t = _PENDING.get(session_id or "default")
    return bool(t) and time.time() - t <= PENDING_TTL_S


def take_pending_subject(session_id: str, text: str):
    """The answer to SUBJECT_QUESTION, or None. The slot is consumed either way:
    one question, one answer. A reply that is not a subject drops it, and the
    turn goes on as an ordinary turn."""
    key = session_id or "default"
    t = _PENDING.pop(key, None)
    if not t or time.time() - t > PENDING_TTL_S:
        return None
    raw = (text or "").strip()
    s = _clean(_SUBJECT_LEAD_RE.sub("", raw))
    if (not s or len(s.split()) > SUBJECT_MAX_WORDS or _CANCEL_RE.search(s)
            or raw.endswith("?") or _NOT_A_SUBJECT_RE.search(s)):
        return None
    return s


def tidy(subject: str) -> str:
    """"A tabby" → "a tabby", so it reads inside a sentence and a prompt."""
    s = (subject or "").strip()
    first, _, rest = s.partition(" ")
    if first.lower() in ("a", "an", "the", "some") and rest:
        return f"{first.lower()} {rest}"
    return s


class _ImageClaimPattern:
    """intent_registry calls pattern.search(text); parse() is the real test."""
    @staticmethod
    def search(text):
        return parse(text) is not None


_ir.register("image", "generate_image", _ImageClaimPattern())
