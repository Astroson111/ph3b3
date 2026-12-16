"""A picture asked for in chat renders for real, and a reply cannot claim one
that did not (brief 2026-12-16).

The 16:55 panel exchange, paraphrased (a cat and "a tabby" stand in for the
real turns; the routing is the same: "picture" loads the photo group on the
first turn, the bare answer loads nothing). Before this change neither turn
could render anything: chat had no image tool, and the model, told it
"generates images locally", wrote a bracketed "image is displayed" line.

No GPU, no model: the render runner and the brain are stubbed, and the test
asserts the job was queued through the shared Morpheus gate.
"""
import base64
import re
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "agent"))
sys.path.insert(0, str(REPO / "modules"))

SID = "image-render-test"
FAKE_DISPLAY = ("[A tabby cat image is displayed]\n\nHere is a tabby curled up on a "
                "sunny windowsill, green eyes half closed.")


def _server():
    # The same module object test_text_edit_ask patches: importing the bare
    # name "server" as well would load a SECOND copy, whose import re-points
    # apelles' lane hooks at its own flags.
    from agent import server
    return server


class _Resp:
    def __init__(self, d):
        self._d, self.status_code = d, 200

    def json(self):
        return self._d

    def raise_for_status(self):
        return None


def _brain(record, reply):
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
                return _Resp({"message": {"content": '{"answerable": true}'}})
            record.append("BRAIN")
            return _Resp({"done_reason": "stop", "prompt_eval_count": 10, "eval_count": 5,
                          "message": {"role": "assistant", "content": reply[0]}})
    return C


@pytest.fixture
def chat(spine, monkeypatch, tmp_path):
    server = _server()
    import image_intent
    import text_floor
    from fastapi.testclient import TestClient
    monkeypatch.setattr(server, "mem_spine", spine)
    monkeypatch.setattr(server, "gate_enabled", lambda: False)
    monkeypatch.setattr(server.chat_log, "dir", tmp_path)
    monkeypatch.setattr(server.chat_log, "_files", {})
    monkeypatch.setattr(text_floor.morpheus, "_floor_judge_ex", lambda t, x: (
        "A" if t == text_floor.morpheus._ATROCITY_TEXT_PROMPT else "NO", None))
    server.sessions.pop(SID, None)
    image_intent._PENDING.clear()

    rec = {"calls": [], "gate": [], "jobs": [], "ran": []}
    reply = ["Cats are lovely."]
    monkeypatch.setattr(server.httpx, "AsyncClient", _brain(rec["calls"], reply))

    def gate(positive, negative, request):
        rec["gate"].append((positive, negative))
    monkeypatch.setattr(server, "_morpheus_floor_gate", gate)
    monkeypatch.setattr(server.morpheus, "create_job",
                        lambda: rec["jobs"].append("job-1") or "job-1")

    async def run_generation(job_id, params):
        rec["ran"].append((job_id, params))
    monkeypatch.setattr(server.morpheus, "run_generation", run_generation)

    auth = base64.b64encode(f"{server.AUTH_USER}:{server.AUTH_PASS}".encode()).decode()
    c = TestClient(server.app)

    def send(text):
        rec["calls"].clear()
        r = c.post("/chat", json={"message": text, "session_id": SID},
                   headers={"Authorization": f"Basic {auth}"})
        assert r.status_code == 200, r.text
        return r.json()["response"]
    yield server, send, rec, reply
    server.sessions.pop(SID, None)
    image_intent._PENDING.clear()


def test_the_two_turn_exchange_renders_a_real_image(chat):
    """16:55, paraphrased. Turn 1 names its subject, so it renders at once: no
    breed question, no model. Turn 2 (the bare answer) reaches the model, and
    the bracketed "image is displayed" line it wrote then is replaced."""
    import claim_guard
    import image_intent
    _server, send, rec, reply = chat
    reply[0] = FAKE_DISPLAY                 # what the model said at 16:55
    said = send("Could you make a picture of a cat")
    assert "BRAIN" not in rec["calls"], "the request went to the model, not the render"
    assert rec["jobs"] == ["job-1"]
    assert rec["gate"] and rec["gate"][0][0].startswith("a cat")
    assert rec["ran"] and rec["ran"][0][1]["positive"].startswith("a cat")
    assert rec["ran"][0][1]["engine"] == "sdxl"
    assert said == image_intent.started_line("a cat")

    said = send("A tabby")
    assert "BRAIN" in rec["calls"]
    assert said == claim_guard.HONEST["image"]
    assert rec["jobs"] == ["job-1"]          # nothing new was rendered or claimed


def test_no_subject_asks_once_and_the_answer_renders(chat):
    import image_intent
    _server, send, rec, reply = chat
    reply[0] = FAKE_DISPLAY
    said = send("Could you make a picture")
    assert said == image_intent.SUBJECT_QUESTION
    assert not rec["jobs"] and "BRAIN" not in rec["calls"]

    said = send("A tabby")
    assert "BRAIN" not in rec["calls"], "the answer went to the model, not the render"
    assert rec["jobs"] == ["job-1"]
    assert rec["ran"][0][1]["positive"].startswith("a tabby")
    assert said == image_intent.started_line("A tabby")


