"""Run the isolated action step without a hosted runner or network access."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from boundtally.inspection import TEMPLATE

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/action_summary.py"


@pytest.fixture
def runner(tmp_path):
    workspace = tmp_path / "test checkout"
    workspace.mkdir()
    (workspace / "draft.toml").write_text(TEMPLATE, encoding="utf8")
    (workspace / "baseline.toml").write_text(TEMPLATE, encoding="utf8")

    def run(policy="draft.toml", previous="", level="high"):
        output = tmp_path / "outputs"
        summary = tmp_path / "summary"
        env = dict(
            os.environ,
            GITHUB_WORKSPACE=str(workspace),
            GITHUB_OUTPUT=str(output),
            GITHUB_STEP_SUMMARY=str(summary),
            RUNNER_TEMP=str(tmp_path),
            POLICY_PATH=policy,
            BASELINE_PATH=previous,
            FAIL_LEVEL=level,
        )
        result = subprocess.run(
            [sys.executable, "-I", str(SCRIPT)],
            cwd=tmp_path,
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
        )
        text = summary.read_text(encoding="utf8") if summary.exists() else ""
        rows = output.read_text(encoding="utf8").splitlines() if output.exists() else []
        fields = dict(line.split("=", 1) for line in rows)
        assert len(fields) == len(rows)
        assert str(tmp_path) not in result.stdout + result.stderr + text
        return result, fields, text

    return workspace, run


def test_finance_summary_and_sarif_agree_without_reading_evidence(runner):
    workspace, run = runner
    finance = (ROOT / "examples/finance/policy.toml").read_text(encoding="utf8")
    (workspace / "draft.toml").write_text(finance, encoding="utf8")
    result, fields, summary = run(previous="draft.toml", level="never")
    assert result.returncode == 0 and not result.stderr
    artifact = Path(fields.pop("sarif"))
    assert artifact.parent == workspace.parent
    assert fields == {
        "grade": "D",
        "findings": "5",
        "occurrences": "8",
        "baseline-used": "true",
        "high": "1",
        "medium": "2",
        "info": "2",
    }
    assert "Compared with baseline" in summary and "**Passed**" in summary
    assert "Grade D" in summary and "| 5 | 1 | 2 | 2 | 8 |" in summary
    report = json.loads(artifact.read_text(encoding="utf8"))
    assert report["version"] == "2.1.0"
    rows = report["runs"][0]["results"]
    assert len(rows) == 5 and all(row["ruleId"] in summary for row in rows)
    assert rows[0]["locations"][0]["physicalLocation"]["artifactLocation"]["uri"] == "draft.toml"
    for value in ("approved_invoices.csv", "ACC-1001", "pay_invoice", "team@adviser.example"):
        assert value not in summary + json.dumps(report) + result.stdout


@pytest.mark.parametrize(
    ("source", "level", "grade", "status"),
    [
        (TEMPLATE, "medium", "A", 0),
        (TEMPLATE.replace("window_hours = 24", ""), "medium", "B", 0),
        (TEMPLATE.replace("open_pct = 20", "open_pct = 100"), "high", "C", 0),
        (TEMPLATE.replace("open_pct = 20", "open_pct = 100"), "medium", "C", 1),
    ],
)
def test_action_thresholds(runner, source, level, grade, status):
    workspace, run = runner
    (workspace / "draft.toml").write_text(source, encoding="utf8")
    result, fields, text = run(level=level)
    assert result.returncode == status
    assert fields["grade"] == grade and fields["baseline-used"] == "false"
    assert ("**Failed**" if status else "**Passed**") in text
    assert "No baseline supplied" in text
    assert Path(fields["sarif"]).is_file()


def test_threshold_failure_emits_counts_without_policy_values_or_untrusted_markup(runner):
    workspace, run = runner
    private = "::warning::[private](https://example.invalid)"
    content = TEMPLATE.replace("10000", "30000").replace("DEMO-1", private)
    (workspace / "private input.toml").write_text(content, encoding="utf8")
    result, fields, summary = run("private input.toml", "baseline.toml")
    assert result.returncode == 1
    assert fields["grade"] == "D" and fields["high"] == "2"
    assert "BT011" in summary and "BT019" in summary
    assert "private input.toml" not in summary + result.stdout + result.stderr
    sarif = Path(fields["sarif"]).read_text(encoding="utf8")
    assert "private%20input.toml" in sarif
    for label in ("::warning", "example.invalid", "30000", "DEMO-1", "baseline.toml"):
        assert label not in summary + result.stderr + result.stdout + sarif


@pytest.mark.parametrize(
    ("name", "baseline", "level"),
    [
        ("missing.toml", "", "high"),
        ("../outside.toml", "", "never"),
        ("draft.toml", "../outside.toml", "never"),
        ("draft.toml", "missing.toml", "high"),
        ("draft.toml", "", "invalid"),
        ("", "baseline.toml", "high"),
        ("draft.toml\n::warning::private", "", "high"),
        ("private.toml", "", "never"),
        ("draft.toml", "private.toml", "never"),
    ],
)
def test_invalid_input_fails_closed_without_diagnostics_from_policy(runner, name, baseline, level):
    workspace, run = runner
    (workspace.parent / "outside.toml").write_text(TEMPLATE, encoding="utf8")
    (workspace / "private.toml").write_text("::warning::private", encoding="utf8")
    result, fields, text = run(name, baseline, level)
    assert result.returncode == 2 and not fields and not text
    assert not result.stdout and "private" not in result.stderr and "Traceback" not in result.stderr
    assert not list(workspace.parent.glob("*.sarif"))


def test_no_policy_leaves_action_outputs_empty(runner):
    _, run = runner
    result, fields, text = run("")
    assert result.returncode == 0 and not fields and not text


def test_policy_link_must_resolve_in_workspace(runner):
    workspace, run = runner
    other = workspace.parent / "outside.toml"
    other.write_text(TEMPLATE, encoding="utf8")
    try:
        (workspace / "linked.toml").symlink_to(other)
    except OSError:
        pytest.skip("Creating symlinks is unavailable on this runner")
    result, fields, text = run("linked.toml")
    assert result.returncode == 2 and not fields and not text


def test_runner_does_not_import_packages_from_workspace(runner):
    workspace, run = runner
    for name in ["json.py", "boundtally.py", "inspect.py"]:
        (workspace / name).write_text('raise RuntimeError("should never load")', encoding="utf8")
    result, fields, _ = run()
    assert result.returncode == 0 and fields["grade"] == "A"
