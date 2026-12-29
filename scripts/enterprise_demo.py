"""Start or resume the isolated, synthetic two-organization demo using a local PostgreSQL container."""

import argparse
import hashlib
import json
import os
import secrets
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

import psycopg
from psycopg import sql

from boundtally.enterprise.authority import Authority, Identity, migrate, provision
from boundtally.enterprise.model import Evidence, Intent, Limits, Record, Request, Rules

ROOT = Path(".agentshield/demo") if Path(".agentshield/demo").exists() else Path(".boundtally/demo")


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True).strip()


def seed(owner, runtime, tenant):
    now = int(time.time())
    catalog = []
    calls = []
    for i, amount in enumerate(
        [
            1540000,
            2870000,
            980000,
            3320000,
            2170000,
            810000,
            940000,
            1340000,
            1120000,
            1750000,
            5200000,
            210000,
            320000,
            430000,
            480000,
            530000,
        ]
    ):
        intent = Intent(reference=f"INV-{4310 + i}", kind="payment", amount=amount, recipient=f"ACC-{100 + i}")
        proof = (
            [
                Evidence(owner=team, version="Q1", valid_from=now - 100, expires=now + 30 * 86400, intent=intent)
                for team in ("treasury", "payables")
            ]
            if i < 9
            else []
        )
        catalog.append(
            Record(
                intent=intent,
                group=f"Vendor-{i + 1}",
                expected_pct=35 if i != 10 else 0,
                evidence=proof,
                version="Q1",
                offline=i >= 11,
            )
        )
        calls.append(Request(operation=f"PAY-{4310 + i}", revision=1, intent=intent))
    for i, size in enumerate([425, 750, 250, 320]):
        intent = Intent(reference=f"DOC-{180 + i}", kind="file", recipient="Northgate")
        catalog.append(Record(intent=intent, group="Legal", version="Q1", records=size, expected_pct=50))
        calls.append(Request(operation=f"SEND-{180 + i}", revision=1, intent=intent))
    rules = Rules(
        money_cents=Limits(daily=25000000, monthly_open=12000000),
        records=Limits(daily=12000, monthly_open=18000),
        catalog=catalog,
        questions=3,
        lifetime=900,
    )
    provision(owner, tenant, rules)
    hub = Authority(runtime)
    east = Identity(tenant, "edge-east", "gateway")
    west = Identity(tenant, "edge-west", "gateway")
    for i in [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 16, 17, 18] if tenant == "Northstar" else [0, 1, 16]:
        hub.execute(east if i % 2 == 0 else west, calls[i], lambda req: req.operation != "PAY-4315")
    if tenant == "Northstar":
        # Synthetic unresolved allocation. No real dispatch authority or external side effect.
        batch = hub.allocate(west, calls[11:13])
        (ROOT / "example-grant.json").write_text(json.dumps(batch), encoding="utf8")


def setup():
    ROOT.mkdir(parents=True, exist_ok=True, mode=0o700)
    db = ROOT / "db.json"
    if db.exists():
        d = json.loads(db.read_text())
        if docker("inspect", "-f", "{{.State.Running}}", d["container"]) != "true":
            docker("start", d["container"])
    else:
        password = secrets.token_hex(32)
        env = dict(os.environ, POSTGRES_PASSWORD=password)
        name = "boundtally-demo-" + secrets.token_hex(5)
        cid = subprocess.check_output(
            ["docker", "run", "-d", "--name", name, "-e", "POSTGRES_PASSWORD", "-p", "127.0.0.1::5432", "postgres:17"],
            text=True,
            env=env,
        ).strip()
        d = dict(container=cid, password=password, runtime=secrets.token_hex(32))
        db.write_text(json.dumps(d), encoding="utf8")
    port = docker("port", d["container"], "5432/tcp").split(":")[-1]
    owner = f"postgresql://postgres:{d['password']}@127.0.0.1:{port}/postgres"
    runtime = f"postgresql://shield_runtime:{d['runtime']}@127.0.0.1:{port}/postgres"
    for _ in range(80):
        try:
            with psycopg.connect(owner, connect_timeout=2) as conn:
                if not conn.execute("SELECT 1 FROM pg_roles WHERE rolname='shield_runtime'").fetchone():
                    conn.execute(
                        sql.SQL("CREATE ROLE shield_runtime LOGIN PASSWORD {}").format(sql.Literal(d["runtime"]))
                    )
            break
        except psycopg.OperationalError:
            time.sleep(0.5)
    else:
        raise RuntimeError("PostgreSQL did not become ready")
    migrate(owner)
    cfg = ROOT / "access.json"
    if not cfg.exists():
        config = dict(synthetic=True, dual_control=True, members=[], adapters={})
        tokens = {}
        for tenant in ("Northstar", "Summit"):
            config["adapters"][tenant] = {"simulation": True}
            with psycopg.connect(owner) as conn:
                exists = conn.execute("SELECT 1 FROM organizations WHERE tenant=%s", (tenant,)).fetchone()
            if not exists:
                seed(owner, runtime, tenant)
            for role in ("viewer", "reviewer", "reconciler", "auditor", "admin", "admin-west", "gateway", "gateway-west"):
                token = secrets.token_urlsafe(32)
                tokens[tenant + "/" + role] = token
                actor = {"gateway": "edge-east", "gateway-west": "edge-west"}.get(role, role)
                config["members"].append(
                    dict(
                        tenant=tenant,
                        actor=actor,
                        role=role.split("-")[0],
                        hashes=[hashlib.sha256(token.encode()).hexdigest()],
                    )
                )
        (ROOT / "credentials.json").write_text(json.dumps(tokens, indent=2), encoding="utf8")
        cfg.write_text(json.dumps(config, indent=2), encoding="utf8")
    return runtime, cfg


@contextmanager
def scratch_database(runtime):
    """Create one isolated database in this demo, then drop only that database."""
    data = json.loads((ROOT / "db.json").read_text())
    owner = "postgresql://postgres:" + data["password"] + "@" + runtime.split("@", 1)[1]
    name = "shield_test_" + secrets.token_hex(6)
    with psycopg.connect(owner, autocommit=True) as db:
        db.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        try:
            yield owner.rsplit("/", 1)[0] + "/" + name, runtime.rsplit("/", 1)[0] + "/" + name
        finally:
            db.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--setup-only", action="store_true")
    parser.add_argument("--stop", action="store_true")
    parser.add_argument("--port", type=int, default=8789)
    args = parser.parse_args()
    if args.stop:
        docker("stop", json.loads((ROOT / "db.json").read_text())["container"])
        sys.exit()
    runtime, cfg = setup()
    print("Synthetic credentials in", ROOT / "credentials.json", flush=True)
    if not args.setup_only:
        print(f"Open http://127.0.0.1:{args.port}/", flush=True)
        subprocess.run(
            [sys.executable, "-m", "boundtally.enterprise.server", "--config", str(cfg), "--port", str(args.port)],
            env=dict(os.environ, BOUNDTALLY_DATABASE=runtime),
            check=True,
        )
