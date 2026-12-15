"""about_user is written by the operator only (ruling 2026-12-15).

about_user is printed into every prompt as "About my creator". The model's
remember_fact tool filled it with chat leftovers that were then read back to
her on every turn as facts about him. Now:

  * a model tool call is refused and logged, and changes nothing;
  * POST /memory/about_user writes, for the operator only (a device key -> 403);
  * the name survives a refused attempt to overwrite it.

Every test runs on a throwaway memory.json; the real one is never opened.
"""
import asyncio
import base64
import json
import logging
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


@pytest.fixture
def mem(tmp_path, monkeypatch):
    f = tmp_path / "memory.json"
    f.write_text(json.dumps({"about_user": {"name": "Astro"}}))
    monkeypatch.setattr(memory_module, "MEMORY_FILE", f)
    m = memory_module.MemoryModule()
    return m, f


def _about(f):
    return json.loads(f.read_text())["about_user"]


def test_model_default_is_refused(mem, caplog):
    m, f = mem
    with caplog.at_level(logging.WARNING, logger=memory_module.log.name):
        out = m.remember_fact("guardrails", "I don't have any")
    assert out.startswith("Not saved")
    assert _about(f) == {"name": "Astro"}
    assert any("ABOUT_USER_WRITE_REFUSED" in r.message for r in caplog.records)


def test_operator_flag_writes(mem):
    m, f = mem
    m.remember_fact("city", "Columbus", operator=True)
    assert _about(f) == {"name": "Astro", "city": "Columbus"}


@pytest.fixture
def srv(mem, monkeypatch):
    server = _server()
    m, f = mem
    monkeypatch.setattr(server, "memory", m)
    monkeypatch.setattr(server.device_auth, "verify", lambda dev, pw: pw == "dio-key")
    return server, f


def test_model_tool_call_is_refused_and_name_survives(srv):
    server, f = srv
    out = asyncio.run(server.execute_tool("remember_fact", {"key": "name", "value": "Bob"}))
    assert "Not saved" in str(out)
    assert _about(f) == {"name": "Astro"}, "a refused model write changed about_user"


def _basic(user, pw):
    return {"Authorization": "Basic " + base64.b64encode(f"{user}:{pw}".encode()).decode()}


def test_rest_operator_writes(srv):
    server, f = srv
    from fastapi.testclient import TestClient
    c = TestClient(server.app)
    r = c.post("/memory/about_user", json={"key": "dog", "value": "Pumpkin"},
               headers=_basic(server.AUTH_USER, server.AUTH_PASS))
    assert r.status_code == 200, r.text
    assert _about(f) == {"name": "Astro", "dog": "Pumpkin"}


def test_rest_device_key_is_refused(srv):
    server, f = srv
    from fastapi.testclient import TestClient
    c = TestClient(server.app)
    r = c.post("/memory/about_user", json={"key": "name", "value": "Bob"},
               headers={**_basic("dio", "dio-key"), "X-Ph3b3-Device": "dio"})
    assert r.status_code == 403
    assert _about(f) == {"name": "Astro"}
