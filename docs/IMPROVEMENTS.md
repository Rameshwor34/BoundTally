# AgentShield enterprise implementation brief

The target is a production security product with publishable evidence. Multiple customers share a central service, gateway hosts enforce the same budget, and a disconnected gateway may execute only work reserved in advance. The demonstration uses synthetic financial data. Operating a live payment service, independent review and publication require separate deployment decisions.

## 50 changes and acceptance checks

| # | Capability | How to check it |
|---:|---|---|
| 1 | Validate TOML types, field lists and bounds | Bad fixed prices and boolean quotas fail before opening storage |
| 2 | Check a policy without writing state | Missing evidence headers identify the missing column |
| 3 | Typed tool arguments | Wrong types fail before accounting |
| 4 | Bind backing to a specific payment | A different recipient or amount cannot reuse the evidence |
| 5 | Price files from a trusted catalog | The caller cannot supply a cheaper folder or size |
| 6 | Version evidence and count distinct valid owners | Expired evidence and copies confer no additional rights |
| 7 | Version organization policies and suspend new admissions | Stale revisions and suspended organizations cannot spend online |
| 8 | Share quotas and all caps atomically | Two gateways compete for the last available unit |
| 9 | Check eligibility before review | Invalid work cannot consume a review slot |
| 10 | Deduplicate operations and business references | Retries return status and altered intent conflicts |
| 11 | Persist dispatch and ambiguous outcomes | A timeout stays charged until reconciled |
| 12 | Explain the robust price | Contributions add up to the displayed exposure |
| 13 | Configure review burden | Thresholds and review count have explicit bounds |
| 14 | Invalidate stale findings | Changed facts remove prior discounts |
| 15 | Preview reviewer decisions | Compare both answers before changing the ledger |
| 16 | Record who reviewed what | Capture the actor, basis, time and resulting balances |
| 17 | Isolate organizations in PostgreSQL | Enforce row security and serialize by organization |
| 18 | Reserve offline rights before disconnect | Outstanding reservations survive outages and window changes |
| 19 | Enforce a short offline lifetime | Clock uncertainty or restart disables new local debits |
| 20 | Seal and reconcile offline work | Ordered, replay-safe settlement releases only proven unused rights |
| 21 | Link decisions to actor and policy | Identify every operation after a restart |
| 22 | Journal state changes in the same transaction | Failed writes roll back both state and event |
| 23 | Export a report without raw arguments | Known identifiers do not appear |
| 24 | Validate versioned report envelopes | Reject invalid structure and preserve legacy checks |
| 25 | Recompute balances from individual charges | Reject inconsistent grouped amounts even with a fresh chain |
| 26 | Share RPC validation | Malformed calls fail before dispatch |
| 27 | Validate routing for a strict transport profile | Missing or conflicting metadata cannot silently downgrade |
| 28 | Bound request size and concurrent work | Reject excess load predictably |
| 29 | Limit stdio frames before decoding | Oversized frames are discarded |
| 30 | Supervise tool processes | Timed-out or failed adapters leave an uncertain outcome |
| 31 | Separate machine, reviewer, auditor and administrator identities | Check organization and role on every operation |
| 32 | Rotate credentials and accept verified identity provider tokens | Old identities can be revoked without rewriting history |
| 33 | Review queue with conflict checks | Only one answer on a given version succeeds |
| 34 | Enterprise operations console | Show live usage, offline reservations and activity by organization |
| 35 | Reconciliation queue | Operators settle unknown outcomes without replaying payments |
| 36 | Private operational metrics | View counts and latency without payment details |
| 37 | Surface actionable alerts | Show pending work, expired reservations and overshoot |
| 38 | Compare both defenses in the public lab | Show work, breaches and loss against a common limit |
| 39 | Explain a decision | Inspect the effect, charge and applicable budget |
| 40 | Separate report verification results | Distinguish chain, arithmetic, limits and independent head match |
| 41 | Accessible keyboard and small-screen flows | Check navigation, focus and announcements |
| 42 | Recover the browser engine | Allow retry and mark stale results |
| 43 | Record run settings | Reject incompatible study resumes |
| 44 | Replay tool outcomes | New traces check every response and completion cause |
| 45 | Freeze an independent evaluation protocol | Keep evaluation and development seeds disjoint |
| 46 | Separate capability from protection | Include all runs and report cutoff sensitivity |
| 47 | Quantify uncertainty in breaches and work | Publish denominators and intervals including zero events |
| 48 | Stress correlated reviewer mistakes | Report actual and repriced excess separately |
| 49 | Test across backends and outage states | Exercise competing writers, restarts and duplicate settlement |
| 50 | Verify releases and record build inputs | Test packages, browsers, provenance and dependency inventory |

The implementation first establishes the transaction and trust boundaries, then connects the gateways and console, then independently checks the results. The individual checks above define scope. They do not establish certification or suitability for live money.

## Implementation map for 0.5.0a1

| Checks | Code and verification |
|---|---|
| 1–4 | [Local policy](../src/agentshield/policy.py), [kernel](../src/agentshield/kernel.py), [policy checks](../tests/test_validation.py) and [finance example](../examples/finance/policy.toml) |
| 5–16 | [Catalog and admission](../src/agentshield/enterprise/model.py), [transaction and review service](../src/agentshield/enterprise/authority.py) and [enterprise tests](../tests/test_enterprise.py) |
| 17–22 | [Database schema](../src/agentshield/enterprise/schema.sql), [offline gateway](../src/agentshield/enterprise/edge.py) and [PostgreSQL test runner](../scripts/test_demo.py) |
| 23–25 | [Pseudonymous export](../src/agentshield/enterprise/report.py) and [independent verifier](../src/agentshield/reports.py) |
| 26–30 | [RPC boundary](../src/agentshield/rpc.py), [stdio gateway](../src/agentshield/gateway.py), [HTTP service](../src/agentshield/enterprise/server.py) and [process tests](../tests/test_gateway.py) |
| 31–37 | [Identities](../src/agentshield/enterprise/server.py), [console](../src/agentshield/enterprise/ui/console.js) and [browser checks](../site/enterprise.cjs) |
| 38–42 | [Interactive lab](../site/app.js), [decision reconstruction](../site/demo.py) and [browser checks](../site/smoke.cjs) |
| 43–48 | [Run settings](../src/dealroom/bench/llm.py), [replay](../src/dealroom/bench/replay.py), [protocol](PROTOCOL.md) and [results](VALIDATION.md) |
| 49–50 | [Differential and outage tests](../tests/test_enterprise.py), [CI](../.github/workflows/ci.yml), [inventory](../scripts/package_release.py) and [installer verification](../scripts/verify_release.py) |

The [deployment guide](ENTERPRISE.md) documents trust assumptions and operating risks. The [research map](RESEARCH.md) distinguishes the local study from external replication.
