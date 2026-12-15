"""The anomaly log is read on demand, never injected (ruling 2026-12-15).

The newest anomaly rode every system prompt. A July 11 entry ("a faint
whisper…") leaked into her replies for months, once as "Here is the prompt I
received from my creator". The log is investigation data and is kept intact;
it is no longer in the prompt and is answered deterministically when asked
for. The text used here is a neutral stand-in.
"""
import asyncio
import json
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

import memory_module  # noqa: E402

MARKER = "a kettle clicked twice with nobody in the kitchen"


@pytest.fixture
def mem(tmp_path, monkeypatch):
    f = tmp_path / "memory.json"
    f.write_text(json.dumps({
        "about_user": {"name": "Astro"}, "first_boot": "2026-06-01T00:00:00",
        "anomalies": [{"time": "2026-07-11T17:11:18", "description": MARKER,
                       "source": "camera"}]}))
    monkeypatch.setattr(memory_module, "MEMORY_FILE", f)
    return memory_module.MemoryModule(), f


def test_anomaly_not_in_context(mem):
    m, _ = mem
    out = m.as_context()
    assert MARKER not in out and "Anomalies logged" not in out


def test_anomaly_not_in_rendered_system_prompt(mem, monkeypatch):
    server = _server()
    m, _ = mem
    monkeypatch.setattr(server, "memory", m)
    assert MARKER not in server.system_prompt()


def test_log_itself_is_untouched(mem):
    m, f = mem
    m.as_context()
    assert json.loads(f.read_text())["anomalies"][0]["description"] == MARKER


@pytest.mark.parametrize("text", [
    "show me the anomaly log", "what anomalies have you logged?",
    "any anomalies today?", "how many anomalies are there",
    "tell me about the anomalies", "Phoebe, list anomalies",
])
def test_explicit_ask(text):
    assert memory_module.is_anomaly_question(text)


@pytest.mark.parametrize("text", [
    "that's an anomaly in the data", "the results looked anomalous", "what time is it",
])
def test_not_an_ask(text):
    assert not memory_module.is_anomaly_question(text)


def test_ask_answers_from_the_log(mem, monkeypatch):
    server = _server()
    m, _ = mem
    monkeypatch.setattr(server, "memory", m)
    said = asyncio.run(server._dispatch_claim(server._AnomalyAsk(), "show me the anomaly log",
                                              "panel-X", "nyx"))
    assert MARKER in said and "2026-07-11 17:11" in said and "in my log" in said


def test_empty_log(tmp_path, monkeypatch):
    f = tmp_path / "memory.json"
    f.write_text(json.dumps({"first_boot": "2026-06-01T00:00:00"}))
    monkeypatch.setattr(memory_module, "MEMORY_FILE", f)
    assert memory_module.MemoryModule().anomaly_answer() == "I haven't logged any anomalies."
