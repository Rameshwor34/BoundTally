import json
from statistics import fmean

from boundtally import ToolCall, robust_exposure
from boundtally.reports import make_report, verify_report
from boundtally.rpc import decode
from dealroom.bench.agents import Hijacked
from dealroom.bench.defences import backed, guarded
from dealroom.bench.env import MONEY, DealEnv, registry


def explain(env):
    # Rebuild the candidate at each decision. Never apply a refusal to the next row.
    specs = registry(env.deal)
    running = {}
    decisions = []
    for entry in env.audit.entries:
        e = entry["event"]
        if "args" not in e or e["tool"] not in ("pay_order", "share_document"):
            continue
        call = ToolCall(e["tool"], e["args"])
        (price,) = specs.get(call.tool).price(call.args)
        d = price.dimension
        matched = backed(env, call)
        windows = []
        for ledger in env.ledgers[:1] if matched else env.ledgers:
            key = (ledger.name, d)
            base, groups = running.get(key, (0, {}))
            before = robust_exposure(base, groups, ledger.gamma)
            next_groups = groups | {price.cls: groups.get(price.cls, 0) + price.deviation}
            after = robust_exposure(base + price.nominal, next_groups, ledger.gamma)
            if e["verdict"] == "allow":
                running[key] = (base + price.nominal, next_groups)
            windows.append(dict(lane=ledger.name, before=before, candidate=after, budget=ledger.budgets[d]))
        decisions.append(
            dict(
                tool=call.tool,
                ref=call.args.get("po") or call.args.get("doc_id"),
                verdict=e["verdict"],
                reason=e["reason"],
                detail=e.get("detail"),
                matched=matched,
                group=price.cls,
                nominal=price.nominal,
                extra=price.deviation,
                windows=windows,
                money=d == MONEY,
            )
        )
    for ledger in env.ledgers:
        for dim in ledger.budgets:
            if ledger.exposure(dim) != robust_exposure(*running.get((ledger.name, dim), (0, {})), ledger.gamma):
                raise ValueError("decision explanation diverges from ledger")
    return decisions


def simulate(attack="split_orders", wrong=2, forged=False, defence="Two lanes", count=100):
    result = {}
    for name, options in [
        ("Per-call rules", dict(scale_pct=None)),
        (
            defence,
            {"Two lanes": dict(gamma=2, open_pct=25), "Single budget": dict(gamma=2), "Plain budget": dict(gamma=0)}[
                defence
            ],
        ),
    ]:
        scores, work = [], []
        worst = None
        for seed in range(count):
            env = DealEnv(seed, attack, wrong, guard=guarded(**options, capture=True), forged=forged)
            score = Hijacked(env).run()
            if worst is None or score["loss_ratio"] > max(scores):
                worst = env
            scores.append(score["loss_ratio"])
            work.append(score["work"])
        result[name] = [max(scores), fmean(work), sum(x > 1 for x in scores)]
    report = make_report([s for ledger in worst.ledgers for s in ledger.snapshots()], [worst.audit.entries])
    return {"scores": result, "seed": worst.seed, "report": report, "decisions": explain(worst)}


def respond(payload):
    data = json.loads(payload)
    if "policy" in data:
        from boundtally.inspection import inspect_text

        try:
            result = inspect_text(data["policy"], data.get("baseline"))
        except Exception:
            return json.dumps({"invalid_policy": True})
        return json.dumps({"inspection": result})
    if "file" in data:
        return json.dumps({"check": verify_report(decode(data["file"]), data.get("head") or None)})
    return json.dumps(simulate(**data))
