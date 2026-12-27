# Submitting a batch

Use this path for independent operations that can be reviewed as a group. A single controller transaction reserves the entire group before any adapter call. The adapter can still produce different outcomes for individual items. A real payment provider must enforce its own durable idempotency and settlement rules.

## Request

Authenticated gateway and submitter roles can POST a JSON array of 1 to 25 requests to `/api/execute/batch`. Use unique operation keys, the active revision and exact catalog intents. The example is synthetic and assumes the matching two catalog records have already been approved.

```json
[
  {"operation":"job1","revision":1,"intent":{"kind":"payment","reference":"inv1","recipient":"payee1","amount":50}},
  {"operation":"job2","revision":1,"intent":{"kind":"payment","reference":"inv2","recipient":"payee2","amount":50}}
]
```

A successful response has a batch ID, a boolean `replayed` and a `statuses` map keyed by operation. Check every status before recording success. The controller applies individual checks, business-reference uniqueness, actor scopes, policy revision and cumulative caps under the tenant lock. If any item fails, no item is dispatched or newly charged. A request requiring human review stops the entire group. A held batch returns an empty statuses map and a one-based `review_at` item position. The controller discards tentative charges but retains the pending group question for a reviewer. Two requests can cross a group threshold together even when either would fit alone. Review the combined proposal and retry the original array after the reviewer records a finding. Admission runs again and can still be refused. A hold reserves neither the operation keys nor the budget. Never use a live submission to test eligibility.

## Adapter contract

Batch dispatch is opt-in. Configure a dedicated HTTPS `batch_url` with a distinct path on the existing adapter's host and port. The synthetic demo supports batches locally. In live configuration a missing endpoint fails closed. A batch is never automatically split into sequential HTTP calls.

The adapter receives the complete ordered list under `requests` and the controller-generated identifier under `batch`. The same identifier is sent in the Idempotency-Key header. It depends on tenant, actor and the full ordered requests. Durably deduplicate the batch, each operation and its business reference across both adapter paths. Authenticate the controller, keep credentials outside the repository, and restrict the destination to trusted infrastructure.

The adapter must echo `batch` and return a `confirmed` object mapping **every** operation to a JSON boolean. A true value confirms the effect. False means the outcome is unknown. The controller keeps that charge pending independent reconciliation. If the response is incomplete, malformed, late or lost, the whole unconfirmed group remains charged. Dispatch and resulting status updates use separate transactions to avoid holding database locks over network I/O.

## Retries and recovery

- Retry the same ordered array with the same authenticated actor. A completed or in-progress group returns the existing statuses. It never triggers another adapter invocation. A partial overlap, reordered array or changed item conflicts.
- A crash after reservation can leave operations marked dispatching. A retry will not repair a missing external call. Reconcile only after the waiting period and authoritative provider confirmation. Never release a charge if late execution remains possible.
- An accepted group consumes two normal journal events, one for admission and one for outcomes. Denials, retries and reconciliation add their own entries. Exported reports still contain a charge per operation. The controller limits concurrent requests per organization. The ingress operator should separately limit operations per unit time.
- Loss bounds require correct price ceilings, full mediation and a trusted adapter. Use single requests for dependent steps, very short execution windows or a provider that cannot accept the whole group in one request.

The design uses [PostgreSQL transactions](https://www.postgresql.org/docs/current/tutorial-transactions.html) for admission and follows the distinction between request identity and repeated side effects discussed in [Making retries safe with idempotent APIs](https://aws.amazon.com/builders-library/making-retries-safe-with-idempotent-APIs/). The [local benchmark](MEASUREMENTS.md) measures the controller with an immediate synthetic adapter.
