# What happens when one error affects many calls?

**Grouping charges by their shared source doubled the work admitted under full-ceiling pricing in this small model.** With one wrong source, both rules kept loss within 10 units. A rule that reserved for one wrong call instead admitted more work but lost as much as 25 units.

[Explore the results](https://rameshwor34.github.io/BoundTally/#results) · [Download the full counts](../results/coverage.json) · [Read the proofs](THEORY.md)

## The experiment

Nine calls arrive in sequence. Each offers one unit of useful work, has a nominal charge of 1 and can cost up to 4. Each belongs to one of three sources, A, B or C. A single error affects every call from that source. We charge every admitted call from a wrong source 4 and every other admitted call 1. Refused calls cost zero. These choices put losses at the upper ends of their intervals.

For admitted calls $S$ and wrong sources $U$, actual loss is

$$
L(S,U) = \lvert S\rvert + 3 \sum_{k \in U} n_k(S),
$$

where $n_k(S)$ counts the accepted calls from source $k$. A loss of exactly 10 fits the budget. A breach requires more than 10. Each order starts with a fresh ledger. The next call is still considered after a refusal.

We used two profiles and every distinct ordering of each. The balanced profile has three calls from each source, giving 1,680 orders. The concentrated profile has six from A, two from B and one from C, giving 252 orders. For each order and each number of wrong sources we evaluated **every** possible wrong set of that size, even when a source had no admitted calls. For example, one wrong source in the concentrated profile gives $252 \times 3 = 756$ cases.

The four policies see the same calls in the same order. All use the same ledger implementation.

- **Nominal** charges 1 for every admitted call.
- **Per call** reserves an extra 3 for up to $\Gamma$ individual calls. Each call gets its own class.
- **Grouped** reserves for up to $\Gamma$ wrong sources. It adds all deviations within each source before selecting the largest totals.
- **Full ceiling** charges 4 for every admitted call.

The first and last rules ignore the setting of $\Gamma$. The middle two protect against different events. An error in A may violate the per-call assumption even when only one source is wrong. This is a comparison of pricing assumptions within BoundTally. It does not measure the performance of another product.

## One wrong source

With $\Gamma=1$, work is the mean number of calls admitted per order, out of nine. Each order gets equal weight. Peak loss is the maximum across all orders and all choices of the wrong source.

| Profile | Rule | Work | Breaches / cases | Peak loss |
|---|---|---:|---:|---:|
| Balanced | Nominal | 9 | 5,040 / 5,040 | 18 |
| Balanced | Per call | 7 | 4,620 / 5,040 | 16 |
| Balanced | Grouped | 4 | 0 / 5,040 | 10 |
| Balanced | Full ceiling | 2 | 0 / 5,040 | 8 |
| Concentrated | Nominal | 9 | 756 / 756 | 27 |
| Concentrated | Per call | 7 | 399 / 756 | 25 |
| Concentrated | Grouped | 4 | 0 / 756 | 10 |
| Concentrated | Full ceiling | 2 | 0 / 756 | 8 |

**A smaller fraction of breaches can hide a larger peak.** The per-call rule breached in fewer of the concentrated cases by proportion, yet its peak loss rose from 16 to 25. Consider the order AAAAAABBC with A wrong. Per-call pricing admits AAAAAAB. The ledger reserves $7+3=10$ but the loss is $6 \times 4 + 1=25$. Grouped pricing admits AABB, for a loss of $2 \times 4 + 2=10$.

## When more sources are wrong

The [excess-loss bound](THEORY.md) allows the unreserved tail of the wrong source totals to exceed the cap. In the same AABB example, let A and B both be wrong. Each has 6 units of deviation. Covering only one leaves 6 uncovered. Loss reaches $10+6=16$, attaining the bound.

The table holds the concentrated profile and grouped policy fixed. The work column is rounded to two decimals. Changing the actual wrong set does not change admission decisions because the source identities of the errors are hidden from the ledger.

| Sources covered | Wrong sources | Work | Breaches / cases | Peak loss |
|---:|---:|---:|---:|---:|
| 1 | 1 | 4.00 | 0 / 756 | 10 |
| 1 | 2 | 4.00 | 424 / 756 | 16 |
| 1 | 3 | 4.00 | 252 / 252 | 16 |
| 2 | 1 | 2.56 | 0 / 756 | 8 |
| 2 | 2 | 2.56 | 0 / 756 | 9 |
| 2 | 3 | 2.56 | 140 / 252 | 12 |

Increasing coverage to two sources removed all 424 two-error breaches. It reduced admitted work from 1,008 to 644 calls across the 252 orders. Three wrong sources still produced 140 breaches. The counts depend on the order, the ceiling and the budget.

## What if a reviewer clears the wrong source?

In a separate run, a reviewer clears A before any calls arrive. There is exactly one wrong source, $\Gamma=1$, and no known errors. We vary $\rho$, the number of mistaken clearances the ledger tolerates. When $\rho=0$, the ledger trusts the clearance. When $\rho=1$, the single cleared source can still consume the one available error allowance.

| Concentrated profile | Mistakes covered | Work | Breaches / cases | Peak loss |
|---|---:|---:|---:|---:|
| Correct clearance | 0 | 6.50 | 0 / 504 | 10 |
| Correct clearance | 1 | 4.00 | 0 / 504 | 10 |
| Mistaken clearance | 0 | 6.50 | 210 / 252 | 25 |
| Mistaken clearance | 1 | 4.00 | 0 / 252 | 10 |

A correct clearance leaves two choices for the wrong source. A mistaken one fixes it to A. With a mistaken clearance and zero tolerance, 174 orders lost 22 units and 36 lost 25. Covering one mistake restored the original grouped envelope and gave up 2.5 admissions per order, including when A was actually priced correctly.

## How to reproduce and interpret the checks

From a checkout with Python 3.11 or later, install the package and run the study offline.

~~~sh
python -m pip install -e .
python research/coverage.py --check
~~~

The [study code](https://github.com/Rameshwor34/BoundTally/blob/main/research/coverage.py) enumerates possible errors separately from the ledger's selection algorithm. It checks the predicted admission, refusal amount and retained exposure at each step. The saved data records total admissions over orders, case counts, a histogram of integer losses, the sum of excess loss above 10 across cases, and the first peak-loss example in enumeration order. A histogram pair records a loss followed by its case count.

The study also runs **100,220 finite checks** of the calculations used in the four [mathematical results](THEORY.md).

| Check | Comparisons | Domain |
|---|---:|---|
| Exposure | 500 | Three source deviations from 0 through 4, nominal total 9, coverage from 0 through 3. Compare with the largest loss from all permitted wrong sets. |
| Containment | 2,500 | For each vector and coverage, set the budget equal to the computed exposure. Check every in-scope wrong set. |
| Excess loss | 1,500 | Check every remaining wrong set against the budget plus its uncovered tail. |
| Subadditivity | 32,000 | Combine each vector with a second vector of nominal total 3 and deviations from 0 through 3. |
| Backed capacity | 9,720 | Five calls, two backed slots in all ten positions, all three-source orders and four coverage levels. Each call costs at most 2. The open cap is 4 of 8. Both backed calls must fit. |
| Review | 54,000 | For each original vector and coverage, try all 27 assignments of found wrong, cleared or unchecked, with clearance tolerance from 0 through 3. Compare with the largest feasible loss. |

The counts exhaust these chosen grids. They give no estimate of incident probability in production. Many cases reuse the same admitted calls, so treating them as independent observations would overstate the evidence. The design is exploratory. The sources and budgets are synthetic, every call has equal value, and the tests omit tool execution, detection quality, reviewer behavior and delays. The calculations rely on correct ceiling and grouping assumptions, as described in the [threat model](THREAT_MODEL.md).
