"""Offline policy review. Output consists exclusively of constants and counts."""

import json
import sys
import tomllib
from collections import Counter
from pathlib import Path
from urllib.parse import quote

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
    "BT011": ("high", "A budget increased or a new dimension was added. Verify the authorized maximum."),
    "BT012": ("high", "The allowance for wrong groups decreased. Reconfirm the error model."),
    "BT013": ("high", "The share available without evidence increased. Review the open budget."),
    "BT014": ("high", "The accounting window shortened. Review the resulting rolling exposure."),
    "BT015": ("high", "A monthly open cap increased or disappeared. Verify long-window exposure."),
    "BT016": ("medium", "A tool was added. Review its effects and who can invoke it."),
    "BT017": ("high", "An existing tool lost its price. Confirm it cannot create an unpriced effect."),
    "BT018": ("high", "An existing tool lost evidence matching. Review its admission lane."),
    "BT019": ("high", "A known-value restriction was removed or widened. Review approved identifiers."),
    "BT020": ("high", "A use limit increased or disappeared. Verify the authorized task scope."),
    "BT021": ("high", "A required argument became optional or disappeared. Review the handler contract."),
    "BT022": ("high", "A price discount increased or a fixed charge decreased. Recheck maximum loss."),
    "BT023": ("high", "Two-owner verification starts later or was removed. Review the threshold."),
    "BT024": ("medium", "An argument type changed or was removed. Check the deployed tool schema."),
    "BT025": ("medium", "A pricing input or dimension changed. Confirm grouping, values and units."),
    "BT026": ("medium", "An evidence source or owner changed. Verify independence outside the policy."),
    "BT027": ("medium", "Optional inputs expanded. Check whether they can affect the result."),
}


def _read(path: Path):
    if not path.is_file():
        raise ValueError("expected policy file")
    with path.open("rb") as stream:
        raw = stream.read(1_048_577)
    return _parse(raw, path)


def _parse(raw, path):
    if len(raw) > 1_048_576:
        raise ValueError("policy too large")
    data = tomllib.loads(raw.decode("utf8"))
    _compile(data, path, None, None, schema_only=True)
    return data


def _changes(old, new, counts):
    before, after = (v.get("ledger", {}) for v in (old, new))

    def flag(code, condition):
        if condition:
            counts[code] += 1

    inf = float("inf")
    for dim, limit in new["budgets"].items():
        flag("BT011", dim not in old["budgets"] or limit > old["budgets"][dim])
        prior = before.get("monthly_open", {}).get(dim, inf)
        flag("BT015", after.get("monthly_open", {}).get(dim, inf) > prior)
    flag("BT012", after.get("gamma", 1) < before.get("gamma", 1))
    flag("BT013", after.get("open_pct", 100) > before.get("open_pct", 100))
    flag("BT014", after.get("window_hours", inf) < before.get("window_hours", inf))
    for name, tool in new["tools"].items():
        previous = old["tools"].get(name)
        if previous is None:
            counts["BT016"] += 1
            continue
        flag("BT017", "price" in previous and "price" not in tool)
        flag("BT018", "evidence" in previous and "evidence" not in tool)
        known = tool.get("known", {})
        for field, values in previous.get("known", {}).items():
            flag("BT019", field not in known or not set(known[field]) <= set(values))
        flag("BT020", tool.get("max_uses", inf) > previous.get("max_uses", inf))
        flag("BT021", set(previous.get("required", [])) - set(tool.get("required", [])))
        if "price" in previous and "price" in tool:
            p, q = previous["price"], tool["price"]
            flag(
                "BT022",
                q.get("expected_pct", 100) < p.get("expected_pct", 100) or q.get("fixed", inf) < p.get("fixed", 0),
            )
            flag("BT025", any(p.get(k) != q.get(k) for k in ("class", "dimension", "amount")))
        if "evidence" in previous and "evidence" in tool:
            a, b = previous["evidence"], tool["evidence"]
            flag("BT023", b.get("threshold", inf) > a.get("threshold", inf))
            flag("BT026", any(a.get(k) != b.get(k) for k in ("csv", "sources")))
        flag("BT024", any(tool.get("types", {}).get(k) != v for k, v in previous.get("types", {}).items()))
        flag("BT027", set(tool.get("optional", [])) - set(previous.get("optional", [])))


def inspect_policy(path: Path, baseline: Path | None = None):
    return _grade(_read(path), _read(baseline) if baseline is not None else None)


def inspect_text(text: str, baseline: str | None = None):
    """Same review as the CLI, with in-memory inputs for the offline lab."""
    def parse(value):
        return _parse(value.encode("utf8"), Path("policy.toml"))

    return _grade(parse(text), parse(baseline) if baseline is not None else None)


def _grade(data, baseline):
    ledger = data.get("ledger", {})
    counts = Counter()
    if baseline is not None:
        _changes(baseline, data, counts)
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
    findings = [dict(id=k, severity=RULES[k][0], count=counts[k], advice=RULES[k][1]) for k in sorted(counts)]
    levels = {f["severity"] for f in findings}
    grade = "D" if "high" in levels else "C" if "medium" in levels else "B" if levels else "A"
    return dict(schema=1, grade=grade, tools=len(data["tools"]), findings=findings)


def sarif(result, path):
    # Only publish paths inside the selected working tree. Findings are file-wide.
    relative = path.resolve().relative_to(Path.cwd().resolve()).as_posix()
    rules = []
    findings = []
    levels = {"high": "error", "medium": "warning", "info": "note"}
    for index, row in enumerate(result["findings"]):
        rules.append(dict(id=row["id"], shortDescription=dict(text=row["advice"])))
        findings.append(
            dict(
                ruleId=row["id"],
                ruleIndex=index,
                level=levels[row["severity"]],
                message=dict(text=f"{row['advice']} Occurrences: {row['count']}."),
                locations=[dict(physicalLocation=dict(artifactLocation=dict(uri=quote(relative))))],
            )
        )
    driver = dict(name="BoundTally", informationUri="https://github.com/Rameshwor34/BoundTally", rules=rules)
    return dict(version="2.1.0", runs=[dict(tool=dict(driver=driver), results=findings)])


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
        result = inspect_policy(args.path, args.baseline)
        if args.sarif:
            report = sarif(result, args.path)
    except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError):
        error = "Invalid, unreadable or oversized policy. Check the local TOML and schema."
        if args.sarif:
            print(error, file=sys.stderr)
        else:
            print(json.dumps(dict(schema=1, error=error)) if args.json else error)
        return 2
    if args.sarif:
        print(json.dumps(report, sort_keys=True))
    elif args.json:
        print(json.dumps(result, sort_keys=True))
    else:
        print(f"Grade {result['grade']} across {result['tools']} tools (schema only)")
        for row in result["findings"]:
            print(f"{row['id']} {row['severity']} x{row['count']}  {row['advice']}")
    grades = {"high": {"D"}, "medium": {"D", "C"}, "never": set()}
    return int(result["grade"] in grades[args.fail_on])
