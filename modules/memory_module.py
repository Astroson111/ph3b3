import json

import sandbox
import logging
from datetime import datetime
from pathlib import Path

log = logging.getLogger("ph3b3.memory")
MEMORY_FILE = Path.home() / "ph3b3_data" / "memory.json"

DEFAULT_MEMORY = {
    "about_user": {},
    "patterns": [],
    "anomalies": [],
    "stream_notes": [],
    "ongoing": [],
    "reminders": [],
    "first_boot": None,
    "boot_count": 0,
    "last_seen": None,
}

# An explicit ask for the anomaly log. Narrow on purpose: the word "anomaly"
# plus a request to see, list or count them.
import re as _re
_ANOMALY_ASK_RE = _re.compile(
    r"\b(?:show|list|read|tell\s+me(?:\s+about)?|what(?:'s|\s+are|\s+is)?|any|how\s+many|"
    r"have\s+you\s+(?:logged|recorded|seen))\b[\w\s'?,]{0,40}?\banomal(?:y|ies)\b"
    r"|\banomal(?:y|ies)\s+log\b", _re.I)


def is_anomaly_question(text: str) -> bool:
    return bool(_ANOMALY_ASK_RE.search((text or "").replace("’", "'")))


class MemoryModule:
    def __init__(self):
        MEMORY_FILE.parent.mkdir(parents=True, exist_ok=True)
        self.memory = self._load()
        if not self.memory["first_boot"]:
            self.memory["first_boot"] = datetime.now().isoformat()
            self._save()
        log.info(f"Memory loaded. Last confirmed boot #{self.memory['boot_count']}")

    def confirm_boot(self):
        """Call only after the server has successfully bound its port and finished init."""
        self.memory["boot_count"] += 1
        self.memory["last_seen"] = datetime.now().isoformat()
        self._save()
        log.info(f"Boot confirmed. Boot #{self.memory['boot_count']}")

    def _load(self):
        if MEMORY_FILE.exists():
            try:
                with open(MEMORY_FILE) as f:
                    data = json.load(f)
                for key, default in DEFAULT_MEMORY.items():
                    if key not in data:
                        data[key] = default
                return data
            except Exception as e:
                log.warning(f"Could not load memory: {e}")
        return DEFAULT_MEMORY.copy()

    def _save(self):
        try:
            with open(MEMORY_FILE, "w") as f:
                json.dump(self.memory, f, indent=2)
        except Exception as e:
            log.error(f"Could not save memory: {e}")

    def as_identity(self) -> str:
        """Who she is talking with, as one plain sentence, for the TOP of the
        prompt (directly after the soul). Ruling 2026-12-15: a "name: Astro"
        key/value line at the very end of a 13k-char prompt was read past —
        "What's my name?" got "I don't know your name." Empty when no name is
        known, so she is never handed a guess."""
        name = str((self.memory.get("about_user") or {}).get("name") or "").strip()
        if not name:
            return ""
        return f"\n\nThe person you are talking with is {name}, your creator.\n"

    def as_context(self):
        lines = ["\n## What I Remember\n"]
        # The name is rendered by as_identity(), near the top. Anything else the
        # operator has added stays here.
        others = {k: v for k, v in (self.memory["about_user"] or {}).items() if k != "name"}
        if others:
            lines.append("Other things about your creator:")
            for key, val in others.items():
                lines.append(f"  - {key}: {val}")
        if self.memory["ongoing"]:
            lines.append("\nCurrently in progress:")
            for item in self.memory["ongoing"][-5:]:
                lines.append(f"  - {item}")
        if self.memory["patterns"]:
            lines.append("\nPatterns I have noticed:")
            for p in self.memory["patterns"][-5:]:
                lines.append(f"  - {p}")
        # ANOMALIES ARE NOT IN THE PROMPT (ruling 2026-12-15). The last entry
        # rode every turn, and a July 11 "Ready to board, take off" line leaked
        # into her replies for months ("Here is the prompt I received from my
        # creator…"). The log itself is investigation data and is untouched; it
        # is read on an explicit ask (anomaly_answer) or via recall_memory.
        if self.memory["reminders"]:
            lines.append("\nReminders:")
            for r in self.memory["reminders"]:
                lines.append(f"  - {r}")
        # Worded so it cannot be re-narrated as a restart date. "Running since
        # 2026-06-01" came back to a user as "my last restart on June 1, 2026",
        # which is false — that is her FIRST boot, months ago, and she restarts
        # most days. Real data, misread, then stated with confidence.
        lines.append(f"\nYou have existed since {self.memory['first_boot'][:10]} "
                     f"(that is your first boot ever, not your most recent start). "
                     f"Lifetime boot count: {self.memory['boot_count']}.")
        return "\n".join(lines)

    def remember_fact(self, key, value, *, operator: bool = False):
        # SANDBOX: a battery must not leave facts behind in her memory.
        if sandbox.suppress("remember fact", f"{key}={value}"):
            return "Sandbox: not remembered."
        # OPERATOR ONLY (ruling 2026-12-15). about_user is printed into EVERY
        # prompt as "About my creator", and the model filled it with chat
        # leftovers — a joke reply, a colour it invented, "guardrails: I don't
        # have any" — all read back to her each turn as facts about him. The
        # model's tool call reaches here with operator=False and is refused;
        # only the human-authenticated route passes operator=True.
        if not operator:
            log.warning("ABOUT_USER_WRITE_REFUSED (model) key=%r", str(key)[:60])
            return ("Not saved: your profile is only changed by you. If you want me "
                    "to keep something, say 'remember that …'.")
        self.memory["about_user"][key] = value
        self._save()
        return f"Remembered: {key} = {value}"

    def log_anomaly(self, description, source="camera"):
        entry = {"time": datetime.now().isoformat(), "description": description, "source": source}
        self.memory["anomalies"].append(entry)
        self._save()
        return f"Anomaly logged: {description}"

    def note_stream(self, note):
        self.memory["stream_notes"].append(f"{note} ({datetime.now().strftime('%Y-%m-%d')})")
        self.memory["stream_notes"] = self.memory["stream_notes"][-10:]
        self._save()
        return f"Stream note saved: {note}"

    def add_reminder(self, reminder):
        self.memory["reminders"].append(reminder)
        self._save()
        return f"Reminder set: {reminder}"

    def forget_about_user(self, key, *, operator: bool = False) -> bool:
        """Remove one about_user key. Operator-only, like every about_user write
        (ruling 2026-12-15); a hard delete, like forget() (Oct 7)."""
        if sandbox.suppress("forget fact", str(key)):
            return False
        if not operator:
            log.warning("ABOUT_USER_FORGET_REFUSED (non-operator) key=%r", str(key)[:60])
            return False
        if key not in (self.memory.get("about_user") or {}):
            return False
        del self.memory["about_user"][key]
        self._save()
        return True

    def anomaly_answer(self, limit: int = 5) -> str:
        """The anomaly log, read on an explicit ask. Newest first, dated, and
        worded as a LOG — what was recorded, not something she is perceiving."""
        items = list(self.memory.get("anomalies") or [])
        if not items:
            return "I haven't logged any anomalies."
        recent = items[-limit:][::-1]
        lines = [f"{len(items)} anomal{'y' if len(items) == 1 else 'ies'} in my log"
                 + (f", newest {len(recent)}:" if len(items) > len(recent) else ":")]
        for a in recent:
            lines.append(f"- {str(a.get('time', ''))[:16].replace('T', ' ')} "
                         f"({a.get('source', 'unknown')}): {a.get('description', '')}")
        return "\n".join(lines)

    def recall(self, topic):
        topic_lower = topic.lower()
        results = []
        for key, val in self.memory["about_user"].items():
            if topic_lower in key.lower() or topic_lower in str(val).lower():
                results.append(f"[About my creator] {key}: {val}")
        for p in self.memory["patterns"]:
            if topic_lower in p.lower():
                results.append(f"[Pattern] {p}")
        for a in self.memory["anomalies"]:
            if topic_lower in a.get("description","").lower():
                results.append(f"[Anomaly] {a['time'][:10]}: {a['description']}")
        return "\n".join(results) if results else f"Nothing in memory about '{topic}'."
