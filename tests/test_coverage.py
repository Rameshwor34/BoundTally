"""Check the finite coverage experiment, reported counts and peak-loss examples."""

import json
import math
import runpy
from collections import Counter
from itertools import product
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STUDY = runpy.run_path(str(ROOT / "research/coverage.py"))
REPORT = json.loads((ROOT / "results/coverage.json").read_text(encoding="utf8"))
ARTICLE = (ROOT / "docs/COVERAGE.md").read_text(encoding="utf8")


def test_replay_exactly_matches_saved_grid():
    assert STUDY["study"]() == REPORT
    assert REPORT["checks"] == {
        "envelopes": 125 * 4,
        "containment": 125 * (1 + 4 + 7 + 8),
        "excess": 125 * (7 + 4 + 1),
        "subadditivity": 125 * 64 * 4,
        "arrival_orders": 3**5 * math.comb(5, 2) * 4,
        "review": 125 * 27 * 4 * 4,
    }
    assert f"**{sum(REPORT['checks'].values()):,} finite checks**" in ARTICLE


def test_every_case_has_an_exact_denominator_and_replayable_peak():
    profiles = REPORT["profiles"]
    assert profiles == {"balanced": [3, 3, 3], "concentrated": [6, 2, 1]}
    names = ("nominal", "per_call", "grouped", "ceiling")
    assert len(REPORT["rows"]) == 64
    assert {(r["profile"], r["gamma"], r["wrong"], r["policy"]) for r in REPORT["rows"]} == set(
        product(profiles, (1, 2), range(4), names)
    )
    assert len(REPORT["reviews"]) == 8
    assert {(r["profile"], r["rho"], r["mistaken"]) for r in REPORT["reviews"]} == set(
        product(profiles, (0, 1), (True, False))
    )
    for row in REPORT["rows"] + REPORT["reviews"]:
        counts = profiles[row["profile"]]
        orders = math.factorial(9) // math.prod(math.factorial(n) for n in counts)
        assert row["orders"] == orders
        assert 0 <= row["admitted"] <= orders * 9
        witness = row["witness"]
        assert Counter(witness["order"]) == dict(zip("ABC", counts, strict=True))
        wrong = witness["wrong"]
        assert set(wrong) <= set("ABC") and len(set(wrong)) == len(wrong)
        if "rho" in row:
            assert row["gamma"] == 1 and row["cleared"] == "A"
            assert len(wrong) == 1 and (wrong == "A") == row["mistaken"]
            assert row["cases"] == orders * (1 if row["mistaken"] else 2)
        else:
            assert len(wrong) == row["wrong"]
            assert row["cases"] == orders * math.comb(3, row["wrong"])
        assert witness["admitted"] == STUDY["replay"](
            witness["order"], row.get("policy", "grouped"), row["gamma"], row.get("rho")
        )
        assert row["worst_loss"] == sum(4 if c in wrong else 1 for c in witness["admitted"])
        hist = dict(row["histogram"])
        assert len(hist) == len(row["histogram"]) and all(n > 0 for n in hist.values())
        assert sum(hist.values()) == row["cases"]
        assert max(hist) == row["worst_loss"]
        assert sum(n for loss, n in hist.items() if loss > 10) == row["breaches"]
        assert sum((loss - 10) * n for loss, n in hist.items() if loss > 10) == row["excess_units"]


def test_admissions_do_not_depend_on_unknown_wrong_set_and_review_tolerance_recovers_grouping():
    for profile in REPORT["profiles"]:
        rows = [r for r in REPORT["rows"] if r["profile"] == profile]
        for gamma, policy in product((1, 2), ("nominal", "per_call", "grouped", "ceiling")):
            selected = [r for r in rows if r["gamma"] == gamma and r["policy"] == policy]
            assert len({r["admitted"] for r in selected}) == 1
            for row in selected:
                if policy == "ceiling" or policy == "grouped" and row["wrong"] <= gamma:
                    assert row["breaches"] == 0
        baseline = next(r for r in rows if r["gamma"] == r["wrong"] == 1 and r["policy"] == "grouped")
        reviews = [r for r in REPORT["reviews"] if r["profile"] == profile]
        merged = Counter()
        for row in reviews:
            if row["rho"] == 1:
                assert row["admitted"] == baseline["admitted"]
                merged.update(dict(row["histogram"]))
            if row["rho"] == 1 or not row["mistaken"]:
                assert row["breaches"] == 0
        assert merged == dict(baseline["histogram"])


def test_article_tables_match_the_report():
    def end(row):
        return f"{row['breaches']:,} / {row['cases']:,} | {row['worst_loss']} |"

    labels = dict(nominal="Nominal", per_call="Per call", grouped="Grouped", ceiling="Full ceiling")
    for row in REPORT["rows"]:
        work = row["admitted"] / row["orders"]
        if row["gamma"] == row["wrong"] == 1:
            assert f"| {row['profile'].title()} | {labels[row['policy']]} | {work:g} | {end(row)}" in ARTICLE
        if row["profile"] == "concentrated" and row["policy"] == "grouped" and row["wrong"]:
            assert f"| {row['gamma']} | {row['wrong']} | {work:.2f} | {end(row)}" in ARTICLE
    for row in REPORT["reviews"]:
        if row["profile"] == "concentrated":
            outcome = "Mistaken" if row["mistaken"] else "Correct"
            work = row["admitted"] / row["orders"]
            assert f"| {outcome} clearance | {row['rho']} | {work:.2f} | {end(row)}" in ARTICLE
