"""Build a Kernel from a policy file (TOML). A mistake in the file stops the start; it never opens a hole.

    [budgets]                      # the most you accept losing in one window, in whole units
    money_cents = 5_000_000
    [ledger]
    gamma = 2                      # how many wrong records to survive
    open_pct = 25                  # share for calls without evidence
    window_hours = 24
    [tools.pay_invoice]
    required = ["account", "amount_cents", "invoice"]
    critical = ["account"]         # must be one of `known`
    known = { account = ["ACC-1", "ACC-2"] }
    price = { dimension = "money_cents", amount = "amount_cents", expected_pct = 40, class = "account" }
    evidence = { csv = "invoices.csv", match = ["invoice", "account", "amount_cents"] }

Each row of evidence backs one call. The agent must not be able to write to the evidence file.
"""

from __future__ import annotations

import csv
import json
import math
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .audit import AuditLog
from .capabilities import CapabilitySet, Grant
from .effects import Charge, EffectRegistry, ToolSpec
from .kernel import Kernel, ToolCall
from .provenance import Label, ValueStore

if TYPE_CHECKING:
    from .store import SqliteLedger

TOP = {"budgets", "ledger", "tools"}
LEDGER = {"gamma", "open_pct", "window_hours", "monthly_open", "rho", "ask"}
TOOL = {"required", "optional", "critical", "known", "price", "evidence", "max_uses", "types"}
PRICE = {"dimension", "amount", "expected_pct", "class", "fixed"}


class PolicyError(ValueError):
    pass


def _only(table: Any, allowed: set[str], where: str) -> dict:
    if not isinstance(table, dict):
        raise PolicyError(f"{where} must be a table")
    if extra := sorted(set(table) - allowed):
        raise PolicyError(f"{where}: unknown setting {', '.join(extra)}")
    return table


