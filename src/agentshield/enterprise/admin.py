"""Offline provisioning commands. Keep the database owner login away from runtime services."""

import argparse
from pathlib import Path

import psycopg
from pydantic import TypeAdapter

from agentshield.rpc import decode

from .authority import migrate, provision
from .model import Key, Rules


def load_policy(path):
    with path.open("rb") as f:
        data = f.read(524289)
    if len(data) > 524288:
        raise ValueError("policy exceeds input limit")
    return Rules.model_validate(decode(data))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("check").add_argument("policy", type=Path)
    migration = sub.add_parser("migrate")
    migration.add_argument("--owner-file", type=Path, required=True)
    create = sub.add_parser("provision")
    create.add_argument("--owner-file", type=Path, required=True)
    create.add_argument("--tenant", required=True)
    create.add_argument("policy", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.action in ("check", "provision"):
            rules = load_policy(args.policy)
            if args.action == "check":
                print(f"Validated {len(rules.catalog)} catalog records.")
                return
            TypeAdapter(Key).validate_python(args.tenant, strict=True)
        owner = args.owner_file.read_text(encoding="utf8").strip()
        if not owner:
            raise ValueError("owner login missing")
        if args.action == "migrate":
            migrate(owner)
            print("Schema migration completed.")
        else:
            provision(owner, args.tenant, rules)
            print("Created organization at policy revision 1.")
    except psycopg.errors.UniqueViolation:
        parser.exit(1, "Organization already exists. Existing state was left unchanged.\n")
    except (psycopg.Error, ValueError, OSError, TypeError, RecursionError):
        parser.exit(1, "Operation failed. Check inputs, owner access, database role and schema.\n")


if __name__ == "__main__":
    main()
