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

1. Start the [isolated console](ENTERPRISE.md). Sign in with the synthetic administrator role. Open **Policy** and change one limit in the local editor.
2. Select **Preview impact**. Review the six daily and monthly balances, catalog changes, pending review resets and any negative headroom. Previewing reads one database snapshot without calling a tool, modifying policy or appending a journal event.
3. Edit the draft again and verify that the old preview disappears. With another operator, make an authorized test change and confirm a stale publish is refused. Refresh and preview again.
4. Obtain internal approval before publishing. In a disposable exercise, check the committed balances against the preview. A reduced budget can leave existing obligations over the new cap. It cannot recall a previously issued offline grant.

For integrations, POST the same revision and proposed rules to `/api/policy/preview` with an administrator identity. Pass the returned `checkpoint` with the reviewed proposal to `/api/policy`. The controller recalculates under the tenant lock and rejects a mismatch. The checkpoint binds the reviewed balances, rule digest, journal state, tenant and actor. It provides freshness, not a second approval. The console uses it for rule publication. Direct administrator updates can still omit it for compatibility. Pause and resume are separate actions.

## Evidence package

- [Install the preview](../README.md#install-the-preview) and run the conformance checks in a fresh environment. Review proposed policies against a trusted baseline. Restrict SARIF files and logs to authorized reviewers.
- Use [integration examples](INTEGRATIONS.md) to bind exact one-time actions. Do not pass the agent an unwrapped route to the same tools.
- Review the [banking controls](BANKING.md), [limitations](COMPARISONS.md) and [load study](CONTROLLER_BENCH.md). Measure the intended workload independently, including the cost of refusals.
- Rehearse [backup, recovery and operational controls](OPERATIONS.md) before considering live use. Review tenant isolation, actor authentication, key management, data processing obligations and support arrangements with the responsible teams.

There is no independent certification, support SLA or hosted service included. The [security policy](../SECURITY.md) identifies remaining review priorities. Before production use, obtain an independent assessment, validate pricing and evidence sources, and require a signed-off rollback plan.
