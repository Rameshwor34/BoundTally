import io
import json
from pathlib import Path

import pytest

from boundtally.policy import PolicyError, check_policy
from boundtally.rpc import decode, frames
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
    from boundtally import ToolSpec

    t = ToolSpec("send", frozenset({"size"}), types={"size": "integer"})
    assert not t.valid_types({"size": True}) and t.valid_types({"size": 5})
    source = Path("examples/finance/policy.toml").read_text()
    (tmp_path / "approved_invoices.csv").write_bytes(Path("examples/finance/approved_invoices.csv").read_bytes())
    for raw in ("true", "2.4", "-5"):
        file = tmp_path / "rules.toml"
        file.write_text(source.replace("fixed = 200", "fixed = " + raw))
        with pytest.raises(PolicyError, match="fixed charge"):
            check_policy(file)


def test_controller_measurements_match_report():
    from statistics import median

    data = json.loads(Path("results/controller.json").read_text())
    text = Path("docs/CONTROLLER_BENCH.md").read_text(encoding="utf8")
    assert set(data) == {"before", "after"}
    for rows in data.values():
        assert len(rows) == 12
        assert sum(row["calls"] for row in rows) == 2100
        for row in rows:
            assert row["calls"] == row["operations"] == 100 * row["tenants"]
            assert 0 < row["p50_ms"] <= row["p95_ms"] <= row["p99_ms"]
    for condition in [(100, 1, 1), (100, 1, 8), (100, 4, 8), (1000, 1, 8)]:
        cells = list(map(str, condition))
        for metric in ("ops_sec", "p95_ms"):
            for phase in ("before", "after"):
                group = [r for r in data[phase] if (r["catalog_per_tenant"], r["tenants"], r["threads"]) == condition]
                assert sorted(r["iteration"] for r in group) == [1, 2, 3]
                cells.append(f"{median(row[metric] for row in group):.2f}")
        assert "| " + " | ".join(cells) + " |" in text


def test_original_protocol_still_matches_the_published_digest():
    import hashlib
    import json
    from pathlib import Path

    root = Path(__file__).parents[1]
    protocol = (root / "docs/PROTOCOL.md").read_text(encoding="utf8").encode()
    saved = json.loads((root / "results/validation.json").read_text(encoding="utf8"))
    assert hashlib.sha256(protocol).hexdigest() == saved["protocol_sha256"]

def test_resume_rejects_mismatched_metadata_without_writing(tmp_path):
    path = tmp_path / "trace.json"

    def adapter(seed):
        def chat(messages, tools):
            return ("", [("finish", {})])

        return chat

    def run():
        llm.run_live("fake", "", "ollama", 1, path, adapter, "deep", model_digest="v1")

    run()
    original = json.loads(path.read_text(encoding="utf8"))
    for key, value in (
        ("model", "other"), ("harness", "other"), ("max_tokens", 1),
        ("plan", "other"), ("manifest", {}),
    ):
        altered = {**original, key: value}
        path.write_text(json.dumps(altered), encoding="utf8")
        before = path.read_bytes()
        with pytest.raises(ValueError, match="settings"):
            run()
        assert path.read_bytes() == before

def test_wilson_interval_bounds_and_symmetry():
    for k in range(21):
        lo, hi = validation.wilson(k, 20)
        mirror_lo, mirror_hi = validation.wilson(20 - k, 20)
        assert 0 <= lo <= k / 20 <= hi <= 1
        assert lo == pytest.approx(1 - mirror_hi, abs=1e-6)
        assert hi == pytest.approx(1 - mirror_lo, abs=1e-6)
