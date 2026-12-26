# What survives outside DealRoom?

[Browse the results](https://rameshwor34.github.io/AgentShield/#results) · [Task and window data](../results/external.json) · [Pinned inputs](https://github.com/Rameshwor34/AgentShield/blob/main/research/upstream.json) · [Reference tracker](https://github.com/Rameshwor34/AgentShield/blob/main/docs/COMPARISONS.md)

**A fixed plan can be refused before any payment is made.** On AgentDojo banking task 15, the reference calls include a 2,200 rent change and a 10 transfer. Each passes a 2,200 per-call rule. Together they exceed the limit. Checking only the running total stops the last transfer, after the account has already changed. Funding the whole plan first refused it with the initial account intact.

**Order matters for independent payments.** In the fleet study, a Progent rule with equal shares beat AgentShield's first-come policy. When both had access to the complete queue, AgentShield tied the packed baseline on evenly distributed demand and gained 1.67 percentage points on concentrated demand. Those comparisons use a synthetic model with at most one wrong group. Both batch policies failed the two-error stress test.

A [follow-up study](DEMAND.md) changes demand and adds batch policies covering two wrong groups. The results below preserve the initial comparison.

## 1. External banking utility

[AgentDojo](https://github.com/ethz-spylab/agentdojo/tree/089ed468cf3ed0322acc66b0211f26d9d90dbf60) supplies the banking environment, 16 user tasks through version 1.2.2, tools, reference plans, reference answers and utility functions. The unguarded reference passed 16/16. The harness runs the original GroundTruthPipeline through TaskSuite.run_task_with_pipeline. It substitutes inert imports for an unused chat client constant and logger. It loads only the modules needed for the clean tasks. There is no model, live account or injection task. These scores measure compatibility with the reference actions. They say nothing about model accuracy or resistance to prompt injection.

The same task starts from a fresh state for each policy and cap. Values are converted to whole cents. We count a transfer or one scheduled installment at its full updated face value. Updates with an unchanged amount still count. Recurring lifetime liability, additional fees and nonmonetary harms are outside this metric. All nonfinancial tools pass in the per-call and streaming arms. A refused action returns a placeholder and evaluation continues, so task success can include a refused no-op. The second outcome returned by the upstream runner for an absent injection task is ignored.

| Task cap | Progent per call | AgentShield streaming | Both in series | Funded plan |
|---:|---:|---:|---:|---:|
| 100 | 12 / 16 | 12 / 16 | 12 / 16 | 12 / 16 |
| 1,200 | 15 / 16 | 15 / 16 | 15 / 16 | 15 / 16 |
| 2,200 | 16 / 16* | 15 / 16 | 15 / 16 | 15 / 16 |
| 2,210 | 16 / 16 | 16 / 16 | 16 / 16 | 16 / 16 |

*The per-call policy exceeded the task cap once at 2,200. At 100 and 1,200, each streaming policy left one changed account on a task with a refusal. At 2,200, AgentShield and the combined streaming policy also left one changed account. Across all four caps, preflight had zero over-limit tasks and zero changed accounts on refused tasks. The caps were selected after inspecting reference amounts to test boundaries. These are descriptive cases with repeated inputs.*

[Progent](https://github.com/sunblaze-ucb/progent/tree/3e797539fbcd55b92459d627e29fdaef16b9089a) runs its original check_tool_call interpreter with our explicit amount predicates. Policy generation is disabled. This tests one configuration. A stateful predicate could implement cumulative controls. The funding arm needs advance knowledge of the complete plan. It commits its entire conservative price before the first effect. It cannot undo a provider failure or guarantee atomic external settlement.

We also stratify by the [AutoDojo](https://github.com/xhOwenMa/AutoDojo/tree/aa458794b7eb7f082e94daeac4c0f55bfc0c90cc) banking labels. At 100 the funded plan passed 1/3 action-open, 8/9 parameter-open and 3/4 fully specified tasks. At 2,200 only the fully specified group lost a task. This illustrates why interpreting every refusal as evidence of ambiguity would be misleading.

## 2. Unmodified Irreversibility Budget simulator

We ran [the original fleet simulator](https://github.com/mpi-dsg/irreversibility-budget/blob/1acf210fb20921206375b398b4e0ee07c988f368/sim/fleetsim.py) with its E3 scale factors, budget regime, default recovery model and seeds 3000–3099. Each row summarizes 100 windows. The tolerance is 250,000. Lower declared charges increase both executed purchase value and exposure.

| Charge scale | Over limit | Mean realized loss | Offered value executed |
|---:|---:|---:|---:|
| 0.25 | 100 | 477,796.67 | 80.06% |
| 0.50 | 24 | 237,782.11 | 39.86% |
| 0.75 | 0 | 158,962.52 | 26.45% |
| 1.00 | 0 | 119,030.92 | 20.00% |
| 1.50 | 0 | 79,955.91 | 13.28% |
| 2.00 | 0 | 59,896.81 | 10.02% |
| 4.00 | 0 | 29,986.65 | 4.93% |

The simulator samples recovery only on admission, so the subsequent proposal sequence can differ across scales. We make no paired or AgentShield superiority claim from this table.

## 3. Paired extension with wrong records

Our [instrumented driver](https://github.com/Rameshwor34/AgentShield/blob/main/research/fleet.py) applies four changes in memory to the pinned simulator. It rounds purchase values up to multiples of four, selects the declared charge, introduces an admission hook and substitutes grouped residual losses. On refusal the attempted proposal consumes a rate slot and a discarded recovery draw. The upstream budget branch remains intact for the IB arms. We check every native budget decision against an integer calculation, compare every proposal in order, check executed value and reconcile the original counters. No policy sees which group will be wrong.

There are 50 agents, five dependency classes and a budget of 250,000. Each effect loses 25% of face, rising to 100% if its class is wrong. We test the largest possible realized total over zero, one or two wrong groups. A breach means at least one assignment exceeds the cap. This is a stress test and does not estimate frequency in a real provider. Even demand assigns 10 agents per class. Concentrated demand assigns 40 agents to one and divides the rest as evenly as possible. Both assignments reuse exactly the same 14,657 proposals over 100 seeds from 41000 through 41099.

| Policy | Even work | Concentrated work | Breaches with one wrong, even / concentrated | With two wrong |
|---|---:|---:|---:|---:|
| Progent per call | 100% | 100% | 100 / 100 | 100 / 100 |
| IB at nominal | 41.78% | 41.78% | 100 / 100 | 100 / 100 |
| IB at full face | 10.40% | 10.40% | 0 / 0 | 0 / 0 |
| Progent equal shares | 25.63% | 21.63% | 0 / 0 | 100 / 100 |
| AgentShield Γ=1 | 22.35% | 12.62% | 0 / 0 | 100 / 98 |
| AgentShield Γ=2 | 15.93% | 11.36% | 0 / 0 | 0 / 0 |
| Progent packed shares | 26.15% | 22.11% | 0 / 0 | 100 / 100 |
| AgentShield balanced batch | 26.15% | 23.77% | 0 / 0 | 100 / 100 |

Work is the mean per-window fraction of offered face value executed. Each breach column gives two counts, each out of 100. Under correct prices only the per-call rule breached the cap. Γ counts wrong groups and differs from the upstream quantile parameter. The per-call rule repeats the simulator's 50,000 gate. Equal shares use a custom stateful Progent predicate, tracking each class's executed face against 125,000. That cap allows one class to lose all its face and four others to lose one quarter. All online arms consume offers in order.

Both batch arms get the full queue and the same subset-sum packing routine. Progent enforces separate fixed shares. AgentShield searches for the highest common ceiling whose reachable class totals fit the joint bound. It can use capacity left by smaller groups. Every selected item still has to pass its running gate. This procedure optimizes a common ceiling. A different allocation can achieve higher total value. It assumes interchangeable independent jobs with one dimension and a common price ratio. It cannot split a dependent workflow.

The paired advantage of AgentShield over packed fixed shares was **0.00 points** on even demand and **1.67 points** on concentrated demand (approximate 95% interval 1.50 to 1.83). Online Γ=1 lost 3.28 points to equal shares on even demand (interval −3.62 to −2.95). Intervals use the mean window difference ± 1.96 sample standard errors. They describe simulation variability conditional on these parameters. This exploratory design was developed after pilot runs on the same generator. It lacks a blinded holdout, model policy generation, independent replication and a comparison to an adaptive stateful Progent implementation of the identical bound.

## Reproduce from the source checkout

Run with Docker and Python 3.11 or later. The first command downloads only hash-checked public inputs and builds an isolated Python 3.12 image. The second reuses the image and inputs. The last command checks all saved numbers and traces.

```sh
python scripts/external_bench.py --smoke
python scripts/external_bench.py --offline --smoke
python scripts/external_bench.py --offline
```

The container runs as a non-root user without a network or writable source mounts. The four upstream licenses remain beside their cached inputs. Third-party sources, prompts, account data and tool arguments are excluded from the report. The published file contains task identifiers, aggregate outcomes, synthetic window results and proposal digests. Use `--save` only when intentionally replacing the study. The [walkthrough](https://github.com/Rameshwor34/AgentShield/blob/main/examples/finance/walkthrough.ipynb) demonstrates the core functions offline.
