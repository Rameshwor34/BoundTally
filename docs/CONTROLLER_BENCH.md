# Local PostgreSQL admission benchmark

This measurement informed the split between the policy catalog and the mutable operations ledger. It is a local engineering comparison on synthetic data. It cannot predict production throughput or end-user latency.

## Results

Each cell shows the median of three runs of the same condition. Throughput counts completed operations per second. The latency columns report the median of three within-run 95th percentiles, in milliseconds.

| Catalog per organization | Organizations | Workers | Before, ops/s | Split, ops/s | Before p95, ms | Split p95, ms |
|---:|---:|---:|---:|---:|---:|---:|
| 100 | 1 | 1 | 40.75 | 46.37 | 31.12 | 26.51 |
| 100 | 1 | 8 | 60.18 | 63.99 | 164.77 | 185.85 |
| 100 | 4 | 8 | 100.61 | 125.83 | 137.13 | 116.01 |
| 1000 | 1 | 8 | 15.48 | 29.90 | 569.56 | 308.66 |

The largest catalog showed the largest change. The operation path stopped rewriting the catalog and stopped deep-copying unchanged rules. The state digest still covers the complete logical snapshot. For 100 records and eight workers on one organization, tail latency increased by 21.08 ms despite a small throughput improvement. The runs were sequential and short. Normal changes in host load, warm-up and background work could affect both directions.

## Method

The [driver](../scripts/controller_bench.py) uses Python 3.12 on Windows and a local Docker PostgreSQL 17.10 service. A 12-connection pool serves a fresh test database per repetition. Each organization has its own catalog and one-unit scheduled calls. A fixed random seed shuffles requests. Each organization executes 100 unique operations. Every operation performs a committed admission and a separate outcome transaction. The callback confirms immediately. The driver checks the number and uniqueness of dispatches, the exhausted daily balance, the journal event count and an independently verifiable report. The 4,200 timed operations across both implementations passed these checks.

The baseline is [20d389d](https://github.com/Rameshwor34/AgentShield/commit/20d389de270624db91b5b91b66dd1f60bb256bed) with inline catalog storage. Both runs used the same driver, workload and packages. The baseline used that revision's Python source directory first on the import path. All baseline conditions ran before the revised version. The steady-state capacity of a large ledger, the HTTP interface, token checks, provider delays, failover and geographical network variation were outside this test.

## Repeat

Install the enterprise extra, start Docker and run `python scripts/controller_bench.py --repeats 3 --out build/controller-run.json` from the project root. Use a new output path. The driver uses temporary databases in the local demo container. It prints median results and saves run-level observations. The [saved observations](../results/controller.json) include every timing run from this comparison. Timings depend on the host. The regression test checks internal consistency of the historical table without enforcing a throughput target.
