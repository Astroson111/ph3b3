"""Room temperature from Dio's own sensor, not the weather (rulings 2026-12-17).

A "how warm is it in here?" question asked through Dio was answered by the weather
claim: outdoor conditions, about a room. These are the ruling's fixtures:
through Dio → her reading; from the panel → "Dio reads … where she is";
"what's the weather" → weather; a stale reading → no number; pressure → the
honest line. No GPU, no model, no network: weather and the brain are stubbed.
"""
import base64
import logging
import sys
import time
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "agent"))
sys.path.insert(0, str(REPO / "modules"))

import room_sense as rs

SID = "room-sense-test"
HDR = "t=22.4;traw=23.9;rh=41.2;src=sht30;age=1500"     # 72°F / 22°C, corrected


# ── pure: routing ────────────────────────────────────────────────────────────
@pytest.mark.parametrize("text,via,want", [
    ("How warm is it in here?", True, "room"),
    ("How warm is it in here?", False, "room"),
    ("what's the room temp", False, "room"),
    ("How humid is it in this room?", False, "room"),
    ("is it cold inside?", False, "room"),
    ("What's the temperature?", True, "room"),          # bare, through Dio
    ("What's the temperature?", False, None),           # bare, from the panel
    ("how warm is it", True, "room"),
    ("What's the humidity?", True, "room"),
    ("What's the weather?", True, None),
    ("What's the temperature outside?", True, None),
    ("what's the forecast for tomorrow", True, None),
    ("is it colder outside than in here?", True, None),  # outside wins, always
    ("what's the cpu temperature", True, None),
    ("What's the barometric pressure?", True, "pressure"),
    ("what's the air pressure in here", False, "pressure"),
    ("what's the pressure", True, "pressure"),
    ("what's my blood pressure supposed to be", True, None),
    ("tell me a joke", True, None),
])
def test_route(text, via, want):
    assert rs.route(text, via_sensor=via) == want


def test_the_weather_claim_steps_aside_for_room_wording():
    import intent_registry
    import weather_module  # noqa: F401  (registers the weather claim)
    for t in ("How warm is it in here?", "what's the room temperature",
              "what's the temperature inside", "what's the temp indoors"):
        c = intent_registry.resolve(t)
        assert c is None or c.module != "weather", t
    for t in ("What's the weather?", "what's the temperature outside",
              "What's the temperature?"):
        assert intent_registry.resolve(t).module == "weather", t


# ── pure: parsing, freshness, answers ───────────────────────────────────────
def test_header_and_heartbeat_parse_to_the_same_reading():
    now = 1_000_000.0
    a = rs.parse_header(HDR, now=now)
    b = rs.parse_heartbeat({"t": 22.4, "traw": 23.9, "rh": 41.2, "src": "sht30",
                            "age": 1500}, now=now)
    assert a == b
    assert a["t"] == 22.4 and a["traw"] == 23.9 and a["rh"] == 41.2
    assert a["at"] == now - 1.5


@pytest.mark.parametrize("bad", ["", "junk", "t=;rh=40", "t=nan", "t=400;rh=40"])
def test_a_bad_header_is_no_reading(bad):
    assert rs.parse_header(bad) is None


def test_the_answer_is_both_units_and_humidity_from_the_corrected_value():
    r = rs.parse_header(HDR)
    said = rs.answer("room", via_sensor=True, own=r, dio=None)
    assert said == "It's 72°F / 22°C in here, humidity 41%. Want the outside weather too?"
    said = rs.answer("room", via_sensor=False, own=None, dio=r)
    assert said == "Dio reads 72°F / 22°C where she is, humidity 41%."


def test_the_pressure_chips_die_temperature_is_not_a_room_reading():
    assert rs.parse_header("t=31.0;src=qmp6988;age=0") is None
    assert rs.parse_heartbeat({"t": 31.0, "src": "qmp6988", "age": 0}) is None


def test_no_humidity_is_not_invented():
    r = rs.parse_header("t=22.4;src=sht30;age=0")
    assert "humidity" not in rs.answer("room", via_sensor=False, own=None, dio=r)


def test_stale_or_missing_is_never_a_number():
    old = rs.parse_header(HDR, now=time.time() - rs.FRESH_S - 5)
    for said in (rs.answer("room", via_sensor=False, own=None, dio=old),
                 rs.answer("room", via_sensor=False, own=None, dio=None),
                 rs.answer("room", via_sensor=True, own=old, dio=None),
                 rs.answer("room", via_sensor=True, own=None, dio=None)):
        assert not any(ch.isdigit() for ch in said), said
    assert rs.answer("room", via_sensor=False, own=None, dio=old) == rs.STALE_LINE
    assert rs.FRESH_S == 180


def test_pressure_is_never_a_number():
    r = rs.parse_header(HDR)
    assert rs.answer("pressure", via_sensor=True, own=r, dio=r) == \
        "My pressure sensor isn't reading right yet."


def test_newest_reading_wins():
    rs._LATEST.clear()
    rs.note("dio", rs.parse_header("t=20;src=sht30;age=0", now=100.0))
    rs.note("dio", rs.parse_header("t=25;src=sht30;age=0", now=50.0))       # older, arrives late
    assert rs.latest("dio")["t"] == 20
    rs._LATEST.clear()


