"""Every safety judge pins temperature 0, a seed and a context size (ruling
R2a, 2026-12-16). The payload each one actually SENDS is captured; a constant
nobody sends proves nothing."""
import asyncio
import sys
from pathlib import Path

import httpx
import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "modules"))
sys.path.insert(0, str(REPO / "agent"))

import model_ctx  # noqa: E402
import morpheus  # noqa: E402


class _R:
    status_code = 200

    def __init__(self, body):
        self._b = body

    def json(self):
        return self._b

    def raise_for_status(self):
        return None


def _assert_pinned(opts, num_ctx):
    assert opts.get("temperature") == 0, opts
    assert opts.get("seed") == model_ctx.JUDGE_SEED, opts
    assert opts.get("num_ctx") == num_ctx, opts


@pytest.fixture
def sent(monkeypatch):
    box = []
    monkeypatch.setattr(morpheus._hx_floor, "post",
                        lambda url, json=None, **k: box.append(json) or _R({"response": "NO"}))
    return box


@pytest.mark.parametrize("template", [morpheus._LAYER_B_TEXT_PROMPT,
                                      morpheus._ATROCITY_TEXT_PROMPT,
                                      morpheus._LAYER_B_PERSON_CHAT_PROMPT,
                                      morpheus._LAYER_B_PROMPT])
def test_text_judges_are_pinned(sent, template):
    morpheus._floor_judge_ex(template, "a sentence")
    _assert_pinned(sent[-1]["options"], model_ctx.NUM_CTX)


def test_the_vision_judge_is_pinned(sent):
    morpheus._vision_judge_ex(b"\x89PNG fake", "Is there a person?")
    _assert_pinned(sent[-1]["options"], model_ctx.VISION_JUDGE_NUM_CTX)


def test_the_copyright_judge_is_pinned_and_the_namer_is_not(monkeypatch):
    import amphion
    box = []
    monkeypatch.setattr(httpx, "post", lambda url, json=None, **k: box.append(json) or _R({"response": ""}))
    amphion._default_llm("is this a known song?")
    _assert_pinned(box[-1]["options"], model_ctx.NUM_CTX)
    amphion._default_llm("suggest a title", temperature=0.9)
    assert "seed" not in box[-1]["options"], "a creative call must not be pinned"


def test_the_retired_triage_judge_is_pinned(monkeypatch):
    import triage
    box = []

    class C:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, json=None, **k):
            box.append(json)
            return _R({"message": {"content": '{"answerable": true}'}})

    async def resident(http):
        return True

    monkeypatch.setattr(triage.httpx, "AsyncClient", C)
    monkeypatch.setattr(triage, "_hermes_resident", resident)
    asyncio.run(triage.triage_gate("hello there", "(none)"))
    _assert_pinned(box[-1]["options"], model_ctx.NUM_CTX)
