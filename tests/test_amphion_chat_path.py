"""Amphion's chat path: explicit requests only, composed tags, never the raw turn.

2026-12-15, two renders nobody asked for:
  * A long statement about something else that mentioned "ways to make images
    and music" and "resumes" in passing matched the music claim on "make images
    and music" (the exclude list had bare `image` and `resume`, so the plurals
    walked past it) and the WHOLE TURN went to ACE-Step as the tags. The turn
    below is a neutral stand-in with the same shape.
  * "Well generate a song then." rendered as a song in the style of that
    sentence.

Ruling: the trigger fires on an explicit request (an imperative that opens a
sentence) or the model's tool call; plurals are excluded by rule; the chat path
composes style tags, and a request naming no style gets one question first.
"""
import asyncio
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "agent"))
sys.path.insert(0, str(REPO / "modules"))


def _server():
    """The server module the suite already loaded, never a second copy.
    Importing bare `server` after another file loaded `agent.server` executes
    server.py twice; the second copy re-registers process-wide hooks (e.g.
    apelles.text_edit_state) against globals other tests do not patch."""
    import importlib
    for name in ("agent.server", "server"):
        if name in sys.modules:
            return sys.modules[name]
    return importlib.import_module("server")

import amphion  # noqa: E402
import intent_registry  # noqa: E402

DEC15_TURN = (
    "I went overboard this year, I added a scripture shelf, a VR body for you, and "
    "even ways to make images and music. I made you able to make resumes and even "
    "more. I packed so much into you that the server needs a bigger drive")


def _music(text):
    c = intent_registry.resolve(text)
    return c is not None and c.module == "music" and c.handler == "generate_song"


# ── a. explicit only ─────────────────────────────────────────────────────────

def test_dec15_turn_does_not_fire():
    assert not _music(DEC15_TURN)


@pytest.mark.parametrize("text", [
    "write me a song",
    "Well generate a song then.",
    "make me something bluesy",
    "Phoebe, can you make me a slow sad piano ballad?",
    "That's lovely. Write me a song about it.",
    "please compose an upbeat synthpop track",
    "sing me a song",
    "I want you to make a folk song about the sea",
])
def test_explicit_requests_still_fire(text):
    assert _music(text), text


@pytest.mark.parametrize("text", [
    "I love music",
    "I made images and music for you",
    "my favourite song is stuck in my head",
    "you can make music now, which is wild",
    "we talked about how to make a song last week",
])
def test_a_mention_does_not_fire(text):
    assert not _music(text), text


# ── b. plurals excluded by rule ──────────────────────────────────────────────

@pytest.mark.parametrize("text", [
    "make me some images and music",
    "make videos with music",
    "write resumes and a song",
    "create clips and a song",
])
def test_plural_excludes(text):
    assert amphion._NOT_MUSIC_RE.search(text), text
    assert not _music(text), text


# ── c. composed tags ─────────────────────────────────────────────────────────

@pytest.mark.parametrize("text,tags", [
    ("make me a slow sad piano ballad with female vocals",
     "ballad, sad, slow, piano, female vocals"),
    ("compose an upbeat synthpop track", "synthpop, upbeat"),
    ("write me an outlaw country song with acoustic guitar", "country, acoustic guitar"),
    ("Well generate a song then.", ""),
    ("make me a song", ""),
])
def test_compose_tags(text, tags):
    assert amphion.compose_tags(text) == tags


def test_raw_turn_never_survives_composition():
    tags = amphion.compose_tags(DEC15_TURN)
    assert "scripture" not in tags and "resumes" not in tags and "drive" not in tags


# ── d. through the server's dispatch ─────────────────────────────────────────

@pytest.fixture
def srv(monkeypatch):
    server = _server()
    sent = []

    async def _fake_generate(req, device="nyx"):
        sent.append(req)
        return "Started it"
    monkeypatch.setattr(server, "_tool_generate_song", _fake_generate)
    amphion._PENDING_STYLE.clear()
    return server, sent


def _dispatch(server, claim, text, sid="panel-test"):
    return asyncio.run(server._dispatch_claim(claim, text, sid, "nyx"))


def test_generate_a_song_then_asks_instead_of_rendering(srv):
    server, sent = srv
    text = "Well generate a song then."
    said = _dispatch(server, intent_registry.resolve(text), text)
    assert said == amphion.STYLE_QUESTION
    assert sent == [], "rendered without a style"


def test_the_answer_renders_with_composed_tags(srv):
    server, sent = srv
    _dispatch(server, intent_registry.resolve("generate a song"), "generate a song")
    style = amphion.take_pending_style("panel-test", "something sad with piano")
    assert style == ("sad, piano", None)
    _dispatch(server, server._SongFollowup(*style), "something sad with piano")
    assert sent == [{"description": "sad, piano"}]


def test_an_unrelated_reply_does_not_consume_the_question():
    amphion._PENDING_STYLE.clear()
    amphion.set_pending_style("s1")
    assert amphion.take_pending_style("s1", "what's the weather") is None
    assert amphion.take_pending_style("s2", "sad piano") is None      # other session
    assert amphion.take_pending_style("s1", "sad piano") == ("sad, piano", None)


def test_explicit_request_with_style_renders_tags_not_text(srv):
    server, sent = srv
    text = "Phoebe, can you make me a slow sad piano ballad?"
    _dispatch(server, intent_registry.resolve(text), text)
    assert sent == [{"description": "ballad, sad, slow, piano"}]
