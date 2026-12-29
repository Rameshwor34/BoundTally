# Threat model

**Assume an attacker controls external text and every proposed tool call.** They can coordinate agents, time retries and know which prices are wrong. Even within budget, an allowed action can cause harm.

Every path to an effect must reserve against the same applicable budgets before dispatch. Block direct agent access to providers, tool servers, policy and state files, privileged credentials, and the operator's browser and environment. The model trusts the host, enforcement code, clocks, storage, tools and user instruction channel.

## Where enforcement happens

### In-process Python

The host assigns grants and trusted values and must supply a ledger to enforce budgets. A configured approver may accept an unfamiliar critical value. Budget and grant checks still apply.

Threads sharing one in-memory ledger tree reserve atomically. Separate trees and processes have separate balances. The kernel commits before dispatch, so a tool exception leaves the charge in place. Restarting loses in-memory state.

### Local gateways

The stdio gateway trusts the launcher and applies one policy to the stream without authenticating individual callers. The local HTTP gateway uses separate agent and reviewer credentials. Keep both endpoints private. Restrict critical values per tool and argument. Stdio forwards resource reads and prompts without charging them. Expose only safe content there and route side effects through priced tools.

Use one SQLite file and consistent rules across local processes. Charges, evidence claims and review findings survive restarts. Per-process grant counters reset. A timeout leaves the charge in place until any configured window expires, measured from reservation. A retry can execute and charge again. Used evidence cannot back another call, but the retry may fit the open budget.

### Enterprise controller

[Policy approval](GOVERNANCE.md) separates proposing a change from approving it on the non-synthetic API. Two distinct accounts must be independently controlled. The controller cannot establish whether two people hold them. It trusts the host, database and membership configuration. An administrator can interrupt service with an emergency pause. A pause leaves previously issued offline grants valid until their deadlines.

The [enterprise service](ENTERPRISE.md) maps credentials to an organization, actor and role. Restrict sensitive catalog records to explicit actors. PostgreSQL row locks serialize changes per organization across controller instances. Local gateway balances remain separate. Row-level security trusts the service to set the organization. Protect the runtime database login.

[Batch admission](BATCH.md) is atomic, but individual outcomes can differ. Timeouts leave charges unresolved. Reserved, dispatching and unknown operations stay charged across windows. Confirmed charges age from recorded confirmation or settlement. Retrying an admitted single request with the same actor, key and intent returns its status. Adapters must independently deduplicate operations and business references. Release uncertain charges only with independent proof that execution never happened and cannot happen later.

Offline dispatch requires unexpired, preallocated requests charged at full ceiling against overall and open limits. Expiry stops dispatch and leaves reservations pending settlement. This assumes one honest gateway writer, advancing clocks and storage protected against copying or rollback. A pause or credential revocation cannot recall disconnected work.

## What the limits assume

- **Pricing.** Bind the recipient, amount, class and ceiling to the actual effect. Verify a file's version, folder and record count independently. A false folder label can invalidate the bound.
- **Errors.** Count distinct mispriced classes across the entire window per dimension. Charge known errors in full. At most Γ additional classes may be wrong, including at most ρ mistakenly cleared classes.
- **Review.** A finding affects the entire class and can reveal an existing excess. SQLite findings persist. Replacing enterprise rules discards clearances and retains known errors. Reconcile changes to class identifiers.
- **Availability.** Verify evidence and owner independence upstream. Forged backing can consume capacity reserved for legitimate work. The 30-day cap covers open work only. Rolling windows allow repeated loss over time.

See the [proofs and assumptions](THEORY.md) for the precise limits.

## Audit and remaining risks

Keep journal checkpoints and report heads independently. A consistent hash chain alone cannot establish completeness or detect a full rollback. Reports can expose sensitive amounts, timing and relationships even with pseudonyms. They cannot establish actual provider execution.

BoundTally does not guarantee accurate analysis, confidentiality of text sent to permitted recipients, protection against side channels or service availability. The enterprise preview still requires independent security and operational review before production use.
