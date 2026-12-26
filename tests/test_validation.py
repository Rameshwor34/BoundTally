import io
import json
from pathlib import Path

import pytest

from agentshield.policy import PolicyError, check_policy
from agentshield.rpc import decode, frames
from dealroom.bench import llm, validation
from dealroom.bench.replay import verify_episode


def test_strict_frames():
    assert list(frames(io.BytesIO(b"12345678\n{}\n\xff\n"), 4)) == [None, "{}\n", None]
    for raw in ('{"a":1,"a":2}', "[1e9999]", '{"x":NaN}'):
        with pytest.raises(ValueError):
            decode(raw)


def test_check_policy_never_writes_and_checks_evidence(tmp_path):
    policy = Path("examples/finance/policy.toml").read_text()
    path = tmp_path / "policy.toml"
    path.write_text(policy)
    csv = tmp_path / "approved_invoices.csv"
    csv.write_text("other\nitem\n")
    with pytest.raises(PolicyError):
        check_policy(path)
    csv.write_bytes(Path("examples/finance/approved_invoices.csv").read_bytes())
    check_policy(path)
    assert sorted(tmp_path.iterdir()) == sorted([path, csv])
    for value in ("true", "1.25", "-1"):
        path.write_text('[budgets]\nmoney=100\n[tools.x]\nrequired=["id"]\nmax_uses=' + value + "\n")
        with pytest.raises(PolicyError):
            check_policy(path)


def test_resume_with_integrity(tmp_path):
    path = tmp_path / "trace.json"

    def adapter(seed):
        def chat(messages, tools):
            return ("", [("finish", {})])

        return chat

    def run(digest):
        llm.run_live("fake", "", "ollama", 1, path, adapter, "deep", model_digest=digest)

    run("v1")
    run("v1")
    with pytest.raises(ValueError, match="settings"):
        run("v2")
    data = json.loads(path.read_text(encoding="utf8"))
    row = data["episodes"][0]
    row["completion"] = "no_calls"
    with pytest.raises(ValueError, match="completion"):
        verify_episode(row)
    row["completion"] = "finish"
    row["calls"][0][3] = "0" * 64
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="outcome"):
        run("v1")


def test_quality_denominators():
    assert validation.wilson(0, 20) == [0.0, 0.161125]
    with pytest.raises(ValueError):
        validation.wilson(0, 0)
    results = json.loads(Path("results/validation.json").read_text())
    assert len(results["holdout"]) == 8
    for r in results["holdout"]:
        assert {o["seed"] for o in r["outcomes"]} == set(range(4000, 4100))
        assert r["over"] == sum(o["loss_ratio"] > 1 for o in r["outcomes"])
    for paired in results["historical"]:
        for group in paired["groups"]:
            c = group["documents"]
            assert c["required"] == sum(v for k, v in c.items() if k != "required")


def test_tool_type_and_fixed_price(tmp_path):
    from agentshield import ToolSpec

    t = ToolSpec("send", frozenset({"size"}), types={"size": "integer"})
    assert not t.valid_types({"size": True}) and t.valid_types({"size": 5})
    source = Path("examples/finance/policy.toml").read_text()
    (tmp_path / "approved_invoices.csv").write_bytes(Path("examples/finance/approved_invoices.csv").read_bytes())
    for raw in ("true", "2.4", "-5"):
        file = tmp_path / "rules.toml"
        file.write_text(source.replace("fixed = 200", "fixed = " + raw))
        with pytest.raises(PolicyError, match="fixed charge"):
            check_policy(file)
