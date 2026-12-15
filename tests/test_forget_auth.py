"""POST /mnemosyne/forget is operator-only (ruling 2026-12-15).

forget() is a hard delete. Any authenticated caller used to be able to run it,
so a device key (Iris, Dio) could wipe a whole session's memories, explicit
facts included. Now a device key gets 403 and nothing is deleted.
"""
import base64
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "agent"))
sys.path.insert(0, str(REPO / "modules"))


def _server():
    import importlib
    for name in ("agent.server", "server"):
        if name in sys.modules:
            return sys.modules[name]
    return importlib.import_module("server")


def _basic(user, pw):
    return {"Authorization": "Basic " + base64.b64encode(f"{user}:{pw}".encode()).decode()}


def _setup(spine, monkeypatch):
    server = _server()
    from fastapi.testclient import TestClient
    monkeypatch.setattr(server, "mem_spine", spine)
    monkeypatch.setattr(server.device_auth, "verify", lambda dev, pw: pw == "iris-key")
    spine.remember("my dog's name is Pumpkin", "nyx", "panel-F", kind="fact")
    return server, TestClient(server.app)


def _rows(spine):
    return spine._db.execute("SELECT count(*) FROM memories").fetchone()[0]


def test_device_key_cannot_forget(spine, monkeypatch):
    server, c = _setup(spine, monkeypatch)
    r = c.post("/mnemosyne/forget", json={"session_id": "panel-F"},
               headers={**_basic("iris", "iris-key"), "X-Ph3b3-Device": "iris"})
    assert r.status_code == 403
    assert _rows(spine) == 1, "a device key deleted memories"


def test_operator_can_forget(spine, monkeypatch):
    server, c = _setup(spine, monkeypatch)
    r = c.post("/mnemosyne/forget", json={"session_id": "panel-F"},
               headers=_basic(server.AUTH_USER, server.AUTH_PASS))
    assert r.status_code == 200 and r.json()["deleted_count"] == 1
    assert _rows(spine) == 0
