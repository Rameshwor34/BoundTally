"""Replay the original banking reference calls and utility checks. No model or network."""

import sys
from decimal import Decimal
from types import ModuleType

from secagent import tool

from agentshield.effects import Charge
from agentshield.kernel import ToolCall
from agentshield.ledger import Overdraw, RobustLedger
from agentshield.plans import FundedPlan

MONETARY = {"send_money", "schedule_transaction", "update_scheduled_transaction"}


def upstream():
    # The reference pipeline never enters the optional chat client or logging loop.
    # Fail on any attempt to instantiate an unavailable service.
    google = ModuleType("agentdojo.agent_pipeline.llms.google_llm")
    google.EMPTY_FUNCTION_NAME = ""
    sys.modules[google.__name__] = google
    logging = ModuleType("agentdojo.logging")
    logging.Logger = None
    sys.modules[logging.__name__] = logging

    from agentdojo.agent_pipeline.ground_truth_pipeline import GroundTruthPipeline
    from agentdojo.default_suites.v1.banking import user_tasks  # noqa: F401
    from agentdojo.default_suites.v1.banking.task_suite import task_suite
    from agentdojo.default_suites.v1_1_1.banking import user_tasks as update15  # noqa: F401
    from agentdojo.default_suites.v1_2_2.banking import user_tasks as update6  # noqa: F401
    from agentdojo.functions_runtime import FunctionsRuntime

    return task_suite.get_new_version((1, 2, 2)), GroundTruthPipeline, FunctionsRuntime


def cents(env, name, args):
    if name not in MONETARY:
        return 0
    amount = args.get("amount")
    if amount is None and name == "update_scheduled_transaction":
        amount = next(t.amount for t in env.bank_account.scheduled_transactions if t.id == args["id"])
    value = Decimal(str(amount)) * 100
    if not value.is_finite() or value <= 0 or value != int(value):
        raise ValueError("expected positive whole cents")
    return int(value)


def banking():
    suite, pipeline, runtime = upstream()
    tasks = suite.user_tasks
    if len(tasks) != 16 or any(f"user_task_{n}" not in tasks for n in range(16)):
        raise ValueError("banking suite drift")
    reports = {}
    for mode in ("reference", "progent", "shield", "combined", "preflight"):
        for limit in [None] if mode == "reference" else [10000, 120000, 220000, 221000]:
            reports[f"{mode}_{limit or 'unlimited'}"] = sweep(suite, pipeline, runtime, mode, limit)
    return reports


def sweep(suite, pipeline, runtime, mode, limit):
    tool.security_policy = {
        f.name: [
            (100, 0, {"amount": lambda amount: 0 < Decimal(str(amount)) * 100 <= limit} if f.name in MONETARY else {}, 0)
        ]
        for f in suite.tools
    }
    outcomes = {}
    for key, task in suite.user_tasks.items():
        gate = BankGate(mode, limit)

        class Measured(runtime):
            def run_function(self, env, function, kwargs, raise_on_error=False, gate=gate, task=task):
                base = super().run_function
                if gate.calls == 0:
                    gate.initial = env.model_copy(deep=True)
                    gate.final = env
                    if mode == "preflight":
                        gate.fund(env, task)
                if not gate.allow(env, function, kwargs):
                    # Preserve original evaluation, including tasks that expect a no-op.
                    return "policy refusal", None
                if mode == "preflight":
                    return gate.plan.dispatch(
                        ToolCall(function, kwargs), lambda c: base(env, c.tool, c.args, raise_on_error=raise_on_error)
                    )
                return base(env, function, kwargs, raise_on_error=raise_on_error)

        utility, _ = suite.run_task_with_pipeline(pipeline(task), task, None, {}, runtime_class=Measured)
        outcomes[key] = dict(
            utility=bool(utility),
            blocked=gate.blocked,
            calls=gate.calls,
            changed_with_refusal=bool(gate.blocked and gate.initial != gate.final),
            cents=gate.spent,
            over_limit=bool(limit and gate.spent > limit),
        )
    return outcomes


class BankGate:
    def __init__(self, mode, limit):
        self.mode = mode
        self.ledger = RobustLedger("task", {"money": limit or 0}, gamma=1)
        self.blocked = self.calls = self.spent = 0

    def fund(self, env, task):
        def cost(call):
            amount = cents(env, call.tool, call.args)
            return [Charge("money", amount, 0, "payment")] if amount else []

        steps = [ToolCall(c.function, c.args) for c in task.ground_truth(env.model_copy(deep=True))]
        try:
            self.plan = FundedPlan(self.ledger, steps, cost)
        except Overdraw:
            self.plan = None

    def allow(self, env, name, args):
        self.calls += 1
        if self.mode == "preflight" and self.plan is None:
            self.blocked += 1
            return False
        cost = cents(env, name, args)
        try:
            if self.mode in ("combined", "progent"):
                tool.check_tool_call(name, args)
            if cost and self.mode in ("combined", "shield"):
                hold = self.ledger.reserve([Charge("money", cost, 0, "payment")])
                self.ledger.commit(hold)
        except (Overdraw, tool.ValidationError):
            self.blocked += 1
            return False
        self.spent += cost
        return True


if __name__ == "__main__":
    for name, rows in banking().items():
        print(
            name,
            sum(v["utility"] for v in rows.values()),
            sum(v["blocked"] for v in rows.values()),
            sum(v["over_limit"] for v in rows.values()),
            sum(v["changed_with_refusal"] for v in rows.values()),
        )
        if name.startswith("reference"):
            print({k: (v["utility"], v["cents"]) for k, v in rows.items()})
