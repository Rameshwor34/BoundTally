# How demand changes the value of batch planning

[Interactive results](https://rameshwor34.github.io/AgentShield/#results) · [Saved estimates and counts](../results/demand.json) · [Initial experiment](EXTERNAL.md)

**Concentration makes unused capacity matter.** In light traffic with 80% of agents in one group, AgentShield completed 40.45% of offered purchase value under a two-group error bound. An equal-share Progent rule with the same coverage and access to the same queue completed 30.50%. Both stayed within the cap. With evenly distributed agents at standard or heavy traffic, the two tied.

## The cost of getting the assumption wrong

At the same light, concentrated setting, the earlier one-group planner completed 47.38%. Allowing a second wrong group in the loss calculation pushed it over budget in 100/100 windows. The one-group fixed-share comparator breached in 15/100. A planner can use spare capacity in a way that leaves less protection when its assumptions fail.

We extended the planner to cover multiple wrong groups. With coverage for two, the light, concentrated case gave up 6.93 percentage points of completed value. Under two actual errors both two-group policies had zero breaches in each of the six profiles. This is conditional on correct grouping, conservative upper prices, a fresh ledger and complete mediation.

| Burst rate | Assignment | AgentShield Γ=1 | AgentShield Γ=2 | Progent packed Γ=2 | Γ=2 gain in points, approximate 95% interval |
|---|---|---:|---:|---:|---:|
| 1% | Even | 77.74% | 58.35% | 57.60% | 0.76 [0.49, 1.02] |
| 1% | Concentrated | 47.38% | 40.45% | 30.50% | 9.96 [9.08, 10.84] |
| 5% | Even | 26.15% | 19.02% | 19.02% | 0.00 [0.00, 0.00] |
| 5% | Concentrated | 23.57% | 17.89% | 17.32% | 0.57 [0.48, 0.65] |
| 9% | Even | 15.53% | 11.30% | 11.30% | 0.00 [0.00, 0.00] |
| 9% | Concentrated | 15.28% | 11.20% | 11.13% | 0.06 [0.04, 0.09] |

Each cell is the mean share of purchase value completed over 100 simulated windows. Differences use unrounded paired values. Intervals use the mean difference ± 1.96 sample standard errors. Ties on a finite sample do not establish equivalence on future workloads.

## Why the packed comparison has a built-in ordering

Consider G classes that lose one quarter of their admitted face value, with up to Γ classes losing all of it. Let B be the total budget. When 1 ≤ Γ ≤ G, an equal-share policy can assign each class a face cap of floor(4B / (G + 3Γ)). It carries at most G quarters of that cap in nominal cost and at most 3Γ quarters extra.

For any common ceiling c, compute each class's largest reachable sum no greater than c by subset sum. The vector of class totals increases componentwise or stays fixed as c rises. Both nominal loss and the sum of the Γ largest deviations are therefore nondecreasing. The equal-share ceiling is feasible, including when rounded down to the planner's integer units. Searching for the largest feasible common ceiling must match or exceed that baseline's completed value. This reasoning requires the same indivisible offers, price ratio, complete queue and exact packing within each class.

The useful measured quantity is the size of the gain under each workload. The ordering follows from the policy design. It does not imply superiority over other Progent policies, unequal optimally chosen allocations, a global optimizer or streaming decisions. This experiment omits waiting time, priorities and deadlines.

## Scope and reproduction

We first ran the original eight policies from [the frozen implementation](https://github.com/Rameshwor34/AgentShield/commit/daccd56371aac85bedbcecd439d85df961ffd7cd) on seeds 87000–87099. The same 100 seeds recur in all six profiles. The generator's per-agent proposal probability during the burst is 0.01, 0.05 or 0.09. The matching workload produced 4,791, 14,646 and 24,508 proposals respectively. The two assignments use the same traces within each rate. These are repeated measurements on 100 seeds, not 600 independent seeds.

We added both Γ=2 batch arms after seeing the secondary results. Their comparison is exploratory. The eight earlier policies retained their estimates and breach counts. The stored report includes paired differences, win and tie counts, the hash of each ordered list of trace digests, and results for all ten policies. The isolated runner checks every proposal for equality across policies.

```sh
python scripts/external_bench.py --demand
```

After the first build, add `--offline` to reuse the cached image and verified public sources. The experiment uses the [same upstream inputs and grouped simulation](EXTERNAL.md) as the earlier study.

## Using the planner

```python
from agentshield import Charge, RobustLedger
from agentshield.plans import balanced_batch

offers = [Charge("cost", n, 3*n, k) for n, k in [(7, "a"), (5, "a"), (5, "b")]]
chosen = balanced_batch(offers, 25, gamma=2)
ledger = RobustLedger("batch", {"cost": 25}, gamma=2)
hold = ledger.reserve(offers[i] for i in chosen)
ledger.commit(hold)
```

The example records exposure in memory. It performs no external operations. The planner returns indices for independent jobs. It requires positive, proportional prices in one dimension, at most 1,024 jobs and a bounded bitset size. Set `gamma=None` for all groups. The default remains one. Always recheck against current live budgets and all other controls. For dependent steps use a fixed funded plan instead of selecting a subset.
