"""Sensitivity analysis on the same 100 secondary seeds under each demand profile."""

import hashlib
import json

import fleetsim
from fleet import ARMS, estimate, grouped


def sensitivity(runs):
    profiles = {}
    for probability in (0.01, 0.05, 0.09):
        fleetsim.P["p_burst"] = probability
        paired = None
        for skew in (False, True):
            trial = grouped(runs, skew, first_seed=87000, arms=(*ARMS, "progent_g2_packed", "shield_g2_packed"))
            windows = trial["windows"]
            offers = [record["trace"] for record in windows]
            if paired is not None and paired != offers:
                raise RuntimeError("unpaired proposals across group assignments")
            paired = offers
            report = dict(
                proposals=sum(record["proposals"] for record in windows),
                traces_sha256=hashlib.sha256("".join(offers).encode()).hexdigest(),
                policies=trial["summary"],
            )
            for suffix, key in (("_packed", "gamma1"), ("_g2_packed", "gamma2")):
                deltas = []
                for row in windows:
                    eligible = row["policies"]["shield" + suffix]
                    baseline = row["policies"]["progent" + suffix]
                    deltas.append((eligible["face"] - baseline["face"]) / row["offered"])
                report[key] = dict(
                    delta=estimate(deltas),
                    wins=sum(v > 0 for v in deltas),
                    ties=sum(v == 0 for v in deltas),
                    losses=sum(v < 0 for v in deltas),
                )
            name = "skew" if skew else "uniform"
            profiles[f"{probability}_{name}"] = report
    return dict(schema=1, first_seed=87000, runs=runs, profiles=profiles)


if __name__ == "__main__":
    print(json.dumps(sensitivity(100), sort_keys=True, allow_nan=False))
