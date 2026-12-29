# Evaluating BoundTally for a team

BoundTally is an MIT-licensed enterprise preview. A useful first pilot is a synthetic version of one preapproved invoice workflow, operated behind a single tool boundary. Assign a service owner, security reviewer and risk owner. No customer data, live settlement or production network access is needed.

[Create a local pilot brief](https://rameshwor34.github.io/BoundTally/#pilot) and attach it to an internal review. The planner rounds offline allocations down to whole units. It does not issue real grants or set access policy.

## Decide what success means before running

| Decision | Record before testing | Evidence for review |
|---|---|---|
| Scope | Permitted tools, recipients, owners, identity boundaries and maximum possible costs | A synthetic catalog with separate payment and file limits |
| Safety | Maximum loss per window, number of mispriced groups and maximum unverified share | Accepted amounts, rejected requests, review outcomes and worst exposure per window |
| Utility | Minimum completion on clean tasks, acceptable review volume and tail latency | Matched workload with the same inputs, order, operators and concurrency |
| Availability | Time offline, preallocated share and reconciliation owner | Confirm that only matching outstanding grants work, then settle exactly once |
| Operations | Recovery target, retention period and external checkpoint owner | Restore rehearsal, separately retained journal head and verified report |

Use the same synthetic workload first without effects, then against a disposable test adapter. Reject a rollout if unmediated tool access remains possible, the monitor admits out-of-scope work, a grant is reused, tenant isolation fails or a recovery checkpoint cannot be verified. An approved test budget is a loss ceiling under the [execution assumptions](THREAT_MODEL.md). It says nothing about how frequently incidents occur.

## Reviewing a policy change

1. In a fresh [synthetic console](ENTERPRISE.md), sign in as the first administrator, edit one limit under **Policy** and select **Preview impact**. Check the effective values, all six projected balances, catalog changes and reviews that would reset.
2. Submit the change. Confirm that the proposing account cannot approve it and that the active policy has not changed.
3. Sign in separately as the other administrator. Compare the proposal with the approved change request. In the disposable environment, change exposure while the review is open and verify a stale approval is refused. Withdraw or decline and resubmit with the new impact.
4. Approve the new proposal from the second account and verify the revision and journal. Pause admissions immediately, then ask a different administrator to approve resumption. Confirm that previously issued offline grants still count against the budget.

The [policy approval guide](GOVERNANCE.md) describes the API, expiry and account requirements. Older single-administrator simulations retain their previous behavior until configured for dual control.

## Evidence package

- [Install the preview](../README.md#install-the-preview) and run the conformance checks in a fresh environment. Review proposed policies against a trusted baseline. Restrict SARIF files and logs to authorized reviewers.
- Use [integration examples](INTEGRATIONS.md) to bind exact one-time actions. Do not pass the agent an unwrapped route to the same tools.
- Review the [banking controls](BANKING.md), [limitations](COMPARISONS.md) and [load study](CONTROLLER_BENCH.md). Measure the intended workload independently, including the cost of refusals.
- Rehearse [backup, recovery and operational controls](OPERATIONS.md) before considering live use. Review tenant isolation, actor authentication, key management, data processing obligations and support arrangements with the responsible teams.

There is no independent certification, support SLA or hosted service included. The [security policy](../SECURITY.md) identifies remaining review priorities. Before production use, obtain an independent assessment, validate pricing and evidence sources, and require a signed-off rollback plan.
