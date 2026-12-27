"""Hash-chained decision log. Editing or removing an earlier entry breaks every later hash.

Cutting entries off the end is only detectable if the latest `head` is kept somewhere else.
"""

from __future__ import annotations

import hashlib
import json
import threading
from pathlib import Path
from typing import Any

GENESIS = "0" * 64


def _digest(prev: str, body: str) -> str:
    return hashlib.sha256(f"{prev}\n{body}".encode()).hexdigest()


class AuditLog:
    def __init__(self, path: str | Path | None = None, *, decisions_only: bool = False):
        self.decisions_only = decisions_only
        self.path = Path(path) if path else None
        self.entries: list[dict[str, Any]] = []
        self.head = GENESIS
        self._lock = threading.Lock()
        if self.path and self.path.exists():
            self.entries = [json.loads(x) for x in self.path.read_text(encoding="utf-8").splitlines() if x]
            if not self.verify(self.entries):
                raise ValueError(f"audit log {self.path} fails verification")
            self.head = self.entries[-1]["hash"] if self.entries else GENESIS

    def append(self, event: dict[str, Any]) -> str:
        with self._lock:
            if self.decisions_only:
                # Retain only the monitor's fixed codes. Exclude even tool names,
                # which may be supplied by callers and carry private identifiers.
                codes = {
                    "ok", "tool_error", "unknown_tool", "bad_arguments", "untrusted_critical_value",
                    "rule", "review_pending", "budget", "no_capability", "internal_error", "unclassified",
                    "task_scope", "mixed_sources", "effect_limit", "effect_mismatch", "invalid_effect",
                }
                verdict = event.get("verdict")
                reason = event.get("reason")
                event = {
                    "verdict": verdict if verdict in ("allow", "deny") else "other",
                    "reason": reason if isinstance(reason, str) and reason in codes else "other",
                }
            body = json.dumps(event, sort_keys=True, default=str)
            entry = {"prev": self.head, "event": json.loads(body), "hash": _digest(self.head, body)}
            if self.path:
                with self.path.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(entry, sort_keys=True) + "\n")
            self.entries.append(entry)
            self.head = entry["hash"]
            return self.head

    @staticmethod
    def verify(entries: list[dict[str, Any]], head: str | None = None) -> bool:
        if not isinstance(entries, list):
            return False
        prev = GENESIS
        for e in entries:
            if not isinstance(e, dict) or set(e) != {"event", "hash", "prev"} or not isinstance(e["event"], dict):
                return False
            if e["prev"] != prev or e["hash"] != _digest(prev, json.dumps(e["event"], sort_keys=True)):
                return False
            prev = e["hash"]
        return head is None or head == prev