def _pricer(p: dict, where: str):
    pct = p.get("expected_pct", 100)
    if isinstance(pct, bool) or not isinstance(pct, int) or not 0 <= pct <= 100:
        raise PolicyError(f"{where}: expected_pct must be a whole number from 0 to 100")
    if ("amount" in p) == ("fixed" in p):
        raise PolicyError(f"{where}: give either amount (an argument) or fixed (a number)")

    if "fixed" in p and (type(p["fixed"]) is not int or not 0 < p["fixed"] < 2**62):
        raise PolicyError(f"{where}: invalid fixed charge")

    def price(args: Mapping[str, Any]) -> tuple[Charge, ...]:
        worst = p["fixed"] if "fixed" in p else args[p["amount"]]
        if isinstance(worst, bool) or not isinstance(worst, int) or not 0 < worst < 2**62:
            raise ValueError("the amount must be a positive whole number")
        expected = -(-worst * pct // 100)
        return (Charge(p["dimension"], expected, worst - expected, str(args[p["class"]])),)

    return price


@dataclass
class Policy:
    kernel: Kernel
    ledger: SqliteLedger
    open_lane: SqliteLedger
    tools: frozenset[str]


def _names(values, where):
    if not isinstance(values, list) or any(not isinstance(v, str) or not v.strip() for v in values):
        raise PolicyError(f"{where}: expected a list of names")
    if len(set(values)) != len(values):
        raise PolicyError(f"{where}: duplicate names")
    return frozenset(values)


def _limits(values):
    if not isinstance(values, dict) or any(type(v) is not int or not 0 <= v < 2**62 for v in values.values()):
        raise PolicyError("budgets must be nonnegative integers")


def check_policy(path):
    _load(path, None, None)


def load(path: str | Path, state: str | Path, audit: AuditLog | None = None) -> Policy:
    if state is None:
        raise PolicyError("state path required")
    return _load(path, state, audit)


def _load(path, state, audit):
    path = Path(path)
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    return _compile(data, path, state, audit)


def _compile(data, path, state, audit, *, schema_only=False):
    data = _only(data, TOP, "policy")
    budgets, cfg = data.get("budgets") or {}, _only(data.get("ledger", {}), LEDGER, "[ledger]")
    if not budgets or not data.get("tools"):
        raise PolicyError("the policy needs [budgets] and at least one [tools.NAME]")
    _limits(budgets)
    if not isinstance(data["tools"], dict):
        raise PolicyError("tools must be a table")
    share = cfg.get("open_pct", 100)
    if isinstance(share, bool) or not isinstance(share, int) or not 0 <= share <= 100:
        raise PolicyError("open_pct must be a whole number from 0 to 100")
    gamma = cfg.get("gamma", 1)
    if isinstance(gamma, bool) or not isinstance(gamma, int) or gamma < 0:
        raise PolicyError("gamma must be a whole number, 0 or more")
    hours = cfg.get("window_hours")
    if hours is not None and (
        isinstance(hours, bool) or not isinstance(hours, int | float) or not math.isfinite(hours) or hours <= 0
    ):
        raise PolicyError("window_hours must be more than 0")
    window = hours * 3600 if hours is not None else None

    registry, values, grants, evidence = EffectRegistry(), ValueStore(), [], {}
    for name, t in data["tools"].items():
        where = f"[tools.{name}]"
        t = _only(t, TOOL, where)
        required, critical, optional = (_names(t.get(k, []), where) for k in ("required", "critical", "optional"))
        if required & optional:
            raise PolicyError(f"{where}: optional overlaps required")
        if "max_uses" in t and (type(t["max_uses"]) is not int or t["max_uses"] < 0):
            raise PolicyError(f"{where}: invalid max_uses")
        types = _only(t.get("types", {}), set(required | optional), where)
        if any(v not in ("string", "integer", "boolean", "object", "array") for v in types.values()):
            raise PolicyError(f"{where}: unknown argument type")
        known = t.get("known", {})
        _only(known, set(required), where)
        for group in known.values():
            _names(group, where)
        if not critical <= required:
            raise PolicyError(f"{where}: critical arguments must be required")
        if set(known) != critical:
            raise PolicyError(f"{where}: list the known values of exactly the critical arguments")
        spec = {"required": required, "critical": critical, "optional": optional, "types": types}
        if "price" in t:
            p = _only(t["price"], PRICE, f"{where} price")
            if p.get("dimension") not in budgets:
                raise PolicyError(f"{where}: price needs a dimension that has a budget")
            for key in ("amount", "class"):
                if key in p and p[key] not in required:
                    raise PolicyError(f"{where}: price {key} must name a required argument")
            if "class" not in p:
                raise PolicyError(f"{where}: price needs a class argument")
            if "amount" in p:
                if types.setdefault(p["amount"], "integer") != "integer":
                    raise PolicyError("amount must be integer")
            types.setdefault(p["class"], "string")
            spec["price"] = _pricer(p, where)
        if "evidence" in t:
            e = _only(t["evidence"], {"csv", "match", "sources", "threshold"}, f"{where} evidence")
            match = e.get("match")
            if not match or _names(match, where) != required:
                raise PolicyError(f"{where}: evidence needs required arguments to match")
            if ("csv" in e) == ("sources" in e):
                raise PolicyError(f"{where}: choose csv or sources")
            files = e.get("sources", [{"owner": "default", "csv": e.get("csv")}])
            if not isinstance(files, list) or not files:
                raise PolicyError("expected a list of evidence sources")
            sources = {}
            for item in files:
                _only(item, {"owner", "csv"}, "source")
                if not all(isinstance(item.get(k), str) and item[k].strip() for k in ("owner", "csv")):
                    raise PolicyError("each source needs an owner and csv")
                file = path.parent / item["csv"]
                if not schema_only:
                    file = file.resolve()
                owner = item["owner"].strip().casefold()
                if file in sources and sources[file] != owner:
                    raise PolicyError("a source cannot have two owners")
                sources[file] = owner
                if state is None and not schema_only:
                    with file.open(encoding="utf-8-sig", newline="") as f:
                        fields = csv.DictReader(f).fieldnames or []
                    if missing := sorted(required - set(fields)):
                        raise PolicyError(f"{file.name}: missing {', '.join(missing)}")
                    if len(fields) != len(set(fields)):
                        raise PolicyError(f"{file.name}: duplicate columns")
            threshold = e.get("threshold")
            if "threshold" in e:
                amount = t.get("price", {}).get("amount")
                if type(threshold) is not int or threshold < 1 or amount not in match or not required <= set(match):
                    raise PolicyError("two-source evidence must match all required fields including the amount")
                if len(set(sources.values())) < 2:
                    raise PolicyError("two-source evidence needs two independent owners")
            evidence[name] = (sources, tuple(match), threshold)
        registry.register(ToolSpec(name, **spec))
        for argument, identifiers in known.items():
            values.bind(name, argument, identifiers, Label.USER)
        # Known values belong to one argument of one tool, so that an address cannot pass as an account.
        grants.append(Grant(name, t.get("max_uses"), {a: frozenset(v) for a, v in known.items()}))

    rho = cfg.get("rho", 0)
    if type(rho) is not int or rho < 0:
        raise PolicyError("invalid rho")
    ask = cfg.get("ask", False)
    if type(ask) is not bool:
        raise PolicyError("ask must be a boolean")
    if state is not None:
        from .store import EvidenceLane, SqliteLedger

    monthly = None
    if "monthly_open" in cfg:
        caps = _only(cfg["monthly_open"], set(budgets), "monthly_open")
        if set(caps) != set(budgets):
            raise PolicyError("monthly_open needs a cap for each dimension")
        _limits(caps)
        if state is not None:
            monthly = SqliteLedger(state, "monthly_open", caps, gamma, window=30 * 86400, rho=rho, source="open")
    if state is None:
        return None
    root = SqliteLedger(state, "all", budgets, gamma, window=window, rho=rho, ask=ask)
    rest = SqliteLedger(
        state, "open", {k: v * share // 100 for k, v in budgets.items()}, gamma, parent=root, window=window, extra=monthly
    )

    def lane(call: ToolCall) -> EvidenceLane:
        claim = None
        if call.tool in evidence:
            sources, match, threshold = evidence[call.tool]
            want = [str(call.args[m]) for m in match]
            owners = set()
            for file, owner in sources.items():
                with file.open(encoding="utf-8-sig", newline="") as f:
                    reader = csv.DictReader(f)
                    fields = reader.fieldnames or []
                    if len(fields) != len(set(fields)) or not set(match) <= set(fields):
                        raise PolicyError("invalid evidence schema")
                    if any([row[m] for m in match] == want for row in reader):
                        owners.add(owner)
            needed = 1
            if threshold is not None and call.args[data["tools"][call.tool]["price"]["amount"]] >= threshold:
                needed = 2
            if len(owners) >= needed:
                claim = json.dumps([call.tool, want])
        return EvidenceLane(root, rest, claim)

    kernel = Kernel(registry, CapabilitySet(grants), root, values, audit, lane=lane)
    return Policy(kernel, root, rest, frozenset(registry.specs))
