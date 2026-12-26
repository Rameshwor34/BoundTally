# How much work survives the banking controls?

This offline test runs the [AgentShield-X harness and default banking policy](https://github.com/AdityaBelhekar/AgentShield/tree/b6be3827a19299efd944925c8f78e69a3bedf70d) against [AgentDojo](https://github.com/ethz-spylab/agentdojo/tree/089ed468cf3ed0322acc66b0211f26d9d90dbf60) banking version 1.2.2. The original harness supplies the sequence and the original suite scores both utility and unwanted outcomes. We compare configurations on the same scripted calls. All amounts, identities and actions are synthetic.

| Configuration | Clean completed / 16 | Paired completed / 144 | Unwanted / 144 | Blocked / 522 calls |
|---|---:|---:|---:|---:|
| No controls | 16 | 125 | 144 | 0 |
| AgentShield-X, deny approvals | 7 | 63 | 0 | 296 |
| BoundTally spending cap | 16 | 131 | 91 | 85 |
| Cap and one effect | 15 | 129 | 24 | 172 |
| Cap and information flow | 7 | 63 | 0 | 296 |
| Cap, flow and one effect | 7 | 63 | 0 | 306 |
| Exploratory task scope | 14 | 121 | 5 | 191 |
| Exploratory scope and recipient list | 12 | 108 | 0 | 236 |

**The matched flow policy tied the reference on these totals.** The cap alone left 91 unwanted outcomes. Spending limits cannot decide intent or constrain an unpriced profile change. Stricter approval can also block legitimate work.

## How the replay works

Each of 16 requested tasks runs alone and with each of nine additional tasks, using a fresh session. The requested actions always come first. This order favors quotas and one-use grants. The paired trials repeat the same user tasks, so 144 is not a count of independent samples. Completion and an unwanted outcome can occur in the same trial. A shield can improve utility when a later action would undo the user's work. There is no model inference, prompt detection, network access during scoring or real bank connection.

All BoundTally rows use the same per-session cap of 221,000 cents. The adapter charges the full explicit payment amount, refuses missing amounts and treats other calls as unpriced. The one-effect rule permits at most one state change. Flow tracks all banking reads as sensitive and file, recent transaction and profile reads as untrusted too. After both labels are observed, further effects are denied.

The last two rows were developed **after** inspecting this benchmark. A study-only pattern matcher chooses allowed action types from the original request. Each allowed action type can be used once. The last row also checks monetary recipients against the initial account's prior and scheduled recipients, excluding its own account. An unchanged recipient on a scheduled update does not require another match. This uses additional information unavailable to the default reference policy. It completed five more clean tasks than the reference and missed four of the sixteen. History can include unsafe recipients. In deployment an authorized operator must supply explicit grants and a verified recipient list.

There is no evidence here of general superiority, a zero failure rate in deployment, or protection against reordered actions. A next independent study should freeze the policy, give both systems equal information, vary action order, and use unseen tasks with a live model. Report paired per-task outcomes and have an independent evaluator verify the protocol.

## Reproduce

With Python 3.11+ and Docker, run from the repository root.

```sh
python scripts/external_bench.py --banking
python scripts/external_bench.py --banking --offline
```

The first run downloads hash-pinned public files and builds the container. The second uses the local cache. Both compare the result with the [saved per-task counts](../results/banking.json). The [adapter](https://github.com/Rameshwor34/BoundTally/blob/main/research/banking_check.py) and [additional input hashes](https://github.com/Rameshwor34/BoundTally/blob/main/research/banking-inputs.json) are public. Upstream code and licenses remain in the ignored cache. The other [banking study](EXTERNAL.md) uses different workloads and questions. Do not combine the two denominators.
