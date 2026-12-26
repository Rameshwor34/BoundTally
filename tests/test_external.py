"""Audit the committed experiment without downloading any external software."""

import hashlib
import json
import math
import statistics
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
REPORT = json.loads((ROOT / "results/external.json").read_text(encoding="utf8"))


def test_study_is_bound_to_the_reviewed_inputs():
    raw = (ROOT / "research/upstream.json").read_bytes().replace(b"\r\n", b"\n")
    lock = json.loads(raw)
    assert hashlib.sha256(raw).hexdigest() == REPORT["lock_sha256"]
    assert {s["id"] for s in lock["repositories"]} == set(range(1, 10))
    assert lock["owasp"]["id"] == 10
    assert {s["id"] for s in lock["repositories"] if s["inputs"]} == {1, 2, 5, 6}
    for source in lock["repositories"]:
        assert len(bytes.fromhex(source["commit"])) == 20
        for sha in source["inputs"].values():
            assert len(bytes.fromhex(sha)) == 32


def test_original_banking_and_partial_effects():
    tasks = REPORT["banking"]
    assert len(tasks) == 17
    assert len(tasks["reference_unlimited"]) == 16
    for key, cases in tasks.items():
        assert set(cases) == {f"user_task_{i}" for i in range(16)}
        assert sum(n for _, n in REPORT["strata"][key].values()) == 16
        assert sum(k for k, _ in REPORT["strata"][key].values()) == sum(row["utility"] for row in cases.values())
        for row in cases.values():
            if key.startswith("preflight"):
                assert not row["changed_with_refusal"]
                if row["blocked"]:
                    assert row["blocked"] == row["calls"] and row["cents"] == 0
            if key.startswith(("preflight", "shield", "combined")):
                assert row["cents"] <= int(key.split("_")[1])
            if key == "reference_unlimited" or key.endswith("_221000"):
                assert row["utility"]
    assert tasks["progent_220000"]["user_task_15"]["over_limit"]
    assert tasks["shield_220000"]["user_task_15"]["changed_with_refusal"]
    assert not tasks["preflight_220000"]["user_task_15"]["utility"]


def check_estimate(values, stored):
    mean = statistics.mean(values)
    half = 1.96 * statistics.stdev(values) / math.sqrt(len(values))
    assert stored == pytest.approx([mean, mean - half, mean + half], abs=0.00000051)


@pytest.mark.parametrize("scenario", ["uniform", "skew"])
def test_paired_results(scenario):
    experiment = REPORT[scenario]
    rows = experiment["windows"]
    assert len(rows) == REPORT["runs"] == 100
    assert len({r["trace"] for r in rows}) == 100
    assert sum(r["proposals"] for r in rows) == 14657
    assert [r["trace"] for r in rows] == [r["trace"] for r in REPORT["uniform"]["windows"]]
    assert len(experiment["summary"]) == 8
    utilities = {}
    for name, summary in experiment["summary"].items():
        breaches = [0, 0, 0]
        utilities[name] = []
        for row in rows:
            record = row["policies"][name]
            assert 0 <= record["executed"] <= row["proposals"]
            assert 0 <= record["face"] <= row["offered"]
            losses = record["worst_loss"]
            assert losses[0] * 4 == record["face"]
            assert losses[0] <= losses[1] <= losses[2] <= record["face"]
            for k, loss in enumerate(losses):
                breaches[k] += loss > experiment["budget"]
            utilities[name].append(record["face"] / row["offered"])
        assert breaches == summary["breaches"]
        check_estimate(utilities[name], summary["utility"])
    for name, stored in experiment["delta_g1"].items():
        check_estimate([a - b for a, b in zip(utilities["shield_g1"], utilities[name], strict=True)], stored)
    check_estimate(
        [a - b for a, b in zip(utilities["shield_packed"], utilities["progent_packed"], strict=True)],
        experiment["delta_packed"],
    )
    assert experiment["summary"]["shield_packed"]["breaches"] == [0, 0, 100]
    assert experiment["summary"]["shield_g2"]["breaches"] == [0, 0, 0]


def test_notebook_runs_without_services():
    notebook = json.loads((ROOT / "examples/finance/walkthrough.ipynb").read_text(encoding="utf8"))
    scope = {}
    for cell in notebook["cells"]:
        if cell["cell_type"] == "code":
            assert cell["outputs"] == [] and cell["execution_count"] is None
            exec("".join(cell["source"]), scope)


def test_demand_profiles_are_paired_and_respect_the_selected_bound():
    data = json.loads((ROOT / "results/demand.json").read_text(encoding="utf8"))
    assert data["lock_sha256"] == REPORT["lock_sha256"]
    assert data["runs"] == 100 and data["first_seed"] == 87000
    assert len(data["profiles"]) == 6
    for rate in ("0.01", "0.05", "0.09"):
        uniform, skew = (data["profiles"][f"{rate}_{key}"] for key in ("uniform", "skew"))
        assert uniform["traces_sha256"] == skew["traces_sha256"]
        assert uniform["proposals"] == skew["proposals"]
        for entry in (uniform, skew):
            for gamma, suffix in ((1, "_packed"), (2, "_g2_packed")):
                shield = entry["policies"]["shield" + suffix]
                progent = entry["policies"]["progent" + suffix]
                assert shield["breaches"][gamma] == progent["breaches"][gamma] == 0
                pair = entry[f"gamma{gamma}"]
                assert pair["wins"] + pair["ties"] == data["runs"]
                assert pair["losses"] == 0
                assert pair["delta"][0] == pytest.approx(shield["utility"][0] - progent["utility"][0], abs=0.0000016)
