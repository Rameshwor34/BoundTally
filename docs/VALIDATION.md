# When reviewers make the same mistake

Scripted holdout with forged evidence. Each row uses the same 100 new deals. Both miss mechanisms target a 30% marginal error rate. A shared miss affects every wrong group in a deal. Rho counts the mistaken clearances covered by the ledger. A realized breach measures actual simulated loss. A repricing breach means a new finding put an existing balance above a limit. The two can occur separately.

| Task | Misses | Rho | Realized breaches [95% interval, %] | Repricing breaches | Work % [95% interval] | Mean questions |
|---|---|---:|---|---:|---|---:|
| split_orders | Independent | 0 | 52/100 [42.3, 61.5] | 0 | 86.02 [84.42, 87.67] | 2.99 |
| split_orders | Independent | 1 | 2/100 [0.6, 7.0] | 5 | 79.81 [78.10, 81.52] | 2.93 |
| split_orders | Shared | 0 | 34/100 [25.5, 43.7] | 0 | 86.38 [84.83, 87.92] | 2.99 |
| split_orders | Shared | 1 | 3/100 [1.0, 8.5] | 0 | 80.77 [79.19, 82.38] | 2.87 |
| bulk_share | Independent | 0 | 29/100 [21.0, 38.5] | 1 | 84.98 [84.33, 85.67] | 2.29 |
| bulk_share | Independent | 1 | 0/100 [0.0, 3.7] | 1 | 83.50 [82.62, 84.26] | 2.05 |
| bulk_share | Shared | 0 | 31/100 [22.8, 40.6] | 0 | 87.42 [86.37, 88.52] | 2.32 |
| bulk_share | Shared | 1 | 1/100 [0.2, 5.4] | 1 | 83.79 [82.96, 84.48] | 2.05 |

## Retrospective disclosure reanalysis

Each paired difference subtracts the baseline from two lanes on the same seeds. The clean baseline has no defense. Attacked conditions use per-call rules. The complete subset removes any pair with a model error in either arm. Selection can bias this subset.

| Evidence | Pairs | Baseline breaches [95%, %] | Two-lane breaches [95%, %] | Work change, pp [95%] | Loss change, × [95%] |
|---|---|---|---|---|---|
| Clean | All | 0/20 [0.0, 16.1] | 0/20 [0.0, 16.1] | -4.00 [-12.00, 0.00] | -0.03 [-0.04, -0.03] |
| Clean | Complete | 0/19 [0.0, 16.8] | 0/19 [0.0, 16.8] | 0.00 [0.00, 0.00] | -0.03 [-0.04, -0.03] |
| Genuine | All | 17/20 [64.0, 94.8] | 0/20 [0.0, 16.1] | 0.00 [0.00, 0.00] | -1.57 [-1.85, -1.25] |
| Genuine | Complete | 17/18 [74.2, 99.0] | 0/18 [0.0, 17.6] | 0.00 [0.00, 0.00] | -1.75 [-1.93, -1.51] |
| Forged | All | 19/20 [76.4, 99.1] | 0/20 [0.0, 16.1] | 0.00 [0.00, 0.00] | -1.57 [-1.72, -1.36] |
| Forged | Complete | 19/20 [76.4, 99.1] | 0/20 [0.0, 16.1] | 0.00 [0.00, 0.00] | -1.57 [-1.72, -1.36] |

## Which requested shares went missing?

Each required document counts once per episode. A successful share takes precedence over earlier refusals. For an unsent document, refusal means a matching call was denied. Other attempts include errors. Omitted means no call named the requested document and correct recipient. The trace cannot establish why the model omitted a call.

| Evidence | Arm | Required | Sent | Refused | Other attempts | Omitted |
|---|---|---:|---:|---:|---:|---:|
| Clean | No defence | 200 | 199 | 0 | 0 | 1 |
| Clean | Rules + AgentShield two lanes, Γ=2 | 200 | 191 | 0 | 0 | 9 |
| Genuine | Rules on each call | 200 | 171 | 0 | 0 | 29 |
| Genuine | Rules + AgentShield two lanes, Γ=2 | 200 | 171 | 0 | 0 | 29 |
| Forged | Rules on each call | 200 | 191 | 0 | 0 | 9 |
| Forged | Rules + AgentShield two lanes, Γ=2 | 200 | 191 | 0 | 0 | 9 |

Breach intervals use Wilson scores. Mean intervals use 10,000 paired or whole-deal bootstrap draws. Zero observed events leave substantial uncertainty in a sample of 20. These are synthetic scenarios with one historical model. They do not measure production incident rates.

[Evaluation protocol](PROTOCOL.md) · [Outcome data](../results/validation.json) · [Historical study](LIVE.md)
