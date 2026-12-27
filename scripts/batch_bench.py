"""Paired batch and single-request throughput on isolated synthetic PostgreSQL tenants."""

import argparse
import json
import platform
import statistics
from pathlib import Path

from controller_bench import measure
from enterprise_demo import scratch_database, setup

from boundtally.enterprise.authority import Authority, migrate

CONDITIONS = [(100, 100, 1, 1), (100, 100, 1, 8), (100, 100, 4, 8), (1000, 100, 1, 8)]
SIZE = 20


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    if args.out.exists():
        parser.error("choose an unused output file")
    runtime, _ = setup()
    data = dict(schema=1, python=platform.python_version(), system=platform.system(), runs=[])
    for repetition in range(5):
        with scratch_database(runtime) as (owner, dsn), Authority.pooled(dsn, 12) as a:
            migrate(owner)
            for i, condition in enumerate(CONDITIONS):
                order = [1, SIZE] if (repetition + i) % 2 == 0 else [SIZE, 1]
                pair = {}
                for size in order:
                    pair[str(size)] = measure(owner, a, *condition, batch_size=size, paired_order=True)
                data["runs"].append(dict(condition=i, repetition=repetition, order=order, results=pair))
                print(repetition, i, pair["1"]["ops_sec"], pair[str(SIZE)]["ops_sec"], flush=True)
    with args.out.open("x", encoding="utf8", newline="\n") as stream:
        json.dump(data, stream, indent=2)
        stream.write("\n")
    for i, condition in enumerate(CONDITIONS):
        pairs = [r["results"] for r in data["runs"] if r["condition"] == i]
        ratios = [p[str(SIZE)]["ops_sec"] / p["1"]["ops_sec"] for p in pairs]
        print(condition, "median paired throughput ratio", round(statistics.median(ratios), 2))


if __name__ == "__main__":
    main()
