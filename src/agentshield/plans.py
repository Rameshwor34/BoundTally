"""Admission of known batches. No provider transactions or durable retry semantics."""

from __future__ import annotations

import json
import threading
from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from math import gcd
from typing import Any

from .effects import Charge
from .kernel import ToolCall
from .ledger import RobustLedger

MAX_STEPS = 1024


def _encode(call: ToolCall) -> str:
    """Freeze the exact JSON values used for pricing, including types."""
    if not isinstance(call.tool, str) or not call.tool:
        raise ValueError("tool name required")

    def check(value):
        if type(value) is dict:
            for key, item in value.items():
                if type(key) is not str:
                    raise ValueError("expected string keys")
                check(item)
        elif type(value) is list:
            for item in value:
                check(item)
        elif value is not None and type(value) not in (int, float, bool, str):
            raise ValueError("expected JSON values")

    args = dict(call.args)
    check(args)
    return json.dumps([call.tool, args], sort_keys=True, allow_nan=False, separators=(",", ":"))


class FundedPlan:
    """Precharge a fixed sequence on one ledger before its first effect.

    A trusted caller supplies conservative pricing and a dispatcher which still
    enforces all non-budget checks. A dispatch error stops the sequence. Funding
    stays spent even if the outcome is unknown or later steps are abandoned.
    """

    def __init__(
        self,
        ledger: RobustLedger,
        calls: Sequence[ToolCall],
        price: Callable[[ToolCall], Iterable[Charge]],
    ):
        if not 0 < len(calls) <= MAX_STEPS:
            raise ValueError("invalid number of steps")
        self._steps = tuple(_encode(c) for c in calls)
        self._next = 0
        self._lock = threading.RLock()
        self._busy = False
        charges = tuple(c for step in self._steps for c in price(ToolCall(*json.loads(step))))
        if any(type(c) is not Charge for c in charges):
            raise ValueError("invalid price")
        ledger.commit(ledger.reserve(charges))

    def dispatch(self, expected: ToolCall, invoke: Callable[[ToolCall], Any]) -> Any:
        with self._lock:
            if self._busy or self._next == len(self._steps) or self._steps[self._next] != _encode(expected):
                raise PermissionError("unexpected or consumed plan step")
            current = self._next
            # Fail closed on exceptions, interruptions and nested dispatch.
            self._next = len(self._steps)
            self._busy = True
            try:
                result = invoke(ToolCall(*json.loads(self._steps[current])))
                self._next = current + 1
                return result
            finally:
                self._busy = False


def balanced_batch(charges: Sequence[Charge], budget: int, *, gamma: int | None = 1) -> tuple[int, ...]:
    """Select independent jobs for a fresh budget covering one loss dimension.

    Gamma must be positive, or None to cover every class. Use the same
    uncertainty assumption for the live ledger and the advisory plan.

    For a shared nominal/deviation ratio, maximize the common class ceiling
    subject to affordability of each class's best packing. Return indices in
    submission order. Advisory only. The live ledger must still admit the batch.
    """
    if type(budget) is not int or budget < 0 or not 0 < len(charges) <= MAX_STEPS:
        raise ValueError("invalid batch size or budget")
    if gamma is not None and (type(gamma) is not int or gamma <= 0):
        raise ValueError("expected a positive number of wrong classes or None")
    first = charges[0]
    scale = gcd(first.nominal, first.deviation)
    if not first.nominal or not first.deviation:
        raise ValueError("expected positive costs and deviations")
    nominal, extra = first.nominal // scale, first.deviation // scale
    unit = 0
    groups = defaultdict(list)
    for index, c in enumerate(charges):
        weight = gcd(c.nominal, c.deviation)
        if c.dimension != first.dimension or not weight or (c.nominal, c.deviation) != (weight * nominal, weight * extra):
            raise ValueError("expected common dimension and price ratio")
        if c.nominal + c.deviation <= budget:
            unit = gcd(unit, weight)
            groups[c.cls].append((index, weight))
    if not unit:
        return ()
    limit = min(budget // (unit * (nominal + extra)), max(sum(w for _, w in jobs) for jobs in groups.values()) // unit)
    # Bound memory used by the prefix bitsets even with hostile amounts.
    if limit > 1_000_000 or (len(charges) + len(groups)) * (limit + 1) > 128_000_000:
        raise ValueError("batch resolution exceeds planning limit")
    mask = (1 << (limit + 1)) - 1
    prefixes = {}
    for name, items in groups.items():
        bits = [1]
        for _, weight in items:
            bits.append(bits[-1] | ((bits[-1] << (weight // unit)) & mask))
        prefixes[name] = bits

    def pack(ceiling):
        allowed = (1 << (ceiling + 1)) - 1
        return {name: (bits[-1] & allowed).bit_length() - 1 for name, bits in prefixes.items()}

    low, high = 0, limit + 1
    while low + 1 < high:
        middle = (low + high) // 2
        amounts = sorted(pack(middle).values(), reverse=True)
        if unit * (nominal * sum(amounts) + extra * sum(amounts[:gamma])) <= budget:
            low = middle
        else:
            high = middle

    selected = []
    for name, target in pack(low).items():
        items = groups[name]
        for i in reversed(range(len(items))):
            if not (prefixes[name][i] >> target) & 1:
                index, weight = items[i]
                selected.append(index)
                target -= weight // unit
    return tuple(sorted(selected))
