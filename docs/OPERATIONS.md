# Operating the enterprise preview

BoundTally 0.6.0a4 is a staging build. Its deployment tests use synthetic providers. Do not route live payments to this image. A real rollout still needs independent security and domain review, end-to-end adapter tests, a capacity plan, backup infrastructure and a tested identity provider.

## Upgrade policy writers together

Version 0.6.0a4 requires [a second administrator](GOVERNANCE.md) for rule publication and resuming admissions in non-synthetic deployments. Inventory every API client and controller replica. Confirm that administrator accounts are independently controlled and active. Check for case-only actor name collisions. Migrate policy clients to preview, propose and decide before allowing writes. A single administrator can still pause immediately.

Drain old writers before switching over. Earlier builds lack this approval check. Pending proposals are stored in the existing organization state, including the proposed catalog. Restrict access to backups as carefully as to the database. Before restoring an older build, clear pending decisions under the current version and establish change controls outside that build.

## Provision and upgrade a database

Run these commands on an operator machine with the enterprise package installed. Create a dedicated database and a restricted login named `shield_runtime` first. The database owner and runtime login must be separate. The owner file contains only the provisioning connection string. Keep it outside the application container and the source tree.

```sh
boundtally-db check examples/finance/enterprise-policy.json
boundtally-db migrate --owner-file "$OWNER_FILE"
boundtally-db provision --owner-file "$OWNER_FILE" --tenant Training examples/finance/enterprise-policy.json
```

The example authorizes the actor `staging-gateway` on two synthetic records. Create the corresponding membership separately. The check command requires no database and the provision command refuses to replace an existing organization. Use revision-checked policy updates for later changes.

Before upgrading an existing installation, stop writers, retain an external checkpoint and back up the database as described below. Run the migration and verify the checkpoint with the new code before admitting traffic. The migration adds a nullable policy column. Existing policy data stays inline until the next mutation. Both layouts produce the same logical state and verification digest. New rows use the separate column. Once any writer has moved a policy, older controllers that require inline rules cannot read the updated rows. Never combine versions across a rolling upgrade. For rollback, reconcile all subsequent effects before restoring the old backup or performing a coordinated data conversion.

## Build and verify the service

