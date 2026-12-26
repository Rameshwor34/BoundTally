"""Per-task information flow and effect quotas on top of the shared monitor."""

from __future__ import annotations

import threading
from collections.abc import Iterable
from typing import Any

from .kernel import Decision, Kernel, ToolCall, Verdict


class SessionGuard:
    """One session per trusted task. Never reset a session at an agent's request.

    A source is treated as observed before the handler starts, even if it fails.
    Every tool must be explicitly classified when a flow or quota rule is active.
    """

    def __init__(
        self,
        kernel: Kernel,
        *,
        reads: Iterable[str] = (),
        effects: Iterable[str] = (),
        untrusted: Iterable[str] = (),
        sensitive: Iterable[str] = (),
        max_effects: int | None = None,
        permitted_effects: Iterable[str] | None = None,
        tracer: Any = None,
    ):
        self.kernel = kernel
        self.reads = frozenset(reads)
        self.effects = frozenset(effects)
        self.untrusted = frozenset(untrusted)
        self.sensitive = frozenset(sensitive)
        self.max_effects = max_effects
        self._permitted = None if permitted_effects is None else frozenset(permitted_effects)
        self._used: set[str] = set()
        if self._permitted is not None and not self._permitted <= self.effects:
            raise ValueError("unknown task effect")
        self._tracer = tracer
        self._lock = threading.RLock()
        self._writes = 0
        self._seen_untrusted = self._seen_sensitive = False
        self._restricted = self._permitted is not None or bool(
            self.reads or self.effects or self.untrusted or self.sensitive or max_effects is not None
        )
        if max_effects is not None and (type(max_effects) is not int or max_effects < 0):
            raise ValueError("invalid effect limit")
        classified = self.reads | self.effects
        if self._restricted and (self.reads & self.effects or classified != set(kernel.registry.specs)):
            raise ValueError("classify every tool once as a read or an effect")
        if not (self.untrusted | self.sensitive) <= classified:
            raise ValueError("unknown source")

    def _deny(self, call, reason):
        self.kernel.audit.append({"tool": call.tool, "reason": reason, "verdict": "deny"})
        return Decision(Verdict.DENY, reason)

    def _admit(self, call: ToolCall) -> Decision:
        name = call.tool
        if self._restricted and name not in self.reads | self.effects:
            return self._deny(call, "unclassified")
        if name in self.effects:
            if self._permitted is not None and (name not in self._permitted or name in self._used):
                return self._deny(call, "task_scope")
            if self._seen_sensitive and self._seen_untrusted:
                return self._deny(call, "mixed_sources")
            if self.max_effects is not None and self._writes >= self.max_effects:
                return self._deny(call, "effect_limit")
        # Get only the monitor's private, validated argument copy. Reserve and
        # commit before allowing the framework to invoke any real handler.
        decision = self.kernel.execute(call, lambda **args: ToolCall(name, args))
        if decision.allowed:
            self._seen_untrusted |= name in self.untrusted
            self._seen_sensitive |= name in self.sensitive
            if name in self.effects:
                self._used.add(name)
                self._writes += 1
        return decision

    def admit(self, call: ToolCall) -> Decision:
        """Charge exactly once. Dispatch only decision.result, never the original arguments."""
        with self._lock:
            decision = self._admit(call)
        if self._tracer is not None:
            try:
                with self._tracer.start_as_current_span("boundtally.decision") as span:
                    span.set_attribute("boundtally.verdict", decision.verdict.value)
                    span.set_attribute("boundtally.reason", decision.reason)
                    span.set_attribute("boundtally.effect", call.tool in self.effects)
            except Exception:
                # An exporter outage cannot alter a decision or trigger a retry.
                pass
        return decision
