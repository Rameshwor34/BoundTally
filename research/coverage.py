"""Exhaustive, deterministic comparisons on three abstract sources of pricing errors."""

import argparse
import json
from collections import Counter
from functools import cache
from itertools import combinations, product
from pathlib import Path

from boundtally import Charge, Overdraw, RobustLedger, robust_exposure, two_lanes
from boundtally.ledger import checked_exposure

SOURCES = "ABC"
PROFILES = {"balanced": [3, 3, 3], "concentrated": [6, 2, 1]}
POLICIES = ("nominal", "per_call", "grouped", "ceiling")
OFFERED, BUDGET, NOMINAL, DEVIATION = 9, 10, 1, 3
SUBSETS = tuple(frozenset(s) for n in range(4) for s in combinations(SOURCES, n))
RESULT = Path(__file__).resolve().parents[1] / "results" / "coverage.json"


def require(ok, context):
    if not ok:
        raise RuntimeError(f"coverage check failed: {context}")


def orders(counts):
    """Enumerate each distinct source sequence once, in lexical order."""
    for stream in product(SOURCES, repeat=OFFERED):
        if all(stream.count(k) == n for k, n in zip(SOURCES, counts, strict=True)):
            yield "".join(stream)


def loss(approved, wrong):
    """Charge every admitted item at the upper end of the chosen source's interval."""
    return sum(NOMINAL + (DEVIATION if k in wrong else 0) for k in approved)


@cache
def enumerate_price(approved, policy, gamma, rho):
    """Oracle over item indices or true source subsets. No ledger or top-k computation."""
    if policy == "nominal":
        return loss(approved, ())
    if policy == "ceiling":
        return loss(approved, SOURCES)
    if policy == "per_call":
        return max(
            sum(NOMINAL + (DEVIATION if i in wrong else 0) for i in range(len(approved)))
            for n in range(gamma + 1)
            for wrong in combinations(range(len(approved)), n)
        )
    require(policy == "grouped", "unknown policy")
    return max(loss(approved, u) for u in SUBSETS if len(u) <= gamma and (rho != 0 or "A" not in u))


def replay(stream, policy, gamma, rho=None):
    """Replay the actual reserve/commit path and check every attempted transition."""
    limit = {"nominal": 0, "ceiling": None, "per_call": gamma, "grouped": gamma}[policy]
    ledger = RobustLedger("toy", {"units": BUDGET}, gamma=limit, rho=rho or 0)
    if rho is not None:
        ledger.review("units", "A", wrong=False)
    accepted = ""
    for i, source in enumerate(stream):
        key = str(i) if policy == "per_call" else source
        charge = Charge("units", NOMINAL, DEVIATION, key)
        expected = enumerate_price(accepted + source, policy, gamma, rho)
        try:
            reservation = ledger.reserve([charge])
        except Overdraw as exc:
            require(expected > BUDGET and expected == exc.exposure, "incorrect refusal")
        else:
            require(expected <= BUDGET, "incorrect admission")
            ledger.commit(reservation)
            accepted += source
        require(ledger.exposure("units") == enumerate_price(accepted, policy, gamma, rho), "incorrect balance")
    return accepted


def summarize(pairs, worlds):
    histogram = Counter()
    worst = -1
    witness = None
    for order, accepted in pairs:
        for wrong in worlds:
            amount = loss(accepted, wrong)
            histogram[amount] += 1
            if amount > worst:
                worst = amount
                witness = dict(order=order, admitted=accepted, wrong="".join(sorted(wrong)))
    return dict(
        orders=len(pairs),
        admitted=sum(len(accepted) for _, accepted in pairs),
        cases=sum(histogram.values()),
        breaches=sum(n for amount, n in histogram.items() if amount > BUDGET),
        worst_loss=worst,
        excess_units=sum(max(0, amount - BUDGET) * n for amount, n in histogram.items()),
        histogram=[[amount, n] for amount, n in sorted(histogram.items())],
        witness=witness,
    )


