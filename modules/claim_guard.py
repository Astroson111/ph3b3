"""No claim without a result that returned (house law; brief 2026-12-16).

At 16:55 that day a reply opened with a bracketed line saying the picture
was displayed, and nothing had been rendered: chat had no image tool to call. The model wrote
the result it imagined. This is the one shared check on what a MODEL-WRITTEN
reply claims, for the three kinds of thing she makes or captures:

  image    a picture generated, drawn, shown or displayed
  song     a song or track rendered, recorded or playing (lyrics written out
           in the reply ARE the result, so "I wrote you a song" is not checked)
  capture  a photo taken, a frame captured, the camera looked through

If the reply claims one and no tool of that kind ran this turn, the whole
reply is replaced with an honest line. Deterministic replies (the image and
song claims, the vision path) never reach this: they ARE the result.

Capability sentences are not claims: "I generate images locally" and "I can
make songs" pass. Only done-or-shown shapes count.
"""
from __future__ import annotations

import re

_IMG = r"(?:image|picture|pic|drawing|painting|illustration|portrait|artwork|render(?:ing)?)"
_SONG = r"(?:song|track|tune|melody|ballad|jingle|anthem|instrumental|recording)"
_PHOTO = r"(?:photo|picture|pic|snapshot|selfie|frame|shot|image)"
_DET = r"(?:a|an|the|your|this|that|one|another)\s+(?:[\w'-]+\s+){0,4}?"

_CLAIMS: dict[str, re.Pattern] = {
    "image": re.compile(
        # a stage direction: "[A tabby cat image is displayed]"
        r"[\[(*][^\])*\n]{0,120}\b" + _IMG + r"s?\b[^\])*\n]{0,80}"
        r"\b(?:displayed|shown|attached|appears|generated|rendered)\b"
        r"|\bhere(?:'s|\s+is|\s+are)\s+" + _DET + _IMG + r"s?\b"
        r"|\bi(?:'ve|\s+have)?\s+(?:just\s+)?(?:generated|created|made|drawn|drew|"
        r"painted|rendered|produced)\s+(?:you\s+)?" + _DET + _IMG + r"s?\b"
        r"|\b(?:i'm|i\s+am)\s+(?:now\s+)?(?:generating|rendering|drawing|painting|"
        r"creating|making)\s+" + _DET + _IMG + r"s?\b"
        r"|\b(?:it'?ll|it\s+will)\s+be\s+in\s+the\s+(?:morpheus\s+|image\s+)?gallery\b"
        r"|\b(?:the|your)\s+" + _IMG + r"\s+(?:is|has\s+been)\s+(?:ready|done|"
        r"finished|displayed|shown|generated|rendered)\b",
        re.IGNORECASE),
    "song": re.compile(
        r"[\[(*][^\])*\n]{0,120}\b(?:" + _SONG + r"|music|audio)s?\b[^\])*\n]{0,80}"
        r"\b(?:plays?|playing|attached|rendered|generated)\b"
        r"|\bhere(?:'s|\s+is)\s+" + _DET + r"(?:audio|track|recording)\b"
        r"|\bi(?:'ve|\s+have)?\s+(?:just\s+)?(?:generated|rendered|recorded|produced)\s+"
        r"(?:you\s+)?" + _DET + _SONG + r"s?\b"
        r"|\b(?:the|your)\s+" + _SONG + r"\s+(?:is|has\s+been)\s+(?:ready|done|"
        r"finished|rendered|generated)\b",
        re.IGNORECASE),
    "capture": re.compile(
        r"[\[(*][^\])*\n]{0,120}\b" + _PHOTO + r"s?\b[^\])*\n]{0,80}"
        r"\b(?:taken|captured|snapped)\b"
        r"|\bi(?:'ve|\s+have)?\s+(?:just\s+)?(?:took|taken|snapped|captured|grabbed)\s+"
        + _DET + _PHOTO + r"s?\b"
        r"|\bi(?:'ve|\s+have)?\s+(?:just\s+)?(?:looked|peeked)\s+(?:at\s+you|around|"
        r"through\s+(?:the|my)\s+camera)\b",
        re.IGNORECASE),
}

# Tools whose having RUN this turn makes that kind of claim true. Image results
# reach a model reply only from the photo tools (an edited or converted photo):
# a new render is a deterministic claim and never comes back through the model.
_CAPTURE_TOOLS = frozenset({"take_photo", "look", "describe_view", "analyze_camera",
                            "start_evening_capture", "start_monitoring", "listen"})
RESULT_TOOLS: dict[str, frozenset[str]] = {
    # A photo she just took IS a picture: "here's the picture" after take_photo
    # is true.
    "image": frozenset({"edit_photo", "export_photo", "convert_photo", "upscale_photo",
                        "run_photo_batch", "generate_video"}) | _CAPTURE_TOOLS,
    "song": frozenset({"generate_song"}),
    "capture": _CAPTURE_TOOLS,
}

HONEST: dict[str, str] = {
    "image": "I didn't actually make that — want me to render it?",
    "song": "I didn't actually make that song — want me to start it?",
    "capture": "I didn't actually take a picture — want me to look?",
}


def _norm(text: str) -> str:
    return (text or "").replace("’", "'").replace("‘", "'")


def false_claim(reply: str, ran: set[str] | frozenset[str]) -> str | None:
    """The kind of result `reply` claims that no tool in `ran` produced, or None."""
    t = _norm(reply)
    for kind, rx in _CLAIMS.items():
        if rx.search(t) and not (RESULT_TOOLS[kind] & set(ran or ())):
            return kind
    return None


def check(reply: str, ran) -> tuple[str, str | None]:
    """(reply to send, kind replaced or None)."""
    kind = false_claim(reply, ran)
    return (HONEST[kind], kind) if kind else (reply, None)
