"""Exercise the deployment Compose file with isolated, generated test data and no live provider."""

import hashlib
import json
import os
import secrets
import subprocess
import tempfile
import time
from pathlib import Path

import httpx
import psycopg
from psycopg import sql

from agentshield.enterprise.authority import migrate, provision
from agentshield.enterprise.model import Intent, Limits, Record, Request, Rules

ORIGIN = "https://console.example.invalid"


def wait_for(check):
    for _ in range(80):
        try:
            if check():
                return
        except (psycopg.OperationalError, httpx.TransportError):
            pass
        time.sleep(0.4)
    raise RuntimeError("test service did not become ready")


def check(root):
    def write(name, value):
        path = root / name
        path.write_text(value, encoding="utf8")
        # The temporary directory itself is private. The unprivileged container needs read access.
        if os.name != "nt":
            path.chmod(0o444)
        return str(path.resolve())

    owner, runtime, credential = (secrets.token_hex(32) for _ in range(3))
    cfg = dict(
        synthetic=True,
        members=[
            dict(
                tenant="Synthetic",
                actor="unit",
                role="submitter",
                hashes=[hashlib.sha256(credential.encode()).hexdigest()],
            )
        ],
        adapters={"Synthetic": {"simulation": True}},
    )
    env = dict(
        os.environ,
        AGENTSHIELD_ORIGIN=ORIGIN,
        AGENTSHIELD_CONTROLLER_PORT="0",
        AGENTSHIELD_ACCESS_FILE=write("access", json.dumps(cfg)),
        PG_OWNER_FILE=write("owner", owner),
        AGENTSHIELD_DATABASE_FILE=write("database", f"postgresql://shield_runtime:{runtime}@db:5432/postgres"),
    )
    override = write(
        "test.yaml",
        """services:
  db:
    image: postgres:17
    ports:
      - '127.0.0.1::5432'
    environment:
      POSTGRES_PASSWORD_FILE: /run/secrets/owner
    secrets: [owner]
secrets:
  owner:
    file: ${PG_OWNER_FILE}
""",
    )
    project = "controller-test-" + secrets.token_hex(6)

    def compose(*args):
        return subprocess.check_output(
            ["docker", "compose", "-p", project, "-f", "deploy/compose.yaml", "-f", override, *args],
            env=env,
            text=True,
            timeout=160,
        ).strip()

    def address(name, port):
        result = compose("port", name, str(port))
        if not result.startswith("127.0.0.1:"):
            raise ValueError("expected a loopback port")
        return result

    try:
        compose("up", "-d", "db")
        source = "postgresql://postgres:" + owner + "@" + address("db", 5432) + "/postgres"

        def initialize():
            with psycopg.connect(source, connect_timeout=2) as conn:
                conn.execute(sql.SQL("CREATE ROLE shield_runtime LOGIN PASSWORD {}").format(sql.Literal(runtime)))
            return True

        wait_for(initialize)
        migrate(source)
        request = Request(
            operation="test-payment",
            revision=1,
            intent=Intent(reference="order01", kind="payment", amount=25, recipient="synthetic"),
        )
        limit = Limits(daily=100, monthly_open=100)
        rules = Rules(
            money_cents=limit, records=limit, catalog=[Record(intent=request.intent, group="fixture", version="v1")]
        )
        provision(source, "Synthetic", rules)
        compose("up", "--no-build", "-d", "controller")
        for repeat in (False, True):
            if repeat:
                compose("restart", "controller")
            url = "http://" + address("controller", 8789)
            with httpx.Client(
                base_url=url,
                headers={"Host": ORIGIN.split("//")[1], "Authorization": "Bearer " + credential},
                timeout=4,
                trust_env=False,
            ) as client:
                wait_for(lambda: client.get("/api/ready").status_code == 200)
                assert client.get("/").status_code == 200
                assert client.get("/api/state").status_code == 403
                reply = client.post("/api/execute", json=request.model_dump()).raise_for_status().json()
                assert reply == {"status": "confirmed", "replayed": repeat}
        compose("exec", "-T", "controller", "python", "/app/probe.py")
        cid = compose("ps", "-q", "controller")
        info = json.loads(subprocess.check_output(["docker", "inspect", cid]))[0]
        assert info["Config"]["User"] == "65534:65534"
        assert info["HostConfig"]["ReadonlyRootfs"] and "ALL" in info["HostConfig"]["CapDrop"]
        public = json.dumps(info) + compose("logs", "controller")
        if any(s in public for s in (owner, runtime, credential)):
            raise RuntimeError("sensitive material leaked to deployment metadata")
    finally:
        compose("down", "-v", "--timeout", "5")
    print("Read-only controller passed access, health, persistence and replay checks.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp))
