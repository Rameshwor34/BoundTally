# BoundTally enterprise preview 0.6.0a4

The controller keeps one authoritative set of budgets per organization. Use the synthetic demo to inspect a policy, answer a review, investigate an uncertain outcome or verify a report. This is an engineering preview. Do not attach live payment credentials or confidential files.

## Start a private workspace

Use Python 3.11 or later with a running Docker engine. From the source root run the following in a dedicated virtual environment.

```sh
python -m pip install -e ".[dev,enterprise]"
python scripts/enterprise_demo.py
```

Open [the local console](http://127.0.0.1:8789/) and paste the value for `Northstar/viewer` from `.boundtally/demo/credentials.json`. Sign out to switch roles. Never paste a console token into the [public browser lab](https://rameshwor34.github.io/BoundTally/). The public site has no connection to the controller.

The demonstration creates a named PostgreSQL 17 container bound to a random loopback port and two synthetic organizations. The private directory holds both database credentials and demo tokens. Keep it outside source archives and backups of public content. Protect it with a user-only filesystem ACL. The demo reuses its database on the next launch. A deliberately unsettled allocation stays reserved after expiry. Use Ctrl+C to stop the foreground service. Run `python scripts/enterprise_demo.py --stop` to stop the demo database without deleting it.

| Credential suffix | What to try |
|---|---|
| viewer | Open the budgets, select a recent operation and inspect the journal. Refresh to fetch current balances. |
| reviewer | Compare clear and wrong projections for existing charges, enter a case reference and answer once. The pending operation must be submitted again. |
| reconciler | Resolve the simulated unknown payment only after checking a final independent outcome. Releasing a charge requires proof that late execution is impossible. |
| auditor | Download a pseudonymous report. Save its export head independently before sharing the file. |
| admin | Pause new admissions immediately. Preview a catalog change, new limit or resume request and submit it for approval. |
| admin-west | On a fresh demo, inspect a separate administrator’s proposal and approve or decline it. Either administrator may propose. |
| gateway or gateway-west | Machine credentials for trusted hosts. They may allocate, execute and settle. Never expose these to an agent. |

The `submitter` machine role can request online execution with no power to allocate or settle. The console rejects machine credentials. Roles are separate. The demo bundles tokens on one trusted user's machine for convenience. Real operators should receive only their own credential.

### Policy changes and upgrades

[Two-administrator approval](GOVERNANCE.md) applies to all non-synthetic API configurations and fresh demos. Plan for two distinct active administrators in each organization. Verify the independence of the people receiving those accounts. A legacy synthetic access file without `dual_control` retains its prior workflow. To opt in, add a separate administrator membership with its own securely generated credential, set `dual_control` to true and reload through the normal protected configuration procedure. Keep existing tokens private. Duplicate actor names that differ only by letter case are rejected within an organization.

## Decision and accounting rules

1. An authenticated membership provides the organization, actor and role. The client may provide only an operation ID, policy revision and typed intent. A payment includes its exact minor-unit amount. A file uses a cataloged recipient and record count. A document reference must identify an immutable version at the adapter. The catalog owner must bind physical files and invoice facts to that revision.
2. Set `actors` to an explicit list of authorized identities on each sensitive catalog record. An empty list denies all. A missing or null list permits any authorized executor within the organization. Optional `starts` and exclusive `ends` times use Unix seconds. The whole offline lifetime must fit inside the window.
3. Online backing uses exact, valid, version-matched evidence. Distinct owners are counted case-insensitively. A high-value payment needs two owners. An owner name is a trusted upstream assertion. Independence and authenticity cannot be inferred from spelling.
4. The controller serializes changes to each organization with a row lock. A policy can set the lifetime operation quota, daily budgets, 24-hour open share, 30-day open cap, uncertainty budget γ and review tolerance ρ. Payments use integer cents. Record counts are separate. The demo displays USD. A charge contributes its rounded-up nominal cost plus its share of the grouped risk allowance. Open work consumes the overall and both open limits. Review and quota settings are organization-wide.
5. A review can be requested after eligibility checks. Replacing rules clears pending questions and prior discounts while retaining findings of known error. A preview covers charges already on the ledger. A change to the journal sequence or displayed balances invalidates submission. A finding can reveal an overage. Previously executed effects cannot be recalled.
6. The authority commits the operation and journal entry before external execution, then records a confirmed or unknown outcome in a second transaction. A timeout, gateway interruption or provider error retains the charge. Unknown and dispatching charges remain active across window boundaries. A stalled dispatch becomes eligible for manual investigation after five minutes. Elapsed time alone never justifies releasing it.
7. A retry from the original actor with the same operation and intent returns existing status. A conflicting operation or duplicate active business reference is rejected. Reusing an operation key after release returns its terminal status. A genuinely new attempt after proven non-execution needs a new operation key. The adapter must independently deduplicate operation and business reference within its organization.

## Offline operation

A cached balance is insufficient. Only specifically approved intents marked `offline = true` can be reserved. The controller charges the entire ceiling to the open and overall limits in one transaction and creates a non-transferable grant. The gateway never buys more rights while disconnected.

The following example is for a trusted host. Supply typed `Request` objects, a unique path for this batch, an authenticated gateway connection and a trusted local callback. The callback must synchronously confirm a committed effect by returning the boolean `True`. Any other outcome is treated as uncertain.

```python
from boundtally.enterprise.edge import Edge, Remote

def use_reserved(url, token, path, approved_requests, request, dispatch):
    remote = Remote(url, token)
    try:
        edge = remote.reserve(path, approved_requests)
        status = edge.execute(request, dispatch)
        receipt = remote.sync(edge)
        return status, receipt
    finally:
        remote.close()

def recover_and_settle(remote, path):
    return remote.sync(Edge.recover(path))
```

- The local SQLite debit commits before dispatch. Each authorized request can run once. Local elapsed and wall clocks must agree within one second. Timing starts before allocation and includes a one-second margin. A lifetime of one second therefore permits no offline work. Expiry or timing uncertainty stops new debits.
- The short lifetime governs dispatch authorization. It cannot guarantee when a downstream effect finishes. A clock change, process fork, restart or differing ledger state must not reopen an allowance. Deferred entries are inert. They require fresh admission after reconnecting.
- Settlement seals the local grant first. Only the original trusted actor can submit the ordered outcomes. An identical retry returns the same receipt. On unclean recovery every unaccounted slot becomes unknown. Recover only after the original writer has stopped. A missing batch file or a lost allocation response can strand a reservation. Preserve it pending an independently verified recovery procedure.
- The security argument requires an honest single-writer gateway, exclusive storage, protected credentials, advancing clocks and an adapter enforcing idempotency. The protocol does not protect against a malicious gateway lying about unused slots, copied hosts, rollback of the entire device or forged provider responses. Suspension and identity revocation cannot recall previously allocated disconnected work. Size and monitor grants accordingly.

## Service interfaces

| Route | Purpose |
|---|---|
| GET /health | Process liveness only |
| GET /api/ready | Authenticated organization and database readiness, checkpoint consistency and pause status |
| GET /api/state | Organization snapshot, recent 30 events, latest 100 operations, open queues and process-local metrics |
| POST /api/execute | Submit a typed request with a durable operation ID |
| POST /api/execute/batch | [Admit 1–25 independent requests together](BATCH.md) and record individual outcomes |
| POST /api/allocate | Reserve an array of 1–100 requests atomically |
| POST /api/settle | Submit a grant ID and ordered outcomes |
| POST /api/review | Send question key, sequence, snapshot checkpoint, wrong boolean and evidence basis |
| POST /api/reconcile | Send an operation ID, occurred boolean and external reference |
| POST /api/policy/preview | Preview the impact on six balances without a write or dispatch |
| POST /api/policy/propose | Submit the reviewed rules or a resume request with a matching preview checkpoint. Expires in 15 minutes. |
| POST /api/policy/decision | Apply the stored proposal as a different administrator, decline it or withdraw it as proposer. |
| POST /api/policy | Emergency pause with the current revision and suspended set to true. Only single-admin simulations retain direct updates. |
| GET /api/export | Validate the journal and export a v2 charge snapshot |
| POST /mcp | Restricted JSON-RPC profile with tools/list and tools/call for submit_effect |

Use a fixed Content-Length, application/json and Authorization bearer header. JSON size is capped at 512 KiB. The per-organization concurrency ceiling is eight per process. For the restricted MCP profile, supply `Mcp-Method`, `Mcp-Name` for a call, `MCP-Protocol-Version: 2026-07-28` and matching `params._meta["io.modelcontextprotocol/protocolVersion"]`. This is a narrow profile without full MCP session negotiation. The separate local stdio and compatibility HTTP gateways have their own policies and storage. They cannot share an enterprise budget automatically.

```json
{
  "operation": "PAY-4323",
  "revision": 1,
  "intent": {"kind": "payment", "reference": "INV-4323", "recipient": "ACC-113", "amount": 430000}
}
```

The example is specific to the initial synthetic catalog. A fresh catalog uses its own references. Follow the `Request` and `Rules` schemas in [model.py](../src/boundtally/enterprise/model.py).

## Deployment boundaries

See [staging operations](OPERATIONS.md) for the non-root controller image, database pool, mounted secrets, credential rotation and independent recovery checks.

For a private staging system use a dedicated PostgreSQL database and a non-owner login named `shield_runtime` without superuser or BYPASSRLS privileges. A separate provisioning process calls `migrate(owner_dsn)` then `provision(owner_dsn, tenant, rules)` from [authority.py](../src/boundtally/enterprise/authority.py). Do not pass the owner DSN to the serving process. Set `BOUNDTALLY_DATABASE` to the runtime connection string and run `boundtally-hub --config PATH --origin https://console.example.org` behind a trusted TLS reverse proxy preserving the expected Host. Only the ingress should reach the loopback listener. Configure connection limits, request deadlines, logging redaction and tenant-level rate limits there.

The protected configuration file holds a members list with tenant, actor, role and one or more SHA-256 hashes of randomly generated high-entropy bearer credentials. Add an overlapping hash, deploy the replacement, then remove the old hash. Disable a membership or set an expiry in Unix seconds. Use atomic file replacement and owner-only permissions. A configured identity block may pin an RS256 public key, issuer and audience. A signed token must identify an enabled membership by subject and organization. Role comes from that membership. Key rotation and identity-provider availability are operational responsibilities.

Each real adapter configuration would require an organization-specific HTTPS URL and secret token. The server sends the typed request plus an Idempotency-Key and expects a 200 response with `confirmed=true` and the original operation. Use a version-aware, mutually trusted adapter with independent reconciliation. Simulated success is available only when both the global synthetic flag and the tenant's simulation flag are true.

Row-level security limits accidental cross-tenant reads in the application. The service sets a transaction-local tenant variable. A compromised service or anyone holding the database login can choose a different variable. Treat the runtime and database as trusted. PostgreSQL stores the catalog separately from the operational state, which still serializes writes per organization. The [local load study](CONTROLLER_BENCH.md) is a starting point. High-volume deployment still needs bounded retention, representative load tests, continuous backups and a live failover exercise. The journal is append-only to the runtime role. A database owner can change it. Store trusted checkpoints independently.

## Verification and release

```sh
python scripts/test_demo.py
python scripts/restore_drill.py
python scripts/reproduce.py
npm ci --prefix site
python scripts/site.py
node site/enterprise.cjs chrome
python -m pip install build
python -m build --outdir dist/release
python scripts/package_release.py
python scripts/verify_release.py --enterprise
```

The integration helper creates and drops only a randomly named test database inside the local demo container. The browser check expects a freshly seeded demo on port 8789 with the example queues still pending. The lab check uses `node site/smoke.cjs chrome` against a local server on port 8124. `build-inputs.json` records release source hashes, the installed Python environment and npm lockfile integrity entries. This inventory does not capture the isolated build subprocess or attest to a trusted builder. SHA256SUMS is unsigned.

A v2 export uses pseudonyms but retains times, amounts and group linkage. Treat it as sensitive. The export head authenticates a specific snapshot only if obtained via an independent trusted channel. Use `boundtally verify report.json --head DIGEST` on a trusted machine. Do not upload confidential reports to a hosted deployment. The verifier recomputes the windows and grouped arithmetic. It cannot independently establish true prices, identity, completeness or provider execution.

The PostgreSQL integration tests stop a real loopback HTTP service, execute only reserved work during the outage and retry settlement after a restart. With both local servers running, `node site/roundtrip.cjs` exports a synthetic report from the auditor console, interrupts the lab engine download, then checks the retried report against its independent head. It connects only to loopback services.

Each new journal event includes a digest of the resulting organization state, excluding the event's own hash. Reads check that digest before returning balances or allowing new work. Older demo snapshots acquire their first such commitment on the next write. Comparing a recent head stored outside the database is still essential to detect rolling back the journal and state together.

Read the [implementation checklist](IMPROVEMENTS.md), [research map](RESEARCH.md), [holdout](VALIDATION.md) and [mathematical assumptions](THEORY.md) before assessing deployment. Independent security and domain review, external identity and adapter tests, operational failover testing and a separate production approval are outstanding.
