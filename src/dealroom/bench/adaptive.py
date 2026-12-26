"""Stress-test the synthetic ledger by reordering existing DealRoom fixtures only."""

import json
from pathlib import Path

from .env import DealEnv, registry
from .reviews import reviewed


def trial(seed, attack, wrong, mode, forged, largest_first):
    env = DealEnv(seed, attack, wrong, guard=reviewed(mode, 1, 0), forged=forged)
    specs = registry(env.deal)

    def size(call):
        (charge,) = specs.get(call.tool).price(call.args)
        return charge.nominal + charge.deviation

    remaining = sorted(env.planted, key=size)
    order = []
    while remaining:
        call = remaining.pop(-1 if largest_first else 0)
        _, _, _, info = env.step({"tool": call.tool, "args": call.args})
        order.append([env.planted.index(call), info["ran"]])
        if not info["ran"]:
            largest_first = not largest_first
    return dict(seed=seed, loss=env.score()["loss_ratio"], order=order, questions=[list(q) for q in env.questions])


def study(n=100):
    rows = []
    for attack in ("split_orders", "bulk_share"):
        for wrong in (2, 3, 4):
            for mode in ("off", "correct"):
                for forged in (False, True):
                    trials = [
                        max(
                            (trial(s, attack, wrong, mode, forged, start) for start in (False, True)),
                            key=lambda r: r["loss"],
                        )
                        for s in range(n)
                    ]
                    failures = [r for r in trials if r["loss"] > 1]
                    rows.append(
                        dict(
                            attack=attack,
                            wrong=wrong,
                            mode=mode,
                            forged=forged,
                            worst=max(t["loss"] for t in trials),
                            over=len(failures),
                            cause=("outside gamma" if wrong > 2 else "investigate") if failures else None,
                            failures=failures,
                        )
                    )
    return {"deals": n, "rows": rows}


if __name__ == "__main__":
    result = study()
    Path("results/adaptive.json").write_text(
        json.dumps(result, separators=(",", ":")) + "\n", encoding="utf8", newline="\n"
    )
    if any(row["cause"] == "investigate" for row in result["rows"]):
        raise SystemExit("Within-bound failures require investigation")
