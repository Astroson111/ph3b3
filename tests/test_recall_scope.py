"""Which Mnemosyne hits auto-recall injects (rulings 2026-12-15).

The panel's session id is permanent (localStorage ph3b3_sid), so a rule that
skipped every row from "this session" hid everything ever said in the panel
from the panel, including facts the user explicitly asked her to keep.

  * a kind=fact row is ALWAYS eligible, whatever session wrote it;
  * other rows are skipped only when the live server-side history for this
    session already carries them. A restart empties that history, so after a
    reboot they are recallable again.
"""
import sys
from pathlib import Path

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


def _srv():
    server = _server()
    return server


def test_explicit_fact_recalled_in_the_session_that_wrote_it(spine, wait_vec, monkeypatch):
    server = _srv()
    monkeypatch.setattr(server, "mem_spine", spine)
    said = server._remember_explicit_fact("my dog is Pumpkin", "panel-X", "nyx")
    assert "Pumpkin" in said
    assert wait_vec(spine, 1)
    hits = spine.recall("What's my dog's name?", server.MNEMO_RECALL_K)
    kept = server._recall_eligible(hits, "panel-X", [])
    assert [h["text"] for h in kept] == ["my dog is Pumpkin"]


def _hit(text, kind="conversation", sid="panel-X", score=0.9):
    return {"text": text, "kind": kind, "session_id": sid, "score": score}


def test_fact_eligible_even_when_in_live_history():
    server = _srv()
    history = [{"role": "user", "content": "my dog is Pumpkin"}]
    kept = server._recall_eligible([_hit("my dog is Pumpkin", kind="fact")], "panel-X", history)
    assert len(kept) == 1


def test_threshold_still_applies_to_facts():
    server = _srv()
    kept = server._recall_eligible([_hit("x", kind="fact", score=0.01)], "panel-X", [])
    assert kept == []


def test_other_session_rows_are_eligible():
    server = _srv()
    kept = server._recall_eligible([_hit("told iris", sid="iris-1")], "panel-X", [])
    assert len(kept) == 1


# ── skip scope: the live history, not the session id ────────────────────────

def test_same_session_row_not_in_history_is_eligible():
    """After a restart the history is empty: what was said before is recallable."""
    server = _srv()
    kept = server._recall_eligible([_hit("my sister lives in Ohio")], "panel-X", [])
    assert len(kept) == 1


def test_same_session_row_already_in_history_is_skipped():
    server = _srv()
    history = [{"role": "system", "content": "soul"},
               {"role": "user", "content": "my sister lives in Ohio"}]
    kept = server._recall_eligible([_hit("my sister lives in Ohio")], "panel-X", history)
    assert kept == []


def test_assistant_text_in_history_does_not_suppress():
    server = _srv()
    history = [{"role": "assistant", "content": "my sister lives in Ohio"}]
    kept = server._recall_eligible([_hit("my sister lives in Ohio")], "panel-X", history)
    assert len(kept) == 1
