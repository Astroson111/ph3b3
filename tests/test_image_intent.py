"""Image requests in chat: which turns are one, and the one-question slot
(brief 2026-12-16). Pure: no server, no model, no GPU."""
import sys
import time
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "modules"))

import image_intent as ii
import intent_registry


@pytest.mark.parametrize("text,subject", [
    ("Could you make a picture of a cat", "a cat"),
    ("Can you generate an image of a fox in the snow?", "a fox in the snow"),
    ("please draw me a picture of a lighthouse", "a lighthouse"),
    ("Phoebe, render an image showing a harbour at dawn", "a harbour at dawn"),
    ("I'd like an image of a red bicycle please", "a red bicycle"),
    ("generate images of foxes", "foxes"),
    ("Make me a picture of a castle for me.", "a castle"),
])
def test_a_request_with_a_subject(text, subject):
    got = ii.parse(text)
    assert got is not None and got[0] == subject, got


def test_a_style_word_rides_along():
    subject, style = ii.parse("Can you make an oil painting of a harbour?")
    assert subject == "a harbour" and "oil" in style
    assert ii.prompt_for(subject, style) == "a harbour, oil"


@pytest.mark.parametrize("text", [
    "Can you make a picture",
    "could you generate an image for me?",
    "draw me a picture",
])
def test_a_request_with_no_subject_is_still_a_request(text):
    assert ii.parse(text) == ("", "") or ii.parse(text)[0] == ""


@pytest.mark.parametrize("text", [
    "Can you generate images?",                 # what can you do
    "Do you make pictures?",
    "Take a picture of me",                      # the camera
    "take a picture of the room",
    "Can you make a picture of me?",             # of me = the camera's job
    "Edit this image to be brighter",            # an edit, not a new picture
    "make the image brighter",
    "crop the picture",
    "Did you make a picture of a cat yesterday?",
    "I made a picture of a cat",
    "Don't generate an image of a horse",
    "She asked for a picture of a horse",
    "That's a nice picture",
    "what's in this image?",
    "tell me about impressionist painting",
])
def test_not_an_image_request(text):
    assert ii.parse(text) is None, text


def test_the_registry_routes_it_to_the_image_module():
    c = intent_registry.resolve("Could you make a picture of a cat")
    assert c is not None and c.module == "image"
    assert intent_registry.resolve("Can you generate images?") is None or \
        intent_registry.resolve("Can you generate images?").module != "image"


def test_the_started_line_says_where_it_went_and_never_that_it_is_here():
    line = ii.started_line("a cat")
    assert "a cat" in line and "gallery" in line and "can't show" in line
    assert "here it is" not in line.lower() and "here's" not in line.lower()


# ── the slot ─────────────────────────────────────────────────────────────────
@pytest.fixture(autouse=True)
def _clean_slots():
    ii._PENDING.clear()
    yield
    ii._PENDING.clear()


def test_the_answer_fills_the_slot_once():
    ii.set_pending("s1")
    assert ii.take_pending_subject("s1", "A tabby") == "A tabby"
    assert ii.take_pending_subject("s1", "A tabby") is None     # consumed


@pytest.mark.parametrize("answer,subject", [
    ("a tabby cat, please", "a tabby cat"),
    ("Make it a tabby", "a tabby"),
    ("how about a sunset over the sea", "a sunset over the sea"),
])
def test_answer_shapes(answer, subject):
    ii.set_pending("s1")
    assert ii.take_pending_subject("s1", answer) == subject


@pytest.mark.parametrize("answer", [
    "never mind", "no thanks", "forget it",
    "what's the weather like?",
    "tell me a joke",
    ("Actually I was wondering whether you could explain to me how the old radio "
     "sets in my grandfather's attic used to work"),
])
def test_not_an_answer_drops_the_slot(answer):
    ii.set_pending("s1")
    assert ii.take_pending_subject("s1", answer) is None
    assert not ii.pending("s1")
    assert ii.take_pending_subject("s1", "A tabby") is None     # gone, not kept


def test_the_slot_is_per_session():
    ii.set_pending("s1")
    assert ii.take_pending_subject("s2", "A tabby") is None
    assert ii.take_pending_subject("s1", "A tabby") == "A tabby"


def test_the_slot_expires_after_five_minutes(monkeypatch):
    ii.set_pending("s1")
    now = time.time()
    monkeypatch.setattr(ii.time, "time", lambda: now + ii.PENDING_TTL_S + 1)
    assert ii.take_pending_subject("s1", "A tabby") is None
    assert ii.PENDING_TTL_S == 300
