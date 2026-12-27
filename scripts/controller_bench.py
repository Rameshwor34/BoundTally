"""Local PostgreSQL admission benchmark for BoundTally. Workload uses synthetic data only."""

import argparse
import json
import math
import random
import secrets
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from enterprise_demo import scratch_database, setup

from boundtally.enterprise.authority import Authority, Identity, migrate, provision
from boundtally.enterprise.model import Intent, Limits, Record, Request, Rules
from boundtally.reports import verify_report


def measure(owner, a, n, active, tenants, workers, batch_size=1, *, paired_order=False):
    if not 1 <= batch_size <= 25 or active % batch_size:
        raise ValueError("choose a batch size from 1 to 25 that divides the workload")
    requests = [
        Request(
            operation=f"op{i}",
            revision=1,
            intent=Intent(reference=f"DOC{i}", amount=1, kind="payment", recipient="synthetic"),
        )
        for i in range(n)
    ]
    lim = Limits(daily=active, monthly_open=active, open_pct=100)
    rules = Rules(
        money_cents=lim,
        records=lim,
        catalog=[Record(intent=r.intent, group=f"entity{i % 10}", version="v1") for i, r in enumerate(requests)],
    )
    keys = ["pressure_" + secrets.token_hex(5) for _ in range(tenants)]
    for tenant in keys:
        provision(owner, tenant, rules)
    order = list(requests[:active])
    if paired_order:
        random.Random(2026).shuffle(order)
        work = [
            (Identity(t, "run", "submitter"), order[i : i + batch_size])
            for i in range(0, active, batch_size)
            for t in keys
        ]
    else:
        if batch_size != 1:
            raise ValueError("batch comparisons require paired ordering")
        work = [(Identity(t, "run", "submitter"), [r]) for t in keys for r in requests[:active]]
        random.Random(2026).shuffle(work)
    calls = []

    def send(item):
        who, group = item

        def confirm(r):
            calls.append((who.tenant, r.operation))
            return True

        start = time.perf_counter()
        if batch_size == 1:
            result = a.execute(who, group[0], confirm)
            confirmed = result["status"] == "confirmed"
        else:
            result = a.execute_batch(who, group, lambda _, rows: {r.operation: confirm(r) for r in rows})
            confirmed = len(result["statuses"]) == batch_size and set(result["statuses"].values()) == {"confirmed"}
        if result["replayed"] or not confirmed:
            raise AssertionError("unexpected admission state")
        return (time.perf_counter() - start) * 1000

    start = time.perf_counter()
    with ThreadPoolExecutor(workers) as pool:
        ms = sorted(pool.map(send, work))
    duration = time.perf_counter() - start
    assert len(calls) == len(set(calls)) == len(work) * batch_size
    assert set(calls) == {(t, r.operation) for t in keys for r in order}
    for k in keys:
        view = a.snapshot(Identity(k, "viewer", "viewer"))
        assert view["balances"][0]["remaining"] == 0
        assert view["seq"] == active * 2 // batch_size
        assert verify_report(a.export(Identity(k, "audit", "auditor")))
    return dict(
        tenants=tenants,
        threads=workers,
        catalog_per_tenant=n,
        operations=len(work) * batch_size,
        batch_size=batch_size,
        journal_events=len(work) * 2,
        calls=len(calls),
        seconds=round(duration, 3),
        ops_sec=round(len(work) * batch_size / duration, 2),
        **{f"p{q}_ms": round(ms[math.ceil(q / 100 * len(ms)) - 1], 2) for q in (50, 95, 99)},
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=3, choices=range(1, 11))
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        if args.out.exists():
            parser.error("choose an unused output file")
    runtime, _ = setup()
    results = []
    conditions = [(100, 100, 1, 1), (100, 100, 1, 8), (100, 100, 4, 8), (1000, 100, 1, 8)]
    for iteration in range(args.repeats):
        with scratch_database(runtime) as (owner, runtime_test), Authority.pooled(runtime_test, 12) as a:
            migrate(owner)
            for condition in conditions:
                row = measure(owner, a, *condition)
                results.append(dict(row, iteration=iteration + 1))
    for catalog, _active, count, workers in conditions:
        selected = [
            row
            for row in results
            if (row["catalog_per_tenant"], row["tenants"], row["threads"]) == (catalog, count, workers)
        ]
        rate = statistics.median(r["ops_sec"] for r in selected)
        latency = statistics.median(r["p95_ms"] for r in selected)
        print(
            f"{catalog} records, {count} tenants, {workers} threads. Median {rate:.2f} ops/s, p95 {latency:.2f} ms."
        )
    if args.out:
        with args.out.open("x", encoding="utf8") as output:
            json.dump(results, output, indent=2)
            output.write("\n")


if __name__ == "__main__":
    main()
