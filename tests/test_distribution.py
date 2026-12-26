"""CLI checks using a real process and an isolated copy of the example policy."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from agentshield import AuditLog

ROOT = Path(__file__).parents[1]


def run(*args):
    result = subprocess.run(
        [sys.executable, "-m", "agentshield.cli", *args], capture_output=True, encoding="utf8", timeout=20
    )
    assert "Traceback" not in result.stderr
    return result


@pytest.fixture
def example(tmp_path):
    for name in ("policy.toml", "approved_invoices.csv"):
        shutil.copy(ROOT / "examples" / "finance" / name, tmp_path)
    return tmp_path / "policy.toml"


def test_cli_portable_round_trip_and_existing_output(example):
    output = example.with_suffix(".json")
    exported = run("report", "--policy", example, "--out", output)
    assert exported.returncode == 0
    saved = output.read_bytes()
    head = json.loads(saved)["head"]
    assert head in exported.stdout
    checked = run("verify", output, "--head", head)
    assert checked.returncode == 0 and "monthly_open" in checked.stdout
    assert run("verify", output, "--head", "1" * 64).returncode == 1
    assert run("report", "--policy", example, "--out", output).returncode == 1
    assert output.read_bytes() == saved


@pytest.mark.parametrize("line", ["{", "null", "[]", '{"event":{}}', '{"event":{},"prev":"x","hash":"y"}'])
def test_bad_log_rejected_without_writing_report(example, line):
    folder = example.parent / ".agentshield"
    folder.mkdir()
    log = folder / "log-test.jsonl"
    log.write_text(line, encoding="utf8")
    output = example.with_suffix(".json")
    assert run("audit-verify", log).returncode == 1
    assert run("report", "--policy", example, "--out", output).returncode == 1
    assert not output.exists()


def test_missing_input_is_a_clean_failure(tmp_path):
    assert run("verify", tmp_path / "missing.json").returncode == 1
    assert run("audit-verify", tmp_path / "missing.json").returncode == 1


def test_valid_review_is_write_once(example):
    args = ("review", "--policy", example, "money_cents", "ACC-1001")
    assert run(*args, "wrong").returncode == 0
    assert run(*args, "clear").returncode == 1


def test_unrecognized_log_fields_are_not_silently_accepted():
    log = AuditLog()
    log.append({"verdict": "allow"})
    assert AuditLog.verify(log.entries)
    log.entries[0]["other"] = "unrecognized"
    assert not AuditLog.verify(log.entries)
