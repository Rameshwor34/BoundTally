"""Restore a real PostgreSQL archive of isolated synthetic data and compare trusted checkpoints."""

import json
import subprocess
import tempfile
from pathlib import Path

from enterprise_demo import ROOT, scratch_database, setup

from agentshield.enterprise.authority import Authority, Identity, migrate, provision
from agentshield.enterprise.checkpoint import capture, save, verify
from agentshield.enterprise.edge import Edge
from agentshield.enterprise.model import Fault, Intent, Limits, Record, Request, Rules
from agentshield.reports import verify_report


def drill():
    runtime, _ = setup()
    container = json.loads((ROOT / "db.json").read_text())["container"]
    tenants = ["DrillEast", "DrillWest"]
    who = Identity(tenants[0], "edge", "gateway")
    viewer = Identity(tenants[0], "ops", "viewer")
    auditor = Identity(tenants[0], "compliance", "auditor")
    requests = [
        Request(
            operation=f"pay{i}",
            revision=1,
            intent=Intent(kind="payment", reference=f"doc{i}", amount=25, recipient="synthetic"),
        )
        for i in range(4)
    ]
    limit = Limits(daily=100, monthly_open=100, open_pct=100)
    rules = Rules(
        money_cents=limit,
        records=limit,
        lifetime=600,
        catalog=[Record(intent=item.intent, version="v1", group="demo", offline=True) for item in requests],
    )
    with (
        scratch_database(runtime) as (source_owner, source),
        scratch_database(runtime) as (_, target),
        tempfile.TemporaryDirectory() as tmp,
    ):
        root = Path(tmp)
        migrate(source_owner)
        for tenant in tenants:
            provision(source_owner, tenant, rules)
        a = Authority(source)
        assert a.execute(who, requests[0], lambda _: True)["status"] == "confirmed"
        assert a.execute(who, requests[1], lambda _: False)["status"] == "unknown"
        edge = Edge.reserve(root / "batch.db", requests[2:], lambda items: a.allocate(who, items))
        reference = root / "original.json"
        save(reference, capture(a, tenants))
        # Both database names are generated exclusively by scratch_database.
        archive = subprocess.check_output(
            [
                "docker",
                "exec",
                container,
                "pg_dump",
                "-U",
                "postgres",
                "--format=custom",
                "--dbname",
                source.rsplit("/", 1)[1],
            ]
        )
        assert archive.startswith(b"PGDMP")
        subprocess.run(
            [
                "docker",
                "exec",
                "-i",
                container,
                "pg_restore",
                "-U",
                "postgres",
                "--exit-on-error",
                "--single-transaction",
                "--dbname",
                target.rsplit("/", 1)[1],
            ],
            input=archive,
            check=True,
        )
        with Authority.pooled(target, 1) as b:
            verify(b, tenants, reference)
            s = b.snapshot(viewer)
            assert s["balances"][0]["reserved"] == 50 and s["balances"][0]["remaining"] == 0
            assert len(s["unknown"]) == 1 and s["unknown"][0]["id"] == "pay1"
            assert not b.snapshot(Identity(tenants[1], "ops", "viewer"))["operations"]
            attempts = []
            assert b.execute(who, requests[0], lambda req: attempts.append(req))["replayed"]
            assert not attempts
            assert edge.execute(requests[2], lambda _: True) == "confirmed"

            def settle(key, entries):
                return b.sync(who, key, entries)

            assert edge.settle(settle) == Edge.recover(edge.path).settle(settle)
            assert b.snapshot(viewer)["balances"][0]["remaining"] == 25
            assert verify_report(b.export(auditor))
            later = root / "later.json"
            save(later, capture(b, tenants))
            try:
                verify(a, tenants, later)
            except Fault as exc:
                assert "mismatch" in str(exc)
            else:
                raise RuntimeError("an older restoration incorrectly matched the later checkpoint")
    print("PostgreSQL restore drill passed. Two tenants, four operations, one outstanding offline grant.")


if __name__ == "__main__":
    drill()
