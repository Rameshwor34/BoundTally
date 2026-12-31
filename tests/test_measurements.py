"""Cross-check published aggregates without imposing timing requirements on CI."""

import hashlib
import io
import json
import runpy
import tarfile
import zipfile
from pathlib import Path
from statistics import median

import pytest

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
    assert study["schema"] == 2
    article = (ROOT / "docs/MEASUREMENTS.md").read_text(encoding="utf8")
    for name, row in packages.items():
        assert row["archives"] == len(pinned[name]) == len({r["url"] for r in pinned[name]})
        own = [r for r in pinned[name] if r["project"] == name]
        assert len(own) == 1 and own[0]["version"] == row["version"]
        assert 0 < row["own_download"] <= row["download"] <= row["unpacked"]
        assert 0 < row["own_unpacked"] <= row["unpacked"]
        assert row["files"] >= row["archives"]
        assert row["dependencies"] == row["download"] - row["own_download"]
        assert f"| {row['dependencies']:,} B | {row['files']:,} |" in article
        sizes = f"| {row['archives']} | {row['own_download']:,} B | {row['download']:,} B | {row['unpacked']:,} B |"
        assert sizes in article
    base = packages["boundtally"]
    assert "boundtally" in base["commands"]
    assert packages["agentshield_x"]["commands"] == packages["ecc-agentshield"]["commands"] == ["agentshield"]
    for other in ("agentshield_x", "ecc-agentshield"):
        assert f"{base['download'] / packages[other]['download']:.2%}" in article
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

def test_archive_metadata_is_measured_offline(tmp_path, monkeypatch):
    measure = runpy.run_path(str(ROOT / "scripts/distribution_study.py"))["measure"]
    monkeypatch.setitem(measure.__globals__, "CACHE", tmp_path)

    def cached(buffer, extension):
        data = buffer.getvalue()
        digest = hashlib.sha256(data).hexdigest()
        (tmp_path / digest).write_bytes(data)
        row = dict(project="sample", version="1", sha256=digest, url=f"https://github.com/sample.{extension}")
        return row

    wheel = io.BytesIO()
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr("sample.dist-info/entry_points.txt", "[console_scripts]\nExample = sample:main\n")
        archive.writestr("sample.py", "raise RuntimeError")
    row = cached(wheel, "whl")
    assert measure(row, True, True)[2:] == (2, ["Example"])
    assert measure(row, True)[2:] == (2, [])
    (tmp_path / row["sha256"]).write_bytes(b"changed")
    with pytest.raises(ValueError, match="digest"):
        measure(row, True, True)

    tgz = io.BytesIO()
    manifest = json.dumps(dict(name="sample", version="1", bin={"Example": "index.js"})).encode()
    with tarfile.open(fileobj=tgz, mode="w:gz") as archive:
        info = tarfile.TarInfo("package/package.json")
        info.size = len(manifest)
        archive.addfile(info, io.BytesIO(manifest))
    row = cached(tgz, "tgz")
    assert measure(row, True, True) == (len(tgz.getvalue()), len(manifest), 1, ["Example"])
    with pytest.raises(ValueError, match="identity"):
        measure(dict(row, version="2"), True, True)