def comparison():
    rows, reviews = [], []
    for profile, counts in PROFILES.items():
        streams = list(orders(counts))
        for gamma, policy in product((1, 2), POLICIES):
            pairs = [(s, replay(s, policy, gamma)) for s in streams]
            for wrong in range(4):
                stats = summarize(pairs, [u for u in SUBSETS if len(u) == wrong])
                if policy == "ceiling" or (policy == "grouped" and wrong <= gamma):
                    require(stats["breaches"] == 0, "in-model overrun")
                rows.append(dict(profile=profile, gamma=gamma, policy=policy, wrong=wrong, **stats))
        # Same review inputs under both tolerances. Vary only which source is actually wrong.
        for rho in (0, 1):
            pairs = [(s, replay(s, "grouped", 1, rho)) for s in streams]
            for mistaken in (False, True):
                worlds = [u for u in SUBSETS if len(u) == 1 and ("A" in u) == mistaken]
                stats = summarize(pairs, worlds)
                if rho or not mistaken:
                    require(stats["breaches"] == 0, "in-model review overrun")
                reviews.append(dict(profile=profile, gamma=1, cleared="A", rho=rho, mistaken=mistaken, **stats))
    return rows, reviews


def check_orders():
    """Theorem 3 with two backed and three open items, including every interleaving."""
    count = 0
    for gamma, stream, slots in product(range(4), product(SOURCES, repeat=5), combinations(range(5), 2)):
        backed, other = two_lanes("lanes", {"units": 8}, gamma, 50)
        for i, source in enumerate(stream):
            lane = backed if i in slots else other
            try:
                lane.commit(lane.reserve([Charge("units", 1, 1, source)]))
            except Overdraw:
                require(lane is other, "backed item refused")
            require(backed.exposure("units") <= 8 and other.exposure("units") <= 4, "lane invariant")
        count += 1
    return count


def theorem_checks():
    """Finite checks on a separate integer grid. The proofs cover the general case."""
    counts = Counter()
    for values in product(range(5), repeat=3):
        d = dict(zip(SOURCES, values, strict=True))
        extra = {u: sum(d[k] for k in u) for u in SUBSETS}
        for gamma in range(4):
            # Use the smallest budget that admits the whole set.
            budget = robust_exposure(9, d, gamma)
            require(budget == 9 + max(extra[u] for u in SUBSETS if len(u) <= gamma), "exposure")
            counts["envelopes"] += 1
            for wrong in SUBSETS:
                if len(wrong) <= gamma:
                    require(9 + extra[wrong] <= budget, "containment")
                    counts["containment"] += 1
                else:
                    ignored = max(extra[u] for u in SUBSETS if u <= wrong and len(u) == gamma)
                    require(9 + extra[wrong] <= budget + (extra[wrong] - ignored), "excess loss")
                    counts["excess"] += 1
            for amounts in product(range(4), repeat=3):
                e = dict(zip(SOURCES, amounts, strict=True))
                together = robust_exposure(12, {k: d[k] + e[k] for k in SOURCES}, gamma)
                require(together <= budget + robust_exposure(3, e, gamma), "subadditivity")
                counts["subadditivity"] += 1
            for statuses in product((True, False, None), repeat=3):
                findings = {k: v for k, v in zip(SOURCES, statuses, strict=True) if v is not None}
                known = {k for k, v in findings.items() if v}
                cleared = set(findings) - known
                for rho in range(4):
                    exact = 9 + max(
                        extra[u] for u in SUBSETS if known <= u and len(u - known) <= gamma and len(u & cleared) <= rho
                    )
                    require(checked_exposure(9, d, gamma, findings, rho) == exact, "review envelope")
                    counts["review"] += 1
    counts["arrival_orders"] = check_orders()
    return dict(counts)


def study():
    rows, reviews = comparison()
    return dict(
        schema=1,
        nominal=NOMINAL,
        deviation=DEVIATION,
        budget=BUDGET,
        offered=OFFERED,
        profiles=PROFILES,
        rows=rows,
        reviews=reviews,
        checks=theorem_checks(),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="compare with committed results without writing")
    args = parser.parse_args()
    text = json.dumps(study(), indent=2, sort_keys=True, allow_nan=False) + "\n"
    if args.check:
        if text != RESULT.read_text(encoding="utf8"):
            raise SystemExit("coverage results differ")
        print("Coverage study and theorem checks matched")
    else:
        RESULT.write_text(text, encoding="utf8", newline="\n")


if __name__ == "__main__":
    main()
