"""Offline behavioral checks against synthetic inputs. No provider, keys or network."""

from .audit import AuditLog
from .capabilities import CapabilitySet, Grant
from .effects import Charge, EffectRegistry, ToolSpec
from .kernel import Kernel, ToolCall
from .ledger import Overdraw, RobustLedger
from .plans import FundedPlan, balanced_batch
from .provenance import Label, ValueStore


def flow():
    values = ValueStore()
    values.add(["mailbox"], Label.USER)
    values.bind("pay", "recipient", ["account"], Label.INTERNAL)
    values.bind("send", "recipient", ["mailbox"], Label.INTERNAL)
    registry = EffectRegistry()
    registry.register(ToolSpec("pay", frozenset({"recipient"}), critical=frozenset({"recipient"})))
    monitor = Kernel(registry, CapabilitySet([Grant("pay")]), None, values)
    delivered = []
    for name in ("mailbox", "ACCOUNT", "account"):
        monitor.execute(ToolCall("pay", {"recipient": name}), lambda recipient: delivered.append(recipient))
    return delivered == ["account"]


def cumulative():
    budget = RobustLedger("example", {"cost": 100}, gamma=1)
    for key in "ab":
        budget.commit(budget.reserve([Charge("cost", 20, 30, key)]))
    try:
        budget.reserve([Charge("cost", 20, 30, "a")])
    except Overdraw:
        return budget.exposure("cost") == 70
    return False


def batch():
    ledger = RobustLedger("example", {"cost": 2200})
    steps = [ToolCall("pay", {"amount": amount}) for amount in (2200, 10)]
    try:
        FundedPlan(ledger, steps, lambda c: [Charge("cost", c.args["amount"], 0, "sample")])
    except Overdraw:
        return ledger.exposure("cost") == 0
    return False


def planning():
    charges = [Charge("cost", v, v * 3, group) for v, group in [(7, "a"), (5, "a"), (5, "b")]]
    selected = balanced_batch(charges, 25)
    return selected == (1, 2)


def delegation():
    parent = CapabilitySet([Grant("demo", 1)])
    child = parent.delegate([Grant("demo", 1)])
    return child.use("demo", {}) and not parent.use("demo", {})


def audit():
    log = AuditLog()
    log.append({"event": "one"})
    log.append({"event": "two"})
    return AuditLog.verify(log.entries, log.head) and not AuditLog.verify(log.entries[:1], log.head)


CHECKS = {
    "critical_field_source": flow,
    "cumulative_wrong_price": cumulative,
    "plan_refusal_before_dispatch": batch,
    "balanced_selection": planning,
    "delegated_use_limit": delegation,
    "anchored_audit": audit,
}


def report():
    checks = {}
    for name, probe in CHECKS.items():
        try:
            checks[name] = "pass" if probe() is True else "fail"
        except Exception:
            checks[name] = "error"
    passed = sum(status == "pass" for status in checks.values())
    return dict(
        schema=1,
        scope="synthetic-core",
        passed=passed,
        total=len(checks),
        ok=bool(checks) and passed == len(checks),
        checks=checks,
    )
