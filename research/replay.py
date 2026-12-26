"""Run inside the isolated replay container. Only aggregate costs, counts and synthetic fleet metrics leave it."""

import json
import sys
from pathlib import Path

from banking import banking
from fleet import grouped, original

if __name__ == "__main__":
    count = 3 if "--smoke" in sys.argv else 100
    tasks = banking()
    buckets = json.loads(Path("/refs/6/agentdojo/variant_generation/user_task_buckets.json").read_text())
    groups = buckets["buckets"]["banking"]
    if sorted(i for ids in groups.values() for i in ids) != list(range(16)):
        raise ValueError("AutoDojo labels are incompatible")
    strata = {
        key: {group: [sum(rows[f"user_task_{i}"]["utility"] for i in ids), len(ids)] for group, ids in groups.items()}
        for key, rows in tasks.items()
    }
    report = dict(
        schema=1,
        runs=count,
        banking=tasks,
        strata=strata,
        native_e3=original(count),
        uniform=grouped(count),
        skew=grouped(count, skew=True),
    )
    print(json.dumps(report, sort_keys=True, separators=(",", ":"), allow_nan=False))
