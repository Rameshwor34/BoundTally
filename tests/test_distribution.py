"""CLI checks using a real process and an isolated copy of the example policy."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from boundtally import AuditLog

ROOT = Path(__file__).parents[1]


def run(*args):
    result = subprocess.run(
        [sys.executable, "-m", "boundtally.cli", *args], capture_output=True, encoding="utf8", timeout=20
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
    folder = example.parent / ".boundtally"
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


def test_existing_state_migration(example):
    old, new = example.parent / ".agentshield", example.parent / ".boundtally"
    old.mkdir()
    assert run("report", "--policy", example).returncode == 0
    assert (old / "ledger.db").is_file() and not new.exists()
    new.mkdir()
    assert run("report", "--policy", example).returncode != 0
    assert not (new / "ledger.db").exists()
    assert run("report", "--policy", example, "--state", old).returncode == 0


def test_init_inspect_and_redaction(tmp_path):
    policy = tmp_path / "sample.toml"
    assert run("init", "--out", policy).returncode == 0
    saved = policy.read_text()
    assert run("init", "--out", policy).returncode == 2
    assert policy.read_text() == saved
    assert json.loads(run("inspect", policy, "--json").stdout)["grade"] == "A"
    risky = saved.replace("gamma = 1", "gamma = 0").replace("class =", "expected_pct = 25, class =")
    policy.write_text(risky)
    check = run("inspect", policy, "--json")
    assert check.returncode == 1 and "DEMO-1" not in check.stdout
    assert json.loads(check.stdout)["findings"][0]["id"] == "BT001"
    assert run("inspect", policy, "--fail-on", "never").returncode == 0
    policy.write_text(saved.replace("open_pct = 20", "open_pct = 100"))
    assert run("inspect", policy).returncode == 0
    assert run("inspect", policy, "--fail-on", "medium").returncode == 1
    policy.write_text("very-private-invalid-text")
    invalid = run("inspect", policy, "--json", "--fail-on", "never")
    assert invalid.returncode == 2 and "very-private" not in invalid.stdout + invalid.stderr


def test_policy_inspection_stays_offline(example):
    example.with_name("approved_invoices.csv").unlink()
    result = run("inspect", example, "--json", "--fail-on", "never")
    assert result.returncode == 0 and json.loads(result.stdout)["tools"] == 3
    assert "ACC-1001" not in result.stdout and "approved_invoices" not in result.stdout
    assert run("check-policy", example).returncode != 0
    assert not (example.parent / ".boundtally").exists()


def test_differential_review_and_sarif(tmp_path, monkeypatch):
    from boundtally.inspection import TEMPLATE

    monkeypatch.chdir(tmp_path)
    previous = tmp_path / "before.toml"
    policy = tmp_path / "next policy.toml"
    previous.write_text(TEMPLATE.replace("window_hours = 24", "window_hours = 24\nmonthly_open = {money_cents = 500}"))
    changed = (
        TEMPLATE.replace("10000", "20000")
        .replace("DEMO-1", "DEMO-2")
        .replace("max_uses = 1", "max_uses = 2")
        .replace("window_hours = 24", "window_hours = 12")
        .replace("gamma = 1", "gamma = 0")
        .replace("open_pct = 20", "open_pct = 30")
    )
    policy.write_text(changed)
    assert run("inspect", policy).returncode == 0
    output = run("inspect", policy, "--baseline", previous, "--sarif")
    assert output.returncode == 1
    assert str(tmp_path) not in output.stdout and "DEMO-" not in output.stdout
    report = json.loads(output.stdout)
    assert report["version"] == "2.1.0"
    data = report["runs"][0]
    assert {r["ruleId"] for r in data["results"]} == {
        "BT011", "BT012", "BT013", "BT014", "BT015", "BT019", "BT020"
    }
    for row in data["results"]:
        assert data["tool"]["driver"]["rules"][row["ruleIndex"]]["id"] == row["ruleId"]
        assert row["locations"][0]["physicalLocation"]["artifactLocation"]["uri"] == "next%20policy.toml"
    previous.write_text("invalid-private-policy")
    refused = run("inspect", policy, "--baseline", previous, "--sarif", "--fail-on", "never")
    assert refused.returncode == 2 and not refused.stdout and "invalid-private" not in refused.stderr
    assert run("inspect", ROOT / "examples/finance/policy.toml", "--sarif").returncode == 2


def test_differential_tool_contracts():
    from collections import Counter

    from boundtally.inspection import RULES, _changes

    old = dict(
        required=["amount"], types={"amount": "integer"}, price=dict(class_key="a", dimension="b", fixed=220),
        evidence=dict(csv="a.csv", threshold=300)
    )
    new = dict(
        optional=["id"], price=dict(dimension="c", fixed=130), evidence=dict(csv="b.csv", threshold=500)
    )
    counts = Counter()
    _changes({"tools": {"a": old, "b": old}}, {"budgets": {}, "tools": {"a": new, "b": {}, "c": {}}}, counts)
    assert set(counts) == {"BT016", "BT017", "BT018", "BT021", "BT022", "BT023", "BT024", "BT025", "BT026", "BT027"}
    assert set(counts) <= set(RULES)
    assert counts["BT021"] == 2


@pytest.mark.parametrize("kind", ["audit", "report"])
def test_detached_attestation_requires_valid_evidence_and_expected_context(tmp_path, kind, example):
    pytest.importorskip("cryptography")
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    signer = Ed25519PrivateKey.generate()
    private = tmp_path / "operator.pem"
    public = tmp_path / "reviewer.pem"
    private.write_bytes(signer.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ))
    private.chmod(0o600)
    public.write_bytes(signer.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    ))
    output = tmp_path / "receipt.json"
    data = tmp_path / "evidence.json"
    if kind == "report":
        assert run("report", "--policy", example, "--out", data).returncode == 0
        head = json.loads(data.read_text())["head"]
    else:
        log = AuditLog(data)
        head = log.append({"tool": "private-tool", "verdict": "deny"})
    common = [data, "--kind", kind, "--signature", output]
    sign = ["attest", *common, "--private-key", private, "--context", "review-01", "--head"]
    check = ["check-attestation", *common, "--public-key", public, "--context"]
    assert run(*sign, "0" * 64).returncode != 0 and not output.exists()
    assert run(*sign, head).returncode == 0
    saved = output.read_bytes()
    assert b"private-tool" not in saved and b"review-01" not in saved
    assert run(*sign, head).returncode != 0 and output.read_bytes() == saved
    assert run(*check, "review-01").returncode == 0
    assert run(*check, "review-02").returncode != 0
    data.write_text("{}")
    assert run(*check, "review-01").returncode != 0


def test_audit_verify_refuses_empty_and_ambiguous_json(tmp_path):
    journal = tmp_path / "journal.jsonl"
    journal.write_text("")
    assert run("audit-verify", journal).returncode != 0
    AuditLog(journal).append({"verdict": "deny"})
    saved = journal.read_text()
    journal.write_text(saved.replace('"verdict":', '"verdict": "allow", "verdict":'))
    assert run("audit-verify", journal).returncode != 0