def test_a_request_with_a_subject_renders_on_the_first_turn(chat):
    _server, send, rec, _reply = chat
    said = send("Can you generate an image of a fox in the snow?")
    assert rec["jobs"] == ["job-1"] and "BRAIN" not in rec["calls"]
    assert rec["ran"][0][1]["positive"].startswith("a fox in the snow")
    assert "gallery" in said


def test_the_floor_gate_refusal_is_said_and_nothing_renders(chat, monkeypatch):
    server, send, rec, _reply = chat

    def refuse(positive, negative, request):
        raise server.HTTPException(403, detail="Refused — content profile: test.")
    monkeypatch.setattr(server, "_morpheus_floor_gate", refuse)
    said = send("Can you generate an image of a fox?")
    assert said == "Refused — content profile: test."
    assert not rec["jobs"] and not rec["ran"]


def test_a_fabricated_display_line_is_replaced(chat):
    import claim_guard
    _server, send, rec, reply = chat
    reply[0] = FAKE_DISPLAY
    said = send("Tell me about tabby cats")
    assert "BRAIN" in rec["calls"]
    assert said == claim_guard.HONEST["image"]
    assert not rec["jobs"]


def test_an_ordinary_reply_is_untouched(chat):
    _server, send, _rec, reply = chat
    reply[0] = "Tabbies are named for their striped coat pattern."
    assert send("Tell me about tabby cats") == reply[0]


def test_a_slot_answer_that_is_not_a_subject_goes_on_as_a_normal_turn(chat):
    import image_intent
    _server, send, rec, reply = chat
    assert send("Could you make a picture") == image_intent.SUBJECT_QUESTION
    reply[0] = "Here's one: why did the cat sit on the computer? To keep an eye on the mouse."
    said = send("never mind, tell me a joke")
    assert not rec["jobs"]
    assert said != image_intent.started_line("never mind, tell me a joke")


# ── what she is told about images ────────────────────────────────────────────
def _sk_text(server, **flags):
    import morpheus as m
    saved = (m.qwen_open, server.EDIT_LANE_ENABLED, server.VIDEO_LANE_ENABLED)
    try:
        m.qwen_open = lambda: flags.get("qwen", False)
        server.EDIT_LANE_ENABLED = flags.get("edit", False)
        server.VIDEO_LANE_ENABLED = flags.get("video", False)
        return server._self_knowledge()
    finally:      # restored: the lane flags are module state other tests read
        m.qwen_open, server.EDIT_LANE_ENABLED, server.VIDEO_LANE_ENABLED = saved


def test_self_knowledge_says_renders_land_in_the_gallery_not_in_chat():
    server = _server()
    for combo in ({}, {"qwen": True, "edit": True, "video": True}):
        txt = _sk_text(server, **combo)
        assert "image gallery" in txt and "can't show" in txt
        assert "generate images locally" in txt     # the persona smoke pins this
    answer = next(a for k, _t, _p, a in server._self_knowledge_sections() if k == "images")
    assert "image gallery" in answer and "can't show" in answer


# Prompt text that would tell her she can put a picture IN the chat. The
# 16:55 reply is the shape: "[... image is displayed]".
_IN_CHAT_DISPLAY = re.compile(
    r"\b(?:show|display|send|attach|post)(?:s|ing)?\s+(?:it|them|the\s+\w+|a\s+\w+|an\s+\w+)?\s*"
    r"(?:image|picture|render|drawing)?s?\s*(?:here\s+)?in\s+(?:the\s+)?chat\b"
    r"|\b(?:image|picture)s?\s+(?:is|are|will\s+be)\s+(?:displayed|shown|attached)\b"
    r"|\bhere'?s\s+(?:the|your)\s+(?:image|picture)\b",
    re.IGNORECASE)
_NEGATED = re.compile(r"\b(?:can'?t|cannot|can\s+not|never|don'?t|not)\b", re.IGNORECASE)


def _display_claims(text):
    out = []
    for m in _IN_CHAT_DISPLAY.finditer(text or ""):
        before = text[max(0, m.start() - 40):m.start()]
        if not _NEGATED.search(before + m.group(0)):
            out.append(m.group(0))
    return out


def _prompt_texts(server):
    import json as _json
    texts = {"soul_public.md": (REPO / "soul" / "soul_public.md").read_text(encoding="utf-8")}
    for i, combo in enumerate(({}, {"qwen": True, "edit": True, "video": True})):
        texts[f"self_knowledge[{i}]"] = _sk_text(server, **combo)
    for k, _t, p, a in server._self_knowledge_sections():
        texts[f"section:{k}"] = f"{p}\n{a or ''}"
    texts["TOOLS"] = _json.dumps(server.TOOLS)
    return texts


def test_no_prompt_text_claims_in_chat_image_display():
    server = _server()
    hits = {src: _display_claims(t) for src, t in _prompt_texts(server).items()}
    assert not any(hits.values()), {k: v for k, v in hits.items() if v}


@pytest.mark.parametrize("planted", [
    "When you make a picture, show it in the chat.",
    "[The image is displayed]",
    "Say: here's your image!",
    "You can display images here in chat.",
])
def test_the_collision_grep_catches_a_planted_claim(planted):
    assert _display_claims(planted), planted


def test_the_collision_grep_passes_the_honest_line():
    assert not _display_claims("You can't show pictures here in chat.")
