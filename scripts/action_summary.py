"""Produce a GitHub Actions summary from one offline inspection of the selected policy."""

import json
import os
import sys
from collections import Counter
from pathlib import Path
from tempfile import NamedTemporaryFile

THRESHOLDS = {"high": {"D"}, "medium": {"C", "D"}, "never": set()}


def policy_path(root, name):
    requested = Path(name)
    if requested.anchor or ".." in requested.parts or any(ord(c) < 32 for c in name):
        raise ValueError
    path = (root / requested).resolve(strict=True)
    if not path.is_relative_to(root) or not path.is_file() or path.suffix != ".toml":
        raise ValueError
    return path


def review():
    # Use the pinned action's package, even when another repository is checked out.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    from boundtally.inspection import RULES, inspect_policy, sarif

    level = os.environ["FAIL_LEVEL"]
    name, previous = os.environ["POLICY_PATH"], os.environ["BASELINE_PATH"]
    if level not in THRESHOLDS or (previous and not name):
        raise ValueError
    if not name:
        return 0

    root = Path(os.environ["GITHUB_WORKSPACE"]).resolve(strict=True)
    path = policy_path(root, name)
    baseline = policy_path(root, previous) if previous else None
    os.chdir(root)  # SARIF locations must be relative to the repository root.
    result = inspect_policy(path, baseline)
    report = sarif(result, path)
    findings = result["findings"]
    grade = result["grade"]
    failed = grade in THRESHOLDS[level]
    counts = Counter(row["severity"] for row in findings)
    outputs = {
        "grade": grade,
        "findings": len(findings),
        "high": counts["high"],
        "medium": counts["medium"],
        "info": counts["info"],
        "occurrences": sum(row["count"] for row in findings),
        "baseline-used": "true" if previous else "false",
    }

    # Only trusted rule descriptions, identifiers and fixed-format counts reach Markdown.
    summary = [
        f"## BoundTally policy review · Grade {grade}",
        "",
        f"**{'Failed' if failed else 'Passed'}** · Threshold `{level}` · "
        + ("Compared with baseline" if previous else "No baseline supplied"),
        "",
        "| Rules flagged | High | Medium | Info | Total matches |",
        "| ---: | ---: | ---: | ---: | ---: |",
        f"| {len(findings)} | {counts['high']} | {counts['medium']} | {counts['info']} | {outputs['occurrences']} |",
        "",
    ]
    if findings:
        summary.extend(["| Rule | Severity | Matches | Guidance |", "| --- | --- | ---: | --- |"])
        for row in findings:
            code = row["id"]
            severity, advice = RULES[code]
            summary.append(f"| `{code}` | {severity} | {row['count']} | {advice} |")
    summary.extend(["", "This checks policy configuration only. Evidence contents and live tools were not tested.", ""])

    output = Path(os.environ["GITHUB_OUTPUT"])
    step = Path(os.environ["GITHUB_STEP_SUMMARY"])
    folder = Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
    if any(ord(c) < 32 for c in str(folder)):
        raise ValueError
    with NamedTemporaryFile("w", encoding="utf8", dir=folder, suffix=".sarif", delete=False) as artifact:
        json.dump(report, artifact, sort_keys=True)
        outputs["sarif"] = artifact.name
    with step.open("a", encoding="utf8") as stream:
        stream.write("\n".join(summary))
    with output.open("a", encoding="utf8") as stream:
        for key, value in outputs.items():
            print(f"{key}={value}", file=stream)
    print(f"BoundTally grade {grade}, {len(findings)} flagged rules, {outputs['occurrences']} matches")
    return int(failed)


if __name__ == "__main__":
    try:
        sys.exit(review())
    except (OSError, ValueError, KeyError, TypeError, OverflowError, RuntimeError):
        print("BoundTally could not inspect this policy. Check inputs, TOML schema and runner files.", file=sys.stderr)
        sys.exit(2)
