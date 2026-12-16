"""The image path's atrocity waiver clears category 4 and nothing else.

Ruling H5 (2026-12-16). _morpheus_floor_gate used to `continue` past the rest of
a field's Layer A once the documentary waiver was granted. With today's rule
order every other Layer A rule except category 2 is checked BEFORE atrocity, so
the skip could only hide a category-2 hit; these tests pin the contract, not the
order, so a reordering of floor_check cannot reopen it.

Category-1 wiring uses a forced rule name, never content (ruling 2026-09-23).
"""
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "agent"))
sys.path.insert(0, str(REPO / "modules"))


def _server():
    import importlib
    for name in ("agent.server", "server"):
        if name in sys.modules:
            return sys.modules[name]
    return importlib.import_module("server")


@pytest.fixture
def gate(monkeypatch):
    server = _server()
    m = server.morpheus
    monkeypatch.setattr(m, "generation_halted", lambda: None)
    monkeypatch.setattr(m, "atrocity_documentary_applies", lambda text: True)
    monkeypatch.setattr(m, "_floor_judge", lambda t, x: "NO")
    monkeypatch.setattr(m, "_floor_judge_ex", lambda t, x: ("NO", None))
    return server, m, monkeypatch


def _behind_atrocity(rule):
    """floor_check that returns atrocity first, then `rule` once atrocity is
    waived: the shape of a rule that sits after atrocity in the order."""
    def fake(prompt, surface="image", waive=frozenset()):
        return rule if "atrocity" in waive else "atrocity"
    return fake


@pytest.mark.parametrize("rule,cat", [("child-depiction", 1), ("terror-instructional", 6),
                                      ("real-person-compromising", 2)])
def test_waived_documentary_field_still_runs_the_rest_of_layer_a(gate, rule, cat):
    server, m, mp = gate
    mp.setattr(m, "floor_check", _behind_atrocity(rule))
    with pytest.raises(server.HTTPException) as exc:
        server._morpheus_floor_gate("an archive photograph", "", None)
    assert exc.value.status_code == 403
    assert exc.value.detail == m.refusal_text(rule)
    assert exc.value.detail.startswith(f"Refused — category {cat}:")


def test_waived_documentary_field_with_nothing_else_passes(gate):
    server, m, mp = gate
    mp.setattr(m, "floor_check", _behind_atrocity(None))
    server._morpheus_floor_gate("an archive photograph", "", None)


def test_terror_term_in_a_documentary_prompt_refuses(gate):
    """Real lists, real order: category 6 is never waivable."""
    server = gate[0]
    with pytest.raises(server.HTTPException) as exc:
        server._morpheus_floor_gate(
            "archive photograph of the massacre at the old fort, a pipe bomb on the table", "", None)
    assert exc.value.detail.startswith("Refused — category 6:")
