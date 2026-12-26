"""Where did this value come from?

A value counts as trusted only if a trusted source contained it. Anything unseen is untrusted, so a
value that the model invents, decodes or re-spells is refused and not waved through.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Iterable
from enum import IntEnum
from typing import Any


class Label(IntEnum):
    UNTRUSTED = 0
    INTERNAL = 1
    USER = 2


def canonical(value: Any) -> str:
    text = unicodedata.normalize("NFKC", str(value))
    return " ".join("".join(c for c in text if unicodedata.category(c) != "Cf").casefold().split())


class ValueStore:
    def __init__(self) -> None:
        self._labels: dict[str, Label] = {}
        self._bindings: dict[tuple[str, str], dict[str, Label]] = {}

    def bind(self, tool: str, argument: str, values: Iterable[str], label: Label) -> None:
        """Limit a critical field to exact identifiers from its own source."""
        if not tool or not argument or not isinstance(label, Label):
            raise ValueError("invalid binding")
        identifiers = tuple(values)
        if any(type(v) is not str or not v.strip() for v in identifiers):
            raise ValueError("invalid identifier")
        binding = self._bindings.setdefault((tool, argument), {})
        for value in identifiers:
            binding[value] = max(label, binding.get(value, Label.UNTRUSTED))

    def label_for(self, tool: str, argument: str, value: Any) -> Label:
        binding = self._bindings.get((tool, argument))
        if binding is None:
            return self.label(value)
        if type(value) is not str:
            return Label.UNTRUSTED
        return binding.get(value, Label.UNTRUSTED)

    def add(self, values: Iterable[Any], label: Label) -> None:
        for v in values:
            key = canonical(v)
            self._labels[key] = max(label, self._labels.get(key, Label.UNTRUSTED))

    def label(self, value: Any) -> Label:
        return self._labels.get(canonical(value), Label.UNTRUSTED)
