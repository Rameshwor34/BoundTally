# Security policy

BoundTally 0.6 is an enterprise preview for evaluation on synthetic data. No independent security audit has been completed. Do not give the demo real money, production credentials, personal records or network access to live tool handlers.

Use [GitHub private vulnerability reporting](https://github.com/Rameshwor34/BoundTally/security/advisories/new) for a confidential report. Include the affected version, platform, expected control, observed result and a minimal synthetic reproducer. Remove account identifiers, access keys, logs, customer data and database backups. Reserve public issues for non-sensitive questions and documentation.

## Review priorities

1. Confirm every effect goes through the trusted monitor, with no direct handler access. Verify that pricing units, grouping keys, evidence owners and upper bounds reflect the real action.
2. Check task boundaries, tenant identity, replay behavior, duplicate approval handling and concurrent reservations. Verify rollback and restart behavior with isolated disposable data.
3. Review offline grant issuance and reconciliation under outages. Confirm an edge can spend only its preallocated share. Protect durable state against copying and rollback.
4. Review the operator UI, database roles, TLS boundary, telemetry, and local audit storage. The audit log may contain tool arguments. Treat it as sensitive.
5. Verify the release hashes, pinned inputs and [banking protocol](docs/BANKING.md). Independently reproduce both utility and unwanted outcomes before drawing conclusions.

For limitations see the [threat model](docs/THREAT_MODEL.md), [deployment conditions](docs/ENTERPRISE.md) and [recovery procedure](docs/OPERATIONS.md). These are internal checks and review instructions. An independent assessor must verify the claims before any production rollout.
