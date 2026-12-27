"""Cross-check published aggregates without imposing timing requirements on CI."""

import hashlib
import json
from pathlib import Path
from statistics import median

from boundtally.inspection import TEMPLATE, inspect_policy, inspect_text

ROOT = Path(__file__).parents[1]


def read(name):
    return json.loads((ROOT / name).read_text(encoding="utf8"))


def test_measured_packages_are_pinned():
    study = read("results/distributions.json")
    raw = (ROOT / "research/distributions.json").read_bytes().replace(b"\r\n", b"\n")
    assert study["lock_sha256"] == hashlib.sha256(raw).hexdigest()
    pinned = json.loads(raw)["targets"]
    packages = study["packages"]
    assert set(packages) == set(pinned) == {"boundtally", "agentshield_x", "ecc-agentshield"}
    for name, row in packages.items():
        assert row["archives"] == len(pinned[name]) == len({r["url"] for r in pinned[name]})
        own = [r for r in pinned[name] if r["project"] == name]
        assert len(own) == 1 and own[0]["version"] == row["version"]
        assert 0 < row["own_download"] <= row["download"] <= row["unpacked"]
        assert 0 < row["own_unpacked"] <= row["unpacked"]
    base = packages["boundtally"]
    assert base["download"] == base["own_download"]
    assert packages["agentshield_x"]["own_download"] < base["own_download"]


def test_study_preserves_all_paired_observations():
    samples = read("results/batch.json")["runs"]
    assert len(samples) == 20
    assert sum(r["operations"] for s in samples for r in s["results"].values()) == 7000
    for i, expected in enumerate((17.31, 13.54, 12.88, 17.59)):
        rows = [s for s in samples if s["condition"] == i]
        assert {s["repetition"] for s in rows} == set(range(5))
        assert {tuple(s["order"]) for s in rows} == {(1, 20), (20, 1)}
        ratios = []
        for row in rows:
            single, batch = (row["results"][k] for k in ("1", "20"))
            for name in ("catalog_per_tenant", "threads", "tenants", "operations"):
                assert single[name] == batch[name]
            for obs in [single, batch]:
                assert obs["calls"] == obs["operations"] == 100 * obs["tenants"]
                assert obs["journal_events"] * obs["batch_size"] == 2 * obs["operations"]
                assert 0 < obs["p50_ms"] <= obs["p95_ms"] <= obs["p99_ms"]
            ratios.append(batch["ops_sec"] / single["ops_sec"])
        assert round(median(ratios), 2) == expected


def test_browser_and_cli_policy_review_match(tmp_path):
    policy = tmp_path / "draft.toml"
    old = tmp_path / "base.toml"
    draft = TEMPLATE.replace("10000", "25000").replace("max_uses = 1", "max_uses = 3")
    policy.write_text(draft)
    old.write_text(TEMPLATE)
    assert inspect_policy(policy, old) == inspect_text(draft, TEMPLATE)
    assert inspect_policy(policy) == inspect_text(draft)