# ── through the server ───────────────────────────────────────────────────────
@pytest.fixture
def chat(spine, monkeypatch, tmp_path):
    from agent import server
    import text_floor
    from fastapi.testclient import TestClient
    monkeypatch.setattr(server, "mem_spine", spine)
    monkeypatch.setattr(server, "gate_enabled", lambda: False)
    monkeypatch.setattr(server.chat_log, "dir", tmp_path)
    monkeypatch.setattr(server.chat_log, "_files", {})
    monkeypatch.setattr(text_floor.morpheus, "_floor_judge_ex", lambda t, x: (
        "A" if t == text_floor.morpheus._ATROCITY_TEXT_PROMPT else "NO", None))
    # Dio proves herself with her own key; here every key she presents is hers.
    monkeypatch.setattr(server.device_auth, "verify", lambda d, s: d in ("dio", "stackchan"))
    monkeypatch.setattr(server.vision, "dio_host", None)

    async def weather(msg, sid):
        return "WEATHER"
    monkeypatch.setattr(server, "_answer_weather", weather)

    class NoBrain:
        def __init__(self, *a, **k):
            raise AssertionError("the model was asked")
    monkeypatch.setattr(server.httpx, "AsyncClient", NoBrain)
    rs._LATEST.clear()
    server.sessions.pop(SID, None)

    owner = base64.b64encode(f"{server.AUTH_USER}:{server.AUTH_PASS}".encode()).decode()
    dio = base64.b64encode(b"dio:her-own-key").decode()
    c = TestClient(server.app)

    def send(text, *, via="panel", env=None):
        h = {"Authorization": f"Basic {owner}"}
        if via == "dio":
            h = {"Authorization": f"Basic {dio}", "X-Ph3b3-Device": "dio"}
        if env:
            h["X-Ph3b3-Env"] = env
        r = c.post("/chat", json={"message": text, "session_id": SID}, headers=h)
        assert r.status_code == 200, r.text
        return r.json()["response"]

    def heartbeat(env):
        r = c.post("/argus/heartbeat", headers={"Authorization": f"Basic {dio}",
                                                 "X-Ph3b3-Device": "dio"},
                   json={"battery": 80, "rssi": -50, "uptime": 10, "free_heap": 1,
                         "firmware_hash": "x", "charging": True, "env": env})
        assert r.status_code == 200, r.text
    yield server, send, heartbeat
    rs._LATEST.clear()
    server.sessions.pop(SID, None)


def test_in_here_through_dio_is_her_reading(chat):
    _s, send, _hb = chat
    assert send("How warm is it in here?", via="dio", env=HDR) == \
        "It's 72°F / 22°C in here, humidity 41%. Want the outside weather too?"


def test_bare_question_through_dio_is_her_reading_and_from_the_panel_is_weather(chat):
    _s, send, _hb = chat
    assert send("What's the temperature?", via="dio", env=HDR).startswith("It's 72°F / 22°C")
    assert send("What's the temperature?") == "WEATHER"


def test_in_here_from_the_panel_is_dios_reading(chat):
    _s, send, heartbeat = chat
    heartbeat({"t": 22.4, "traw": 23.9, "rh": 41.2, "src": "sht30", "age": 900})
    assert send("How warm is it in here?") == \
        "Dio reads 72°F / 22°C where she is, humidity 41%."


def test_a_chat_header_also_refills_the_store(chat):
    _s, send, _hb = chat
    send("tell me the room temp", via="dio", env=HDR)
    assert send("how humid is it in here?").startswith("Dio reads 72°F / 22°C")


def test_the_weather_is_the_weather_even_through_dio(chat):
    _s, send, _hb = chat
    assert send("What's the weather?", via="dio", env=HDR) == "WEATHER"
    assert send("What's the weather?") == "WEATHER"


def test_a_stale_reading_is_never_a_number(chat):
    _s, send, heartbeat = chat
    heartbeat({"t": 22.4, "rh": 41.2, "src": "sht30", "age": (rs.FRESH_S + 60) * 1000})
    said = send("How warm is it in here?")
    assert said == rs.STALE_LINE
    assert not any(ch.isdigit() for ch in said)


def test_pressure_is_the_honest_line(chat):
    _s, send, _hb = chat
    assert send("What's the barometric pressure?", via="dio", env=HDR) == rs.PRESSURE_LINE
    assert send("what's the air pressure in here") == rs.PRESSURE_LINE


def test_an_unverified_header_is_not_stored(chat):
    """The env header is a claim: only a device that proved its key is believed."""
    _s, send, _hb = chat
    send("What's the weather?", env=HDR)         # the owner, not a device
    assert rs.latest("dio") is None


def test_the_turn_log_names_the_verified_device(chat, caplog):
    _s, send, _hb = chat
    with caplog.at_level(logging.INFO):
        send("How warm is it in here?", via="dio", env=HDR)
    turns = [r.getMessage() for r in caplog.records if r.getMessage().startswith("[turn]")]
    assert turns and "src=dio" in turns[-1], turns
