"""Room temperature and humidity from a device's own sensor (rulings 2026-12-17).

Before this, a "how warm is it in here?" question asked through Dio was answered
by the weather claim: outdoor conditions for the configured town, about a room
the asker was standing in. Dio carries an ENV-III unit (SHT30 temperature and
humidity, QMP6988 pressure) that was read only inside Ghost Hunting.

Now her firmware reads it from boot and sends the latest reading two ways:

  * on every chat request, as the X-Ph3b3-Env header, so a question asked
    THROUGH her is answered from a reading seconds old;
  * in her 60 s heartbeat, as an "env" object, so a question asked from the
    panel can be answered from the latest one.

Routing (the room claim is checked BEFORE the weather claim):

  * outside / outdoors / weather / forecast       -> weather, always
  * pressure / barometer                          -> PRESSURE_LINE, never a
    number (the QMP6988 conversion is wrong; every synced reading is 678.9 Pa)
  * room wording, from anywhere                   -> the room reading
  * any temperature or humidity question asked
    through a device that sent a reading          -> that reading, first person,
                                                     with an offer of the weather

A reading older than FRESH_S is never spoken as a number. Every answer gives
°F and °C, plus humidity when the SHT30 supplied it. Temperatures are the
CORRECTED value (raw + the device's own env/t_off offset); raw travels too.
"""
from __future__ import annotations

import re
import time

FRESH_S = 180            # two missed 60 s heartbeats

PRESSURE_LINE = "My pressure sensor isn't reading right yet."
STALE_LINE = "Dio hasn't reported in a few minutes, so I don't have a room reading."
NEVER_LINE = "Dio hasn't sent me a room reading yet, so I don't have one."
OWN_UNAVAILABLE = "I can't read my room sensor right now."
WEATHER_OFFER = "Want the outside weather too?"

# device -> {"t": °C corrected, "traw": °C raw, "rh": %|None, "src": str, "at": epoch}
_LATEST: dict[str, dict] = {}

_OUTSIDE_RE = re.compile(r"\b(?:outside|outdoors?|out\s+there|weather|forecast)\b", re.I)
_ROOM_RE = re.compile(
    r"\b(?:in\s+here|this\s+room|in\s+the\s+room|indoors?|inside|room\s+temp\w*)\b", re.I)
_TEMP_RE = re.compile(
    r"\b(?:temperature|temp|humidity|humid)\b"
    r"|\bhow\s+(?:hot|cold|warm|cool|chilly|humid|muggy)\s+is\s+it\b"
    r"|\bis\s+it\s+(?:hot|cold|warm|cool|chilly|humid|muggy|stuffy)\b", re.I)
# The same hardware words the weather claim steps aside for: a CPU is not a room.
_HARDWARE_RE = re.compile(
    r"\b(?:cpu|gpu|processor|graphics\s+card|system|server|nyx|drive|disk|nvme|battery|"
    r"core|chip|board)\b", re.I)
_PRESSURE_RE = re.compile(
    r"\b(?:barometric|atmospheric|air)\s+pressure\b|\bbarometer\b"
    r"|\bpressure\s+(?:in\s+here|in\s+this\s+room|in\s+the\s+room|inside|indoors?)\b"
    r"|^\W*(?:what'?s|what\s+is)\s+the\s+pressure\b", re.I)


def route(text: str, *, via_sensor: bool) -> str | None:
    """"room", "pressure", or None (not ours: weather or anything else).

    via_sensor: the turn arrived through a device that carries the sensor (it
    sent the X-Ph3b3-Env header, or it is Dio), so a bare temperature question
    is about the room that device is in."""
    t = text or ""
    if not t.strip() or _OUTSIDE_RE.search(t) or _HARDWARE_RE.search(t):
        return None
    if _PRESSURE_RE.search(t):
        return "pressure"
    if not _TEMP_RE.search(t):
        return None
    if _ROOM_RE.search(t) or via_sensor:
        return "room"
    return None


def _f(x):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if -60.0 < v < 100.0 else None


def _reading(t, traw, rh, src, age_ms, now=None) -> dict | None:
    # Only the SHT30 is a room sensor. The QMP6988's die temperature sits next
    # to a warm regulator (and its conversion is wrong anyway): not a room.
    t = _f(t)
    if t is None or str(src or "") != "sht30":
        return None
    try:
        age = max(0, int(age_ms or 0))
    except (TypeError, ValueError):
        age = 0
    h = _f(rh)
    return {"t": t, "traw": _f(traw), "rh": h if (h is not None and 0 <= h <= 100) else None,
            "src": str(src or "")[:16], "at": (now or time.time()) - age / 1000.0}


def parse_header(value: str, now=None) -> dict | None:
    """X-Ph3b3-Env: "t=22.41;traw=22.91;rh=41.2;src=sht30;age=1234"."""
    if not value:
        return None
    kv = {}
    for part in str(value).split(";"):
        k, _, v = part.partition("=")
        kv[k.strip()] = v.strip()
    return _reading(kv.get("t"), kv.get("traw"), kv.get("rh"), kv.get("src"),
                    kv.get("age"), now)


def parse_heartbeat(env, now=None) -> dict | None:
    """The heartbeat's "env" object: {"t", "traw", "rh", "src", "age"}."""
    if not isinstance(env, dict):
        return None
    return _reading(env.get("t"), env.get("traw"), env.get("rh"), env.get("src"),
                    env.get("age"), now)


def note(device: str, reading: dict | None) -> None:
    """Keep the newest reading per device (in memory; the heartbeat refills it)."""
    if not device or not reading:
        return
    old = _LATEST.get(device)
    if old is None or reading["at"] >= old["at"]:
        _LATEST[device] = reading


def latest(device: str) -> dict | None:
    return _LATEST.get(device)


def fresh(reading: dict | None, now=None) -> bool:
    return bool(reading) and (now or time.time()) - reading["at"] <= FRESH_S


def _numbers(r: dict) -> str:
    c = r["t"]
    return f"{round(c * 9 / 5 + 32)}°F / {round(c)}°C"


def _humidity(r: dict) -> str:
    return f", humidity {round(r['rh'])}%" if r.get("rh") is not None else ""


def answer(kind: str, *, via_sensor: bool, own: dict | None, dio: dict | None,
           now=None) -> str:
    """The spoken answer. Asked through the sensor device: `own` is its reading
    (from this request's header, else its latest heartbeat), spoken in the first
    person. Asked from anywhere else: `dio` is Dio's latest stored reading."""
    if kind == "pressure":
        return PRESSURE_LINE
    if via_sensor:
        if not fresh(own, now):
            return OWN_UNAVAILABLE
        return f"It's {_numbers(own)} in here{_humidity(own)}. {WEATHER_OFFER}"
    if dio is None:
        return NEVER_LINE
    if not fresh(dio, now):
        return STALE_LINE
    return f"Dio reads {_numbers(dio)} where she is{_humidity(dio)}."
