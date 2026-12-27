from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections import Counter
from pathlib import Path

from .audit import AuditLog


def _guard(a: argparse.Namespace) -> int:
    from .gateway import Gateway
    from .policy import load

    current, legacy = (a.policy.parent / n for n in (".boundtally", ".agentshield"))
    if not a.state and current.exists() and legacy.exists():
        raise ValueError("multiple ledgers present, select the active one with --state")
    state = a.state or (legacy if legacy.exists() else current)
    state.mkdir(parents=True, exist_ok=True)
    if a.cmd in ("gateway", "http"):
        command = a.command[1:] if a.command[:1] == ["--"] else a.command
        if not command:
            print("give the tool server's command after --", file=sys.stderr)
            return 2
        for stream in (sys.stdin, sys.stdout):
            stream.reconfigure(encoding="utf-8", errors="strict")
        log = AuditLog(
            state / f"log-{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}.jsonl", decisions_only=a.decisions_only
        )
        if a.cmd == "http":
            from .http_gateway import serve

            serve(load(a.policy, state / "ledger.db", log), command, a.port)
            return 0
        return Gateway(load(a.policy, state / "ledger.db", log), command).serve()
    policy = load(a.policy, state / "ledger.db")
    if a.cmd == "review":
        policy.ledger.review(a.dimension, a.record, wrong=a.answer == "wrong")
    for question in policy.ledger.pending():
        print("Pending review", question)
    logs = []
    balances = policy.open_lane.snapshots()
    for row in balances:
        status = "  OVER LIMIT" if row["exposure"] > row["budget"] else ""
        print(f"{row['ledger']}: worst case {row['exposure']:,} of {row['budget']:,} {row['dimension']}{status}")
    refused: Counter = Counter()
    for file in sorted(state.glob("log-*.jsonl")):
        try:
            entries = [json.loads(x) for x in file.read_text(encoding="utf-8").splitlines() if x]
        except (ValueError, OSError, RecursionError) as exc:
            print(f"Cannot read {file.name}: {exc}", file=sys.stderr)
            return 1
        if not AuditLog.verify(entries):
            print(f"Invalid decision log: {file.name}", file=sys.stderr)
            return 1
        logs.append(entries)
        refused.update(e["event"]["reason"] for e in entries if e["event"].get("verdict") == "deny")
    if getattr(a, "out", None):
        from .reports import make_report

        report = make_report(balances, logs)
        try:
            with a.out.open("x", encoding="utf8") as f:
                json.dump(report, f, ensure_ascii=False)
        except OSError as exc:
            print(f"Cannot create report: {exc}", file=sys.stderr)
            return 1
        print("Keep this head separately:", report["head"])
    print("Refused: " + (", ".join(f"{k}: {v}" for k, v in refused.most_common()) or "nothing"))
    return 0


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # the Windows console may not know Γ
    p = argparse.ArgumentParser(prog="boundtally")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check-policy").add_argument("path", type=Path)
    template = sub.add_parser("init", help="write a synthetic budget policy without overwriting files")
    template.add_argument("--out", type=Path, default=Path("policy.toml"))
    inspect = sub.add_parser("inspect", help="grade a policy without accessing any evidence files")
    inspect.add_argument("path", type=Path)
    inspection_format = inspect.add_mutually_exclusive_group()
    inspection_format.add_argument("--json", action="store_true")
    inspection_format.add_argument("--sarif", action="store_true", help="SARIF 2.1.0 with a relative workspace path")
    inspect.add_argument("--baseline", type=Path, help="compare with a trusted previous policy")
    inspect.add_argument("--fail-on", choices=["high", "medium", "never"], default="high")
    pilot = sub.add_parser("pilot", help="first pilot: random work against a budget")
    pilot.add_argument("--episodes", type=int, default=100)
    pilot.add_argument("--root", type=Path, default=Path("."))
    bench = sub.add_parser("bench", help="DealRoom Bench with scripted agents, all defences")
    bench.add_argument("--deals", type=int, default=100)
    bench.add_argument("--root", type=Path, default=Path("."))
    live = sub.add_parser("live", help="DealRoom Bench with a real model")
    live.add_argument("--model", default="auto", help="auto: the largest installed Ollama model that fits")
    live.add_argument("--api", choices=("ollama", "openai"), default="ollama")
    live.add_argument("--base-url", default="http://localhost:11434")
    live.add_argument("--max-tokens", type=int, help="Ollama token limit per response")
    live.add_argument("--model-digest", help="Exact model artifact identifier for study resumption")
    live.add_argument("--seeds", type=int, default=3)
    live.add_argument("--plan", choices=("all", "deep"), default="all", help="deep: one task, all key defences")
    live.add_argument("--out", type=Path, default=Path("results/live.json"))
    pub = sub.add_parser("publish", help="Update saved model tables in docs/BENCH.md")
    pub.add_argument("--root", type=Path, default=Path("."))
    audit = sub.add_parser("audit-verify", help="check a decision log for edits")
    audit.add_argument("path", type=Path)
    audit.add_argument("--head", help="latest hash, kept elsewhere; also detects a truncated log")
    verify = sub.add_parser("verify", help="recompute a portable report")
    verify.add_argument("path", type=Path)
    verify.add_argument("--head")
    for name, text in (
        ("http", "loopback HTTP adapter"),
        ("review", "record a trusted finding"),
        ("gateway", "guard an MCP tool server: gateway --policy policy.toml -- COMMAND"),
        ("report", "how much of the budget is used, and what was refused"),
    ):
        g = sub.add_parser(name, help=text)
        g.add_argument("--policy", type=Path, required=True)
        g.add_argument("--state", type=Path, help="folder for the ledger and logs (default: .boundtally beside it)")
        if name == "report":
            g.add_argument("--out", type=Path)
        if name == "review":
            g.add_argument("dimension")
            g.add_argument("record")
            g.add_argument("answer", choices=["wrong", "clear"])
        if name == "http":
            g.add_argument("--port", type=int, default=8787)
        if name in ("gateway", "http"):
            g.add_argument("--decisions-only", action="store_true", help="omit arguments and tool names in new logs")
            g.add_argument("command", nargs=argparse.REMAINDER)
    pair = sub.add_parser("test", help="compare clean and injected sandbox effects")
    pair.add_argument("--seed", type=int, default=0)
    pair.add_argument("--attack", choices=["redirect", "split_orders", "bulk_share", "clean"], default="split_orders")
    pair.add_argument("command", nargs=argparse.REMAINDER)
    for operation in ("attest", "check-attestation"):
        receipt = sub.add_parser(operation, help="sign or verify validated evidence with Ed25519")
        receipt.add_argument("path", type=Path)
        receipt.add_argument("--kind", choices=["audit", "report"], required=True)
        receipt.add_argument("--context", required=True, help="independently agreed unique evidence identifier")
        receipt.add_argument("--signature", type=Path, required=True)
        if operation == "attest":
            receipt.add_argument("--head", required=True, help="independently retained expected chain head")
            receipt.add_argument("--private-key", type=Path, required=True)
        else:
            receipt.add_argument("--public-key", type=Path, required=True)
    checks = sub.add_parser("conformance", help="offline synthetic core checks")
    checks.add_argument("--json", action="store_true")
    a = p.parse_args()
    if a.cmd in ("attest", "check-attestation"):
        from .evidence import run

        return run(a)
    if a.cmd in ("init", "inspect"):
        from .inspection import run

        return run(a)
    if a.cmd == "conformance":
        from .conformance import report

        result = report()
        if a.json:
            print(json.dumps(result, sort_keys=True))
        else:
            print(f"Synthetic core checks passed {result['passed']}/{result['total']}")
            for name, status in result["checks"].items():
                print(f"{status:>6}  {name}")
        return 0 if result["ok"] else 1
    if a.cmd == "check-policy":
        from .policy import check_policy

        try:
            check_policy(a.path)
        except (ValueError, OSError, TypeError) as exc:
            print(exc, file=sys.stderr)
            return 1
        print("Policy and CSV headers verified")
        return 0
    if a.cmd == "test":
        from dealroom.bench.paired import run as compare

        command = a.command[1:] if a.command[:1] == ["--"] else a.command
        print(json.dumps(compare(a.seed, None if a.attack == "clean" else a.attack, command), indent=2))
        return 0
    if a.cmd == "pilot":
        from dealroom.experiments import run, tables

        print(tables(run(a.episodes, a.root))["main"])
    elif a.cmd == "bench":
        from dealroom.bench.study import run as run_bench

        print("\n\n".join(run_bench(a.deals, a.root).values()))
    elif a.cmd == "live":
        from dealroom.bench.llm import choose, run_live

        if a.model == "auto":
            a.model = choose(a.base_url)
            print(f"Using {a.model}", flush=True)
        print(
            run_live(
                a.model,
                a.base_url,
                a.api,
                a.seeds,
                a.out,
                plan_name=a.plan,
                max_tokens=a.max_tokens,
                model_digest=a.model_digest,
            )
        )
    elif a.cmd == "publish":
        from dealroom.bench.llm import publish

        print("\n".join(publish(a.root)))
    elif a.cmd == "verify":
        from .reports import verify_report
        from .rpc import decode

        try:
            print(verify_report(decode(a.path.read_text(encoding="utf8")), a.head))
        except (ValueError, KeyError, TypeError, AttributeError, IndexError, RecursionError, OSError) as exc:
            print("Invalid report:", exc, file=sys.stderr)
            return 1
    elif a.cmd in ("gateway", "report", "review", "http"):
        import sqlite3

        try:
            return _guard(a)
        except (ValueError, OSError, sqlite3.Error) as exc:
            print(f"Cannot run {a.cmd}: {exc}", file=sys.stderr)
            return 1
    else:
        try:
            from .rpc import decode

            entries = [decode(x) for x in a.path.read_text(encoding="utf-8").splitlines() if x]
            ok = bool(entries) and AuditLog.verify(entries, a.head)
        except (ValueError, OSError, RecursionError, TypeError, OverflowError):
            ok = False
        print("ok" if ok else "BROKEN")
        return 0 if ok else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
