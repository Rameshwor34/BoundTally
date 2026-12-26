"""A pseudonymous export with a new chain. Never contains raw tool inputs."""

from agentshield.audit import AuditLog

from .model import balances


def export(state, now):
    alias = {}

    def token(group):
        return alias.setdefault(group, f"G{len(alias) + 1}")

    chain = AuditLog()
    for op in state["ops"].values():
        row = {k: op[k] for k in ("dim", "nominal", "extra", "at", "backed", "status")}
        chain.append({"charge": dict(row, group=token(op["group"]))})
    rows = balances(state, now)
    for row in rows:
        for key in ("deviations", "findings"):
            row["inputs"][key] = {token(k): v for k, v in row["inputs"][key].items()}
    chain.append(dict(format="agentshield/2", as_of=now, source_head=state["head"], balances=rows))
    return dict(entries=chain.entries, head=chain.head)
