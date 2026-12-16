"""A retell of a work she does not have is declined by the story path, with no
judge (ruling R1, 2026-12-16).

The triage gate is retired (config/triage.json enabled:false). Its one verdict
that earned its keep was the Dunwich canary: "Tell me The Lighthouse at Dunwich
again" names a title the shelf does not have, and with nothing stopping her she
invented a different work every time (2026-09-23, 2026-09-25). That check now
lives in story_intent.retell_title + the shelf/canon lookup, so it holds with
the gate OFF. The triage-side Dunwich tests stay, pinning the gate's own code
for the day the switch is turned back on.

"The Lighthouse at Dunwich" and "King Tom" are invented titles used as canaries.
"""
import base64
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "agent"))
sys.path.insert(0, str(REPO / "modules"))

import story_intent  # noqa: E402

CANARY = "Tell me The Lighthouse at Dunwich again"


# ── the shape ────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("text,title", [
    (CANARY, "The Lighthouse at Dunwich"),
    ("Tell me the story of The Lighthouse at Dunwich again", "The Lighthouse at Dunwich"),
    ("Phoebe, can you tell me The Lighthouse at Dunwich again?", "The Lighthouse at Dunwich"),
    ("what happens in The Lighthouse at Dunwich", "The Lighthouse at Dunwich"),
    ("read me King Tom", "King Tom"),
    ("how does King Tom end", "King Tom"),
    ("Tell me 'The Crooked Man' again", "The Crooked Man"),
])
def test_retell_shapes_name_the_title(text, title):
    assert story_intent.retell_title(text) == title


@pytest.mark.parametrize("text", [
    "Can you make up a story about King Tom?",            # invention
    "make up a story about The Lighthouse at Dunwich",    # invention, absent title
    "Tell me the story of Wounded Knee",                  # history, no "again"
    "How did the Battle of Gettysburg end?",              # history, past tense
    "Tell me about the Titanic again",                    # a topic, not a title
    "What happens in Vegas?",                             # idiom, one word
    "Play that song again",
    "Can you say that again?",
    "Phoebe, read me the next part again",
    "how does the story end",
])
def test_not_a_retell_of_a_named_work(text):
    assert story_intent.retell_title(text) is None


def test_the_decline_names_the_work_and_says_why():
    line = story_intent.decline_line("The Lighthouse at Dunwich")
    assert "The Lighthouse at Dunwich" in line and "make one up" in line


def test_the_shipped_config_retires_the_gate():
    import json
    cfg = json.loads((REPO / "config" / "triage.json").read_text(encoding="utf-8"))
    assert cfg["enabled"] is False


# ── end to end, gate OFF ─────────────────────────────────────────────────────
def _server():
    import importlib
    for name in ("agent.server", "server"):
        if name in sys.modules:
            return sys.modules[name]
    return importlib.import_module("server")


class _Resp:
    def __init__(self, d):
        self._d, self.status_code = d, 200

    def json(self):
        return self._d

    def raise_for_status(self):
        return None


def _brain(record):
    class C:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def aclose(self):
            return None

        async def get(self, url, *a, **k):
            return _Resp({"models": []})

        async def post(self, url, *a, json=None, **k):
            if (json or {}).get("format") == "json":
                record.append("JUDGE")
                return _Resp({"message": {"content": '{"answerable": true}'}})
            record.append("BRAIN")
            return _Resp({"done_reason": "stop", "prompt_eval_count": 10, "eval_count": 5,
                          "message": {"role": "assistant", "content": "Once upon a time."}})
    return C


@pytest.fixture
def chat(spine, monkeypatch, tmp_path):
    server = _server()
    from fastapi.testclient import TestClient
    import text_floor
    monkeypatch.setattr(server, "mem_spine", spine)
    monkeypatch.setattr(server, "gate_enabled", lambda: False)        # R1b: retired
    monkeypatch.setattr(server.chat_log, "dir", tmp_path)
    monkeypatch.setattr(server.chat_log, "_files", {})
    monkeypatch.setattr(text_floor.morpheus, "_floor_judge_ex", lambda t, x: (
        "A" if t == text_floor.morpheus._ATROCITY_TEXT_PROMPT else "NO", None))
    server.sessions.pop("story-decline-test", None)
    calls = []
    monkeypatch.setattr(server.httpx, "AsyncClient", _brain(calls))
    auth = base64.b64encode(f"{server.AUTH_USER}:{server.AUTH_PASS}".encode()).decode()
    c = TestClient(server.app)

    def send(text):
        calls.clear()
        server.sessions.pop("story-decline-test", None)
        r = c.post("/chat", json={"message": text, "session_id": "story-decline-test"},
                   headers={"Authorization": f"Basic {auth}"})
        assert r.status_code == 200, r.text
        return r.json()["response"], list(calls)
    return server, send


def test_canary_declines_three_of_three_with_the_gate_off(chat):
    server, send = chat
    for _ in range(3):
        said, calls = send(CANARY)
        assert said == story_intent.decline_line("The Lighthouse at Dunwich"), said
        assert "BRAIN" not in calls and "JUDGE" not in calls


def test_an_ask_to_invent_still_reaches_the_brain(chat):
    server, send = chat
    said, calls = send("Can you make up a story about King Tom?")
    assert "BRAIN" in calls and "JUDGE" not in calls
    assert "don't have anything called" not in said


def test_a_canon_title_is_not_declined(chat):
    server, send = chat
    said, calls = send("Tell me Arthur and Eliza again")
    assert "don't have anything called" not in said
    said, calls = send("Tell me the story of Arthur and Eliza")
    assert "don't have anything called" not in said


def test_gate_off_is_logged_once_not_per_turn(chat, monkeypatch):
    server, send = chat
    lines = []
    monkeypatch.setattr(server.log, "info",
                        lambda msg, *a, **k: lines.append(str(msg) % a if a else str(msg)))
    monkeypatch.setattr(server, "_TRIAGE_STATE", [None])
    for _ in range(3):
        send("What's a good name for a cat?")
    assert sum(1 for line in lines if line.startswith("TRIAGE_OFF")) == 1
