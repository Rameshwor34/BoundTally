"""Detached operator attestations for validated reports and decision journals."""

import base64
import json
import os
import re
import sys
from pathlib import Path

from .audit import AuditLog
from .reports import verify_report
from .rpc import decode


def _read(path: Path, limit: int) -> bytes:
    if not path.is_file():
        raise ValueError("expected a regular file")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if not data or len(data) > limit:
        raise ValueError("unsupported file size")
    return data


def evidence(path, kind, head=None):
    raw = _read(path, 64 * 1024 * 1024).decode("utf8")
    if kind == "report":
        report = decode(raw)
        verify_report(report, head)
        return report["entries"], report["head"]
    entries = [decode(line) for line in raw.splitlines() if line.strip()]
    if kind != "audit" or not entries or not AuditLog.verify(entries, head):
        raise ValueError("invalid journal")
    return entries, entries[-1]["hash"]


def _message(kind, context, count, head):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", context):
        raise ValueError("invalid context")
    return json.dumps(
        ["boundtally/attestation/1", kind, context, count, head], separators=(",", ":")
    ).encode("ascii")


def _receipt(args, message):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

    if args.cmd == "attest":
        if os.name == "posix" and args.private_key.stat().st_mode & 0o077:
            raise ValueError("restrict signing key permissions")
        signer = serialization.load_pem_private_key(_read(args.private_key, 16384), password=None)
        if not isinstance(signer, Ed25519PrivateKey):
            raise ValueError("expected an Ed25519 key")
        signature = signer.sign(message)
        signer.public_key().verify(signature, message)
        receipt = dict(schema=1, algorithm="Ed25519", signature=base64.b64encode(signature).decode("ascii"))
        with args.signature.open("x", encoding="ascii", newline="\n") as output:
            output.write(json.dumps(receipt, sort_keys=True) + "\n")
    else:
        verifier = serialization.load_pem_public_key(_read(args.public_key, 16384))
        receipt = decode(_read(args.signature, 4096))
        if (
            not isinstance(verifier, Ed25519PublicKey)
            or type(receipt) is not dict
            or set(receipt) != {"schema", "algorithm", "signature"}
            or type(receipt["schema"]) is not int
            or receipt["schema"] != 1
            or receipt["algorithm"] != "Ed25519"
        ):
            raise ValueError("unsupported receipt")
        signature = base64.b64decode(receipt["signature"], validate=True)
        verifier.verify(signature, message)


def run(args):
    try:
        entries, head = evidence(args.path, args.kind, getattr(args, "head", None))
        message = _message(args.kind, args.context, len(entries), head)
        _receipt(args, message)
    except ImportError:
        print("Install the signing extra for Ed25519 support.", file=sys.stderr)
        return 2
    except Exception:
        # Never expose private paths, parser input or key details in automation logs.
        print("Attestation failed. Check the evidence, key, context and receipt path.", file=sys.stderr)
        return 1
    print("Attestation created." if args.cmd == "attest" else "Attestation verified.")
    return 0
