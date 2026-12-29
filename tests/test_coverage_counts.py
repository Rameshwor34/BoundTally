"""Reconstruct the published loss distributions without importing the ledger or study."""

import json
from collections import Counter
from functools import cache
from itertools import combinations
from pathlib import Path

REPORT = Path(__file__).resolve().parents[1] / "results" / "coverage.json"


def _increment(counts, source):
    return tuple(count + (i == source) for i, count in enumerate(counts))


def _admit(current, source, policy, gamma, rho):
    proposed = _increment(current, source)
    calls = sum(proposed)
    if policy == "nominal":
        affected = 0
    elif policy == "ceiling":
        affected = calls
    elif policy == "per_call":
        affected = min(calls, gamma)
    else:
        assert policy == "grouped"
        # A is cleared only in the review experiment. At zero tolerance the
        # controller treats its price as correct, even if that is a mistake.
        eligible = proposed[1:] if rho == 0 else proposed
        affected = max(map(sum, combinations(eligible, gamma)))
    return proposed if calls + 3 * affected <= 10 else current


@cache
def _count_paths(profile, policy, gamma, rho):
    """Combine prefixes with identical offered and admitted counts by source."""
    zero = (0, 0, 0)
    paths = Counter({(zero, zero): 1})
    for _ in range(sum(profile)):
        following = Counter()
        for (offered, admitted), multiplicity in paths.items():
            for i, limit in enumerate(profile):
                if offered[i] < limit:
                    new = _admit(admitted, i, policy, gamma, rho)
                    # One extension per source, regardless of the remaining
                    # number of indistinguishable calls from that source.
                    following[_increment(offered, i), new] += multiplicity
        paths = following
    return {admitted: n for (offered, admitted), n in paths.items() if offered == profile}


def test_counts_from_merged_prefixes():
    report = json.loads(REPORT.read_bytes())
    assert (report["budget"], report["offered"], report["nominal"], report["deviation"]) == (10, 9, 1, 3)
    assert (len(report["rows"]), len(report["reviews"])) == (64, 8)
    for row in report["rows"] + report["reviews"]:
        profile = tuple(report["profiles"][row["profile"]])
        rule = (row.get("policy", "grouped"), row["gamma"], row.get("rho"))
        counts = _count_paths(profile, *rule)
        assert sum(counts.values()) == row["orders"]
        assert sum(sum(a) * n for a, n in counts.items()) == row["admitted"]

        # Actual errors are revealed after admission. Derive losses for each
        # possible wrong set without relying on the study's enumeration order.
        if "mistaken" in row:
            wrong_sets = [(0,)] if row["mistaken"] else [(1,), (2,)]
        else:
            wrong_sets = list(combinations(range(3), row["wrong"]))
        hist = Counter()
        for admitted, n in counts.items():
            for wrong in wrong_sets:
                hist[sum(admitted) + 3 * sum(admitted[i] for i in wrong)] += n
        assert [[loss, n] for loss, n in sorted(hist.items())] == row["histogram"], (profile, rule, wrong_sets)
        assert sum(hist.values()) == row["cases"]
        assert sum(n for loss, n in hist.items() if loss > 10) == row["breaches"]
        assert sum(max(0, loss - 10) * n for loss, n in hist.items()) == row["excess_units"]

        example = row["witness"]
        current = (0, 0, 0)
        sequence = ""
        for call in example["order"]:
            new = _admit(current, "ABC".index(call), *rule)
            if new != current:
                sequence += call
            current = new
        wrong = tuple("ABC".index(c) for c in example["wrong"])
        assert sequence == example["admitted"] and wrong in wrong_sets
        assert len(sequence) + 3 * sum(current[i] for i in wrong) == row["worst_loss"] == max(hist)
