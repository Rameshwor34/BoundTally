"""Offline policy review. Output consists exclusively of constants and counts."""

import json
import sys
import tomllib
from collections import Counter
from pathlib import Path

from .policy import _compile

TEMPLATE = """# Synthetic amounts in cents. Replace all limits and identifiers before use.
[budgets]
money_cents = 10000

[ledger]
gamma = 1
open_pct = 20
window_hours = 24

[tools.pay]
required = ["account", "amount"]
critical = ["account"]
known = { account = ["DEMO-1"] }
types = { account = "string", amount = "integer" }
price = { dimension = "money_cents", amount = "amount", class = "account" }
max_uses = 1
"""

RULES = {
    "BT001": ("high", "Discounted prices have no error allowance. Increase gamma or charge full cost."),
    "BT002": ("high", "A discounted charge uses an unrestricted class. Bind it to trusted identifiers."),
    "BT003": ("medium", "Unverified calls may spend the full budget. Consider lowering open_pct."),
    "BT004": ("medium", "A priced tool has no critical identifier. Review the authorized recipients."),
    "BT005": ("medium", "Some arguments lack type constraints. Declare their types explicitly."),
    "BT006": ("medium", "One evidence owner can authorize any amount. Consider a second owner and threshold."),
    "BT007": ("info", "A tool has no price. Confirm it cannot cause an unaccounted effect."),
    "BT008": ("info", "A priced tool has no use limit. Consider task-specific quotas."),
    "BT009": ("info", "No rolling window is configured. Confirm a lifetime budget is intended."),
    "BT010": ("high", "Evidence can match a subset of effective arguments. Review optional inputs or remove them."),
}


def inspect_policy(path: Path):
    if not path.is_file():
        raise ValueError("expected policy file")
    with path.open("rb") as stream:
        raw = stream.read(1_048_577)
    if len(raw) > 1_048_576:
        raise ValueError("policy too large")
    data = tomllib.loads(raw.decode("utf8"))
    _compile(data, path, None, None, schema_only=True)
    ledger = data.get("ledger", {})
    counts = Counter()
    if ledger.get("open_pct", 100) == 100:
        counts["BT003"] += 1
    if "window_hours" not in ledger:
        counts["BT009"] += 1
    for tool in data["tools"].values():
        fields = set(tool.get("required", ())) | set(tool.get("optional", ()))
        if fields - tool.get("types", {}).keys():
            counts["BT005"] += 1
        if "evidence" in tool and tool.get("optional"):
            counts["BT010"] += 1
        price = tool.get("price")
        if price is None:
            counts["BT007"] += 1
            continue
        if price.get("expected_pct", 100) < 100:
            if ledger.get("gamma", 1) == 0:
                counts["BT001"] += 1
            if price["class"] not in tool.get("critical", ()):
                counts["BT002"] += 1
        if not tool.get("critical"):
            counts["BT004"] += 1
        if "evidence" in tool and "amount" in price and "threshold" not in tool["evidence"]:
            counts["BT006"] += 1
        if "max_uses" not in tool:
            counts["BT008"] += 1
    findings = [
        dict(id=k, severity=RULES[k][0], count=counts[k], advice=RULES[k][1]) for k in sorted(counts)
    ]
    levels = {f["severity"] for f in findings}
    grade = "D" if "high" in levels else "C" if "medium" in levels else "B" if levels else "A"
    return dict(schema=1, grade=grade, tools=len(data["tools"]), findings=findings)


def run(args):
    if args.cmd == "init":
        try:
            with args.out.open("x", encoding="utf8") as stream:
                stream.write(TEMPLATE)
        except OSError:
            print("Cannot create policy. Choose an unused writable path.", file=sys.stderr)
            return 2
        print("Created a synthetic policy. Review limits and bindings before use.")
        return 0
    try:
        result = inspect_policy(args.path)
    except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError):
        error = "Invalid, unreadable or oversized policy. Check the local TOML and schema."
        print(json.dumps(dict(schema=1, error=error)) if args.json else error)
        return 2
    if args.json:
        print(json.dumps(result, sort_keys=True))
    else:
        print(f"Grade {result['grade']} across {result['tools']} tools (schema only)")
        for row in result["findings"]:
            print(f"{row['id']} {row['severity']} x{row['count']}  {row['advice']}")
    grades = {"high": {"D"}, "medium": {"D", "C"}, "never": set()}
    return int(result["grade"] in grades[args.fail_on])
