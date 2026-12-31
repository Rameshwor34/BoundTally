# Two measurements with different baselines

## Default distribution size

For each project, count the bytes a fresh installation needs for its published base archive and required dependencies. The comparison assumes Python or Node is already present. Each distinct resolved archive is counted once. No package scripts, project tools or third-party models ran during measurement.

| Release | Distinct archives | Project download | With required dependencies | Uncompressed file content |
|---|---:|---:|---:|---:|
| [BoundTally 0.6.0a4](https://github.com/Rameshwor34/BoundTally/releases/tag/v0.6.0a4) | 1 | 127,302 B | 127,302 B | 338,978 B |
| [AgentShield-X 0.3.0](https://pypi.org/project/agentshield-x/0.3.0/) | 7 | 58,692 B | 3,052,078 B | 9,062,669 B |
| [ECC AgentShield 1.6.0](https://www.npmjs.com/package/ecc-agentshield/v/1.6.0) | 61 | 559,375 B | 3,618,137 B | 18,501,135 B |

BoundTally's base download used 4.17% of AgentShield-X's and 3.52% of ECC AgentShield's bytes including dependencies. AgentShield-X's project archive alone was roughly half the size of BoundTally's. The Python and npm ecosystems use different packaging conventions. These results describe distribution cost only. They cannot establish equivalent capabilities, operational latency, installation time, security, or overall superiority. BoundTally's optional integrations, signing support and enterprise controller add dependencies.

### Dependencies and command names

| Project | Dependency download | Files across archives | Main command |
|---|---:|---:|---|
| BoundTally | 0 B | 57 | `boundtally` |
| AgentShield-X | 2,993,386 B | 196 | `agentshield` |
| ECC AgentShield | 3,058,762 B | 2,287 | `agentshield` |

Each file is counted once per archive before installation. Counts include documentation and metadata. They do not count generated launchers or represent lines of code. The two AgentShield packages declare the same command in their Python and npm manifests. Use separate environments or explicit executable paths when comparing them. BoundTally also declares three administrative commands that require the enterprise extra.

The snapshot uses Windows x64 CPython 3.12 wheels and npm 11.13.0 resolution with Node 24.17.0. Resolution used `pip download --only-binary=:all: --platform win_amd64 --python-version 312 --implementation cp --abi cp312 agentshield-x==0.3.0` and `npm install --ignore-scripts --package-lock-only --omit=dev --save-exact ecc-agentshield@1.6.0` in clean directories. No optional npm packages appeared. The Python target and published BoundTally wheel are pinned. Re-resolving ranges later may change the result.

Run `python scripts/distribution_study.py` from the source checkout. It verifies a [fixed list of public downloads](https://github.com/Rameshwor34/BoundTally/blob/main/research/distributions.json), reads archive metadata without extracting files and compares [all recorded totals](../results/distributions.json). Repeat using `--offline` once cached. Uncompressed size is the sum of regular file payloads, excluding filesystem overhead, caches and environment setup.

## Batch throughput and request latency

This separate experiment compares two paths within BoundTally. Five paired runs alternate which path starts first in each configuration. The throughput multiple is the median of the five paired ratios. The other columns are medians of the individual runs. The ratio of column medians may differ from the median of paired ratios.

| Catalog | Tenants | Workers | Single ops/s | Batch ops/s | Multiple | Single request p95 | Batch request p95 |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 100 | 1 | 1 | 56.39 | 976.64 | 17.31× | 22.05 ms | 24.27 ms |
| 100 | 1 | 8 | 89.17 | 1,135.76 | 13.54× | 114.14 ms | 85.44 ms |
| 100 | 4 | 8 | 183.09 | 2,236.66 | 12.88× | 58.67 ms | 78.26 ms |
| 1,000 | 1 | 8 | 40.09 | 704.72 | 17.59× | 217.94 ms | 140.11 ms |

Every tenant has 100 distinct one-unit payments in a fixed shuffled order. Both paths use the same admission function, policy, pool size, trusted records and ledger model. Batch requests group 20 payments and commit two journal entries for the group. The single path commits twice per payment. Each repetition uses a disposable database and distinct organizations. The driver checks all 7,000 simulated dispatches across both paths for uniqueness, expected operation identities, exhausted daily balance, journal count and valid evidence export.

The adapter confirms immediately. Throughput includes local database work and worker scheduling. The worker count is a configured ceiling. Single-tenant batch cases have five requests and can occupy at most five workers. Each request timer starts inside its assigned worker and excludes waiting for that worker. It excludes startup, queue formation, a real adapter network call, external settlement and post-run verification. Two configurations had higher p95 request time with batching. There are only five batch requests per single-tenant run, so p95 there is the maximum. Do not use these values as a production service objective. No competitor throughput was measured.

With the enterprise extra, Docker and PostgreSQL 17 available through the demo, run `python scripts/batch_bench.py --out build/new-run.json`. The original [raw timings](../results/batch.json) are host-specific. The study ran with Python 3.12.10 on Windows. See the [adapter contract](https://github.com/Rameshwor34/BoundTally/blob/main/docs/BATCH.md) for retry and partial outcome semantics.
