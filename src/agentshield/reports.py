"""Portable snapshots. The verifier requires neither SQLite nor a network connection."""

from .audit import AuditLog
from .ledger import checked_exposure


def make_report(snapshots, logs=()):
    chain = AuditLog()
    for entries in logs:
        if not AuditLog.verify(entries):
            raise ValueError("broken decision chain")
        chain.append({"decisions": entries})
    chain.append({"format": "agentshield/1", "balances": snapshots})
    return {"entries": chain.entries, "head": chain.head}


def verify_report(report, head=None):
    if not isinstance(report, dict) or set(report) != {"entries", "head"}:
        raise ValueError("invalid report envelope")
    entries = report["entries"]
    if not entries or not AuditLog.verify(entries, report["head"]) or report["head"] != entries[-1]["hash"]:
        raise ValueError("broken report chain")
    if head is not None and head != report["head"]:
        raise ValueError("different trusted head")
    snapshot = entries[-1]["event"]
    if not isinstance(snapshot.get("balances"), list) or not snapshot["balances"]:
        raise ValueError("missing balances")
    if snapshot.get("format") == "agentshield/2":
        _verify_charges(entries[:-1], snapshot)
    elif set(snapshot) == {"format", "balances"} and snapshot.get("format") == "agentshield/1":
        for entry in entries[:-1]:
            if set(entry["event"]) != {"decisions"} or not AuditLog.verify(entry["event"]["decisions"]):
                raise ValueError("broken decision chain")
    else:
        raise ValueError("unsupported report format")
    lines = []
    seen = set()
    for row in snapshot["balances"]:
        key = row["ledger"], row["dimension"]
        if key in seen or not all(isinstance(x, str) and x for x in key):
            raise ValueError("invalid ledger")
        seen.add(key)
        data = row["inputs"]
        for value in [row["budget"], row["exposure"], data["nominal"], *data["deviations"].values()]:
            if type(value) is not int or value < 0:
                raise ValueError("invalid amount")
        if any(type(v) is not bool for v in data["findings"].values()):
            raise ValueError("invalid review")
        total = checked_exposure(**data)
        if total != row["exposure"]:
            raise ValueError("incorrect exposure")
        lines.append(
            f"{key[0]} / {key[1]}  {total:,} of {row['budget']:,}" + ("  OVER LIMIT" if total > row["budget"] else "")
        )
    version = snapshot["format"]
    details = "grouped balances only" if version == "agentshield/1" else "individual charges and windows replayed"
    return "\n".join(
        [
            f"Chain verified · {version}",
            f"Arithmetic verified · {details}",
            "Trusted head matched" if head else "No independent head supplied",
            *lines,
        ]
    )


def _verify_charges(entries, snapshot):
    import re

    if (
        set(snapshot) != {"format", "balances", "as_of", "source_head"}
        or type(snapshot["as_of"]) is not int
        or not re.fullmatch("[0-9a-f]{64}", snapshot["source_head"])
    ):
        raise ValueError("invalid export metadata")
    now = snapshot["as_of"]
    rows = snapshot["balances"]
    dims = ("money_cents", "records")
    windows = {"all": 86400, "open": 86400, "monthly_open": 2592000}
    if {(r["ledger"], r["dimension"]) for r in rows} != {(lane, d) for lane in windows for d in dims}:
        raise ValueError("missing window")
    for row in rows:
        if set(row) != {"ledger", "dimension", "budget", "exposure", "inputs", "window", "remaining", "reserved"}:
            raise ValueError("unexpected balance fields")
        lane = row["ledger"]
        inputs = row["inputs"]
        if (
            any(type(row[k]) is not int for k in ("window", "remaining", "reserved"))
            or set(inputs) != {"nominal", "deviations", "gamma", "rho", "findings"}
            or any(type(inputs[k]) is not int or not 0 <= inputs[k] <= 1000 for k in ("gamma", "rho"))
            or any(not re.fullmatch("G[1-9][0-9]*", g) for g in inputs["findings"])
        ):
            raise ValueError("invalid balance inputs")
        peers = [x for x in rows if x["dimension"] == row["dimension"]]
        if any(any(x["inputs"][k] != inputs[k] for k in ("findings", "gamma", "rho")) for x in peers):
            raise ValueError("inconsistent policy or review")
        nominal = reserved = 0
        grouped = {}
        for entry in entries:
            event = entry["event"]
            if set(event) != {"charge"} or set(event["charge"]) != {
                "dim",
                "nominal",
                "extra",
                "at",
                "backed",
                "status",
                "group",
            }:
                raise ValueError("invalid charge")
            c = event["charge"]
            if (
                any(type(c[k]) is not int or c[k] < 0 for k in ("nominal", "extra", "at"))
                or c["at"] > now
                or type(c["backed"]) is not bool
                or c["dim"] not in dims
                or c["status"] not in ("reserved", "unknown", "dispatching", "confirmed", "released")
                or not re.fullmatch("G[1-9][0-9]*", c["group"])
            ):
                raise ValueError("invalid charge data")
            if c["dim"] != row["dimension"] or (lane != "all" and c["backed"]) or c["status"] == "released":
                continue
            if c["status"] == "confirmed" and c["at"] <= now - windows[lane]:
                continue
            nominal += c["nominal"]
            grouped[c["group"]] = grouped.get(c["group"], 0) + c["extra"]
            if c["status"] == "reserved":
                reserved += c["nominal"]
        if (
            row["window"] != windows[lane]
            or row["inputs"]["nominal"] != nominal
            or row["inputs"]["deviations"] != grouped
            or row["reserved"] != reserved
            or row["remaining"] != row["budget"] - row["exposure"]
        ):
            raise ValueError("inconsistent charges or window")
