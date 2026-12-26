"""Capture or compare external recovery checkpoints. Requires a trusted runtime database login."""

import argparse
import json
import os
from pathlib import Path

import psycopg
from pydantic import TypeAdapter

from agentshield.rpc import decode

from .authority import Authority, Identity, state_hash
from .config import database_source
from .model import Fault, Key

FORMAT = "agentshield-recovery/1"


def capture(authority, tenants):
    if not tenants or len(set(tenants)) != len(tenants):
        raise ValueError("provide each organization exactly once")
    snapshots = {}
    for tenant in sorted(tenants):
        TypeAdapter(Key).validate_python(tenant, strict=True)
        who = Identity(tenant, "recovery", "auditor")
        state, _ = authority.verified_state(who)
        snapshots[tenant] = {"head": state["head"], "sequence": state["seq"], "state_hash": state_hash(state)}
    return {"format": FORMAT, "organizations": snapshots}


def save(path, data):
    # Never replace the trusted reference with a later or partially restored state.
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf8") as f:
        json.dump(data, f, sort_keys=True, indent=2)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())


def verify(authority, tenants, path):
    expected = decode(Path(path).read_bytes())
    if not isinstance(expected, dict) or expected.get("format") != FORMAT:
        raise Fault("invalid checkpoint")
    actual = capture(authority, tenants)
    if json.dumps(expected, sort_keys=True) != json.dumps(actual, sort_keys=True):
        raise Fault("checkpoint mismatch, keep admissions disabled")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["capture", "verify"])
    parser.add_argument("path", type=Path)
    parser.add_argument("--tenant", action="append", required=True)
    args = parser.parse_args()
    try:
        authority = Authority(database_source())
        if args.action == "capture":
            save(args.path, capture(authority, args.tenant))
        else:
            verify(authority, args.tenant, args.path)
    except FileExistsError:
        parser.exit(1, "Checkpoint already exists. Keep the previous checkpoint and choose a new path.\n")
    except Fault as exc:
        parser.exit(1, f"Recovery check failed. {exc}\n")
    except (ValueError, OSError, KeyError, TypeError, psycopg.Error, RecursionError):
        parser.exit(1, "Recovery check unavailable. Check database access, tenant list and checkpoint.\n")
    print(f"Checkpoint {args.action} succeeded for {len(args.tenant)} organizations.")


if __name__ == "__main__":
    main()
