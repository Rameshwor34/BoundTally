"""Run the integration suite against a separate, disposable DB in the demo container."""

import json
import os
import secrets
import subprocess
import sys

import psycopg
from enterprise_demo import ROOT, setup
from psycopg import sql

if __name__ == "__main__":
    runtime, _ = setup()
    d = json.loads((ROOT / "db.json").read_text())
    owner = "postgresql://postgres:" + d["password"] + "@" + runtime.split("@", 1)[1]
    name = "shield_test_" + secrets.token_hex(6)
    with psycopg.connect(owner, autocommit=True) as db:
        db.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        try:
            env = dict(
                os.environ,
                AGENTSHIELD_TEST_OWNER=owner.rsplit("/", 1)[0] + "/" + name,
                AGENTSHIELD_TEST_DB=runtime.rsplit("/", 1)[0] + "/" + name,
            )
            sys.exit(subprocess.call([sys.executable, "-m", "pytest", "-q", *sys.argv[1:]], env=env))
        finally:
            db.execute(sql.SQL("DROP DATABASE {}").format(sql.Identifier(name)))