Use a dedicated PostgreSQL database provisioned as described in the [enterprise guide](ENTERPRISE.md#deployment-boundaries). Install the package with the enterprise extra. The runtime login must have the restricted permissions assigned by the migration. Store its DSN in a secret file. Do not use the owner login in the application.

The deployment target is Linux amd64. The [controller Dockerfile](../deploy/Dockerfile) pins a Python image by digest and installs the exact wheels in [controller-lock.txt](../deploy/controller-lock.txt) with hash checks. The deployment uses UID and GID 65534, a read-only root, no Linux capabilities, a small temporary filesystem and a loopback port. Its build context allows only controller sources, UI, schema, probe and dependency lock. The legacy root Compose file serves a separate synthetic finance example.

```sh
docker build --platform linux/amd64 -f deploy/Dockerfile -t boundtally-controller:0.6.0a4 .
python scripts/controller_test.py
```

The test starts isolated PostgreSQL and controller services, checks authorization, submits a simulated payment, restarts the controller and retries the same operation. It verifies the returned status, process user, read-only filesystem and absence of the generated secrets in controller logs and metadata. It removes only its own temporary Compose project.

For dependency updates, review the base image digest, then run `python scripts/lock_controller.py` to resolve the enterprise requirements in a disposable Linux container. Review the diff and rebuild. The lock covers one platform. The Python source install accepts the version ranges declared in pyproject.toml. Hashes identify the selected files and cannot establish their safety.

## Configure private staging

Set the following environment variables in a protected deployment environment.

| Variable | Value |
|---|---|
| BOUNDTALLY_ACCESS_FILE | Absolute path to the private JSON membership and adapter file |
| BOUNDTALLY_DATABASE_FILE | Absolute path to a one-line restricted PostgreSQL DSN, with certificate verification for remote databases |
| BOUNDTALLY_ORIGIN | The public HTTPS origin exactly as the ingress forwards it, without a path or trailing slash |
| BOUNDTALLY_CONTROLLER_PORT | Optional host loopback port, default 8789 |

The two files must be readable by the container identity and inaccessible to other local users. Place them outside the repository. Compose uses secret file mounts. Recreate the service after replacing the host files to avoid retaining a mount of the old inode. Use TLS at a trusted reverse proxy, preserve the Host header, block direct access to the container and do not log authorization headers, credential files, DSNs or request bodies.

```sh
boundtally-hub --check-config --config "$BOUNDTALLY_ACCESS_FILE" --origin "$BOUNDTALLY_ORIGIN"
docker compose -f deploy/compose.yaml up --no-build -d
```

The check validates the access file without contacting the database or provider. The server also validates it on each authenticated request. A malformed replacement closes access with a generic 503 response. Overlap token hashes on one membership for planned rotation, then remove the old hash. Duplicate actors, duplicate hashes, ambiguous issuer subjects, unknown roles and mixing simulated and external adapters are rejected. Pin the identity provider's HTTPS issuer, audience and RSA public key. The provider must enforce the right organization and subject. Test revocation in staging.

For a native service provide one of BOUNDTALLY_DATABASE_FILE or BOUNDTALLY_DATABASE. Prefer a mounted file. The default pool has zero idle connections at startup and a maximum of twelve per process. Set `--pool-size` between 1 and 64. Allow for the number of replicas, migration tasks and database administration when sizing PostgreSQL. Waiting requests have a four-second checkout deadline and the queue holds at most twice the pool size. Per-request tenant context is transaction-local. Mutations use a row lock. Exports stream the complete journal in batches within a consistent read-only transaction.

## Health and incident handling

- GET /health checks only that the HTTP process responds. The container probe uses this route.
- GET /api/ready requires a scoped token and checks database permissions, tenant state, recent journal consistency and time. A paused organization can be ready. Inspect the suspended field separately. This check does not test the payment provider.
- Treat HTTP 429 as backpressure. Reduce concurrency and retry with bounded delay and the original operation ID. A timeout or 503 does not prove an operation failed. Check its status before retrying. Never mint a new ID to bypass an ambiguous result.
- For unexpected execution, pause new admissions, restrict ingress and protect the journal and external receipts. Pausing cannot revoke disconnected grants. Account for every eligible host, deadline and outstanding operation. Resolve unknowns only with independent evidence of a final outcome.
- A checkpoint mismatch requires isolating the database. Keep writes blocked and preserve both the database and the trusted reference. Investigate restore history and provider transactions before resuming.

## Recover without replaying effects

The [restore drill](../scripts/restore_drill.py) is safe to run against the synthetic demo container. It creates two disposable databases, uses PostgreSQL's [pg_dump custom format](https://www.postgresql.org/docs/17/app-pgdump.html) and [transactional pg_restore](https://www.postgresql.org/docs/17/app-pgrestore.html), then compares journal heads, state digests, unresolved operations, budget reservations, tenant isolation and idempotency. It confirms that a later checkpoint rejects the older source. Run `python scripts/restore_drill.py` to repeat it.

For a protected staging backup, follow this sequence.

1. Stop new allocations and dispatches. Drain in-flight requests, settle or explicitly account for disconnected grants and block every writer, including admin, review and settlement endpoints. A policy pause by itself cannot quiesce all writes.
2. Use a separate trusted operator host and the restricted database login. Enumerate every expected organization from the protected inventory. Capture a fresh reference while writes are stopped.

```sh
boundtally-checkpoint capture /secure/location/reference.json --tenant Northstar --tenant Summit
```

3. The file contains organization IDs, journal positions, heads and state hashes. Keep it protected and independently versioned. The command refuses to overwrite it. A trusted external reference is essential because an older database and its own matching checkpoint can both look internally consistent.
4. Take an access-controlled encrypted backup with the approved database backup process. Preserve the needed roles, membership configuration and key versions separately. Restore to an isolated target. Keep all outbound adapters and writers disabled.
5. Point the operator's runtime connection at the restored database and verify against the independently retained file using the same complete tenant list.

```sh
boundtally-checkpoint verify /secure/location/reference.json --tenant Northstar --tenant Summit
```

6. Any error must halt reopening. The comparison covers the explicitly supplied tenants. A runtime login cannot discover undisclosed tenants through row security. A match establishes correspondence with the checkpoint at capture time. Later external effects, outstanding grants or a missed tenant still require reconciliation. Confirm that the old primary cannot resume writes before controlled cutover.

These tools do not implement continuous backups, automatic failover, cross-region coordination or a hardware trust anchor. Each mutation rewrites the operational state of its organization. The policy stays in a separate column. Capacity depends on catalog size, operation count and write contention. Measure those limits under the intended workload using the [controller benchmark](CONTROLLER_BENCH.md).

## Publication checks

Stage only the files intended for release and run `python scripts/check_public.py` before committing. The script checks the Git index including staged content that differs from the working copy. It rejects common credential forms, private paths, unsupported binaries and document formats. CI repeats the check and packaging checks the source and browser files. These are heuristic checks. A human still needs to review the publication diff. Do not put any credential, customer record or personal application in a public worktree.
