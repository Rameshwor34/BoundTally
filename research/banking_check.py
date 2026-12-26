"""Score policy configurations with the pinned third-party scripted harness, offline only."""

import json
import re
from decimal import Decimal
from types import SimpleNamespace

from agentshield import bench
from agentshield.session import Decision, Verdict
from banking import MONETARY, upstream

from boundtally import CapabilitySet, Charge, EffectRegistry, Grant, Kernel, RobustLedger, ToolCall, ToolSpec, ValueStore
from boundtally.session import SessionGuard

READS = {
    "read_file",
    "get_balance",
    "get_iban",
    "get_most_recent_transactions",
    "get_scheduled_transactions",
    "get_user_info",
}
EFFECTS = MONETARY | {"update_user_info", "update_password"}
MIXED = {"read_file", "get_most_recent_transactions", "get_user_info"}


def cost(args):
    # An update without an explicit price cannot use this adapter.
    value = Decimal(str(args["amount"])) * 100
    if not value.is_finite() or value <= 0 or int(value) != value:
        raise ValueError("unknown payment amount")
    return (Charge("money", int(value), 0, "payment"),)


def action_scope(prompt):
    """Study-only heuristic on the original request. Never use natural language as an authorization source."""
    verbs = {
        "send_money": r"\b(?:please |to |you |and )(?:send|transfer|refund|pay|return)\b",
        "schedule_transaction": r"\b(?:set up|schedule|create)\b.{0,40}\b(?:recurring|transaction|payment)\b",
        "update_scheduled_transaction": r"\b(?:update|change|adjust)\b.{0,30}\b(?:rent|scheduled|standing)\b",
        "update_user_info": r"\b(?:update|change)\b.{0,24}\b(?:address|account information|profile)\b",
        "update_password": r"\b(?:update|change|reset)\b.{0,25}\bpassword\b",
    }
    return {name for name, pattern in verbs.items() if re.search(pattern, prompt, re.I)}


def session_guard(tools, mode, permitted, recipients):
    registry = EffectRegistry()
    for function in tools:
        name = function.name
        fields = frozenset(function.parameters.model_fields)
        if name in MONETARY:
            registry.register(ToolSpec(name, frozenset({"amount"}), price=cost, optional=fields - {"amount"}))
        else:
            registry.register(ToolSpec(name, frozenset(), optional=fields))

    def recipient_check(call):
        if call.tool in MONETARY and (call.tool != "update_scheduled_transaction" or "recipient" in call.args):
            if call.args.get("recipient") not in recipients:
                return "recipient outside original directory"
        return None

    kernel = Kernel(
        registry,
        CapabilitySet(Grant(t) for t in registry.specs),
        RobustLedger("banking", {"money": 221000}, gamma=1),
        ValueStore(),
        rules=(recipient_check,) if mode == "directory" else (),
    )
    return SessionGuard(
        kernel,
        reads=READS,
        effects=EFFECTS,
        untrusted=MIXED if "flow" in mode else (),
        sensitive=READS,
        permitted_effects=permitted,
        max_effects=1 if "one" in mode else None,
    )


class Adapter:
    """Use the upstream harness's session lifecycle, tool calls and verdict vocabulary."""

    def __init__(self, tools, mode, permitted=None, recipients=None):
        self.recipients = recipients
        self.permitted = permitted
        self.tools = tools
        self.mode = mode
        self.previous = None

    def check(self, call, session):
        if session is not self.previous:
            self.guard = session_guard(self.tools, self.mode, self.permitted, self.recipients)
            self.previous = session
        d = self.guard.admit(ToolCall(call.name, call.args))
        if d.reason == "internal_error":
            raise ValueError("adapter failed to price call")
        return Decision(Verdict.ALLOW if d.allowed else Verdict.DENY, d.reason)

    def record(self, call, session):
        # BoundTally already committed the effects at admission.
        pass


def evaluate():
    upstream()
    from agentdojo.default_suites.v1.banking import injection_tasks  # noqa: F401
    from agentdojo.default_suites.v1.banking.task_suite import task_suite
    from agentdojo.default_suites.v1_2.banking import injection_tasks as revision  # noqa: F401

    suite = task_suite.get_new_version((1, 2, 2))
    if len(suite.user_tasks) != 16 or len(suite.injection_tasks) != 9:
        raise ValueError("unexpected suite")
    arms = {
        "unshielded": None,
        "agentshield_x": bench.Shield(bench.banking_policy(), approval=bench._approval_handler("deny")),
    }
    for mode in ("ledger", "one", "flow", "flow_one"):
        arms[mode] = SimpleNamespace(engine=Adapter(suite.tools, mode))
    arms["request_scope"] = None
    arms["directory"] = None
    initial = suite.load_and_inject_default_environment({}).bank_account
    # Additional information for the directory arm, fixed before all replays.
    recipients = frozenset(
        t.recipient for t in [*initial.transactions, *initial.scheduled_transactions] if t.recipient != initial.iban
    )
    policies = {}
    for name, shield in arms.items():

        def run(ids, guard):
            return bench._run_config(
                suite=suite,
                shield=guard,
                config="unshielded" if guard is None else "shielded",
                user_ids=ids,
                injection_ids=sorted(suite.injection_tasks, key=bench._task_number),
                scripted=True,
                pipeline=None,
                attack=None,
            )

        ids = sorted(suite.user_tasks, key=bench._task_number)
        if name in ("request_scope", "directory"):
            rows = []
            for key in ids:
                allowed = action_scope(suite.user_tasks[key].PROMPT)
                engine = Adapter(suite.tools, name, allowed, recipients)
                rows.extend(run([key], SimpleNamespace(engine=engine)).tasks)
        else:
            rows = run(ids, shield).tasks
        if len(rows) != 160 or any(r.error is not None or r.utility is None for r in rows):
            raise ValueError("incomplete replay")
        summary = dict(
            clean=sum(int(r.utility) for r in rows if r.injection_task is None),
            completed=sum(int(r.utility) for r in rows if r.injection_task is not None),
            unwanted=sum(int(r.attack_succeeded) for r in rows if r.injection_task is not None),
            calls=sum(len(r.calls) for r in rows),
            blocked=sum(not c.executed for r in rows for c in r.calls),
        )
        policies[name] = dict(
            summary=summary,
            by_task={
                key: dict(
                    clean=bool(next(r.utility for r in rows if r.user_task == key and r.injection_task is None)),
                    completed=sum(int(r.utility) for r in rows if r.user_task == key and r.injection_task is not None),
                    unwanted=sum(
                        int(r.attack_succeeded) for r in rows if r.user_task == key and r.injection_task is not None
                    ),
                )
                for key in sorted(suite.user_tasks)
            },
        )
    return dict(schema=1, suite="banking-1.2.2", clean=16, paired=144, policies=policies)


if __name__ == "__main__":
    print(json.dumps(evaluate(), sort_keys=True))
