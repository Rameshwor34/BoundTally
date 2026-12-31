"""Per-task information flow and effect quotas on top of the shared monitor."""

from __future__ import annotations

import copy
import functools
import inspect
import threading
from collections.abc import Iterable
from time import monotonic_ns
from typing import Any

from .kernel import Decision, Kernel, ToolCall, Verdict


class Refused(PermissionError):
    """A guarded function was not called. The message contains a reason code only."""


def _exact(value):
    """Compare JSON data with full type identity, including bool, int and float."""
    if type(value) is dict:
        if any(type(k) is not str for k in value):
            raise ValueError("expected string keys")
        return ("dict", tuple((k, _exact(value[k])) for k in sorted(value)))
    if type(value) is list:
        return ("list", tuple(_exact(x) for x in value))
    if type(value) is float:
        if not float("-inf") < value < float("inf"):
            raise ValueError("expected a finite number")
        return ("float", value.hex())
    if value is None or type(value) in (str, int, bool):
        return (type(value).__name__, value)
    raise ValueError("expected JSON arguments")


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
        max_calls: int | None = None,
        lifetime_seconds: int | None = None,
        permitted_effects: Iterable[str] | None = None,
        authorized_calls: Iterable[ToolCall] | None = None,
        tracer: Any = None,
    ):
        if max_calls is not None and (type(max_calls) is not int or max_calls < 0):
            raise ValueError("invalid call limit")
        if lifetime_seconds is not None and (type(lifetime_seconds) is not int or lifetime_seconds <= 0):
            raise ValueError("invalid session lifetime")
        self._deadline = None if lifetime_seconds is None else monotonic_ns() + lifetime_seconds * 1_000_000_000
        self._remaining = max_calls
        self._closed = False
        self._admitting = False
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
        self._calls = None
        if authorized_calls is not None:
            self._calls = set()
            for grant in authorized_calls:
                if grant.tool not in self.effects:
                    raise ValueError("only classified effects can receive an exact grant")
                key = (grant.tool, _exact(dict(grant.args)))
                if key in self._calls:
                    raise ValueError("duplicate exact grant")
                self._calls.add(key)
        self._tracer = tracer
        self._lock = threading.RLock()
        self._writes = 0
        self._seen_untrusted = self._seen_sensitive = False
        self._restricted = (
            self._calls is not None
            or self._permitted is not None
            or bool(self.reads or self.effects or self.untrusted or self.sensitive or max_effects is not None)
        )
        if max_effects is not None and (type(max_effects) is not int or max_effects < 0):
            raise ValueError("invalid effect limit")
        classified = self.reads | self.effects
        if self._restricted and (self.reads & self.effects or classified != set(kernel.registry.specs)):
            raise ValueError("classify every tool once as a read or an effect")
        if not (self.untrusted | self.sensitive) <= classified:
            raise ValueError("unknown source")

    def close(self) -> None:
        """Stop new admissions permanently. Already admitted work can still run."""
        with self._lock:
            self._closed = True

    def _deny(self, call, reason):
        self.kernel.audit.append({"tool": call.tool, "reason": reason, "verdict": "deny"})
        return Decision(Verdict.DENY, reason)

    def _admit(self, call: ToolCall) -> Decision:
        if self._closed:
            return self._deny(call, "session_closed")
        if self._deadline is not None and monotonic_ns() >= self._deadline:
            return self._deny(call, "session_expired")
        if self._remaining == 0:
            return self._deny(call, "call_limit")
        name = call.tool
        if self._restricted and name not in self.reads | self.effects:
            return self._deny(call, "unclassified")
        key = None
        if name in self.effects:
            if self._calls is not None:
                try:
                    call = ToolCall(name, copy.deepcopy(dict(call.args)))
                    key = (name, _exact(call.args))
                except (TypeError, ValueError, RecursionError):
                    return self._deny(call, "invalid_effect")
                if key not in self._calls:
                    return self._deny(call, "effect_mismatch")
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
            if self._remaining is not None:
                self._remaining -= 1
            self._seen_untrusted |= name in self.untrusted
            self._seen_sensitive |= name in self.sensitive
            if name in self.effects:
                if key is not None:
                    self._calls.remove(key)
                self._used.add(name)
                self._writes += 1
        return decision

    def admit(self, call: ToolCall) -> Decision:
        """Charge exactly once. Dispatch only decision.result, never the original arguments."""
        with self._lock:
            # Host callbacks may run inside the reentrant lock. Never let a
            # nested admission spend the same outstanding task allowance.
            if self._admitting:
                return self._deny(call, "admission_in_progress")
            self._admitting = True
            try:
                decision = self._admit(call)
            finally:
                self._admitting = False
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

    def tool(self, name: str):
        """Wrap a trusted sync or async function with a fixed JSON-compatible signature."""
        if name not in self.kernel.registry.specs:
            raise ValueError("unknown tool")

        def decorate(fn):
            signature = inspect.signature(fn)
            if inspect.isgeneratorfunction(fn) or inspect.isasyncgenfunction(fn):
                raise TypeError("streaming tools need an explicit dispatch adapter")
            for parameter in signature.parameters.values():
                if parameter.kind not in (parameter.POSITIONAL_OR_KEYWORD, parameter.KEYWORD_ONLY):
                    raise TypeError("expected named parameters")

            def approved(args, kwargs):
                bound = signature.bind(*args, **kwargs)
                bound.apply_defaults()
                decision = self.admit(ToolCall(name, bound.arguments))
                if not decision.allowed or not isinstance(decision.result, ToolCall):
                    raise Refused(decision.reason)
                return decision.result.args

            @functools.wraps(fn)
            def sync_call(*args, **kwargs):
                return fn(**approved(args, kwargs))

            @functools.wraps(fn)
            async def async_call(*args, **kwargs):
                return await fn(**approved(args, kwargs))

            return async_call if inspect.iscoroutinefunction(fn) else sync_call

        return decorate
