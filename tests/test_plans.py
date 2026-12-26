import json
import sys
from concurrent.futures import ThreadPoolExecutor

import pytest
from hypothesis import given
from hypothesis import strategies as st

from agentshield import Charge, Label, Overdraw, RobustLedger, ToolCall, ValueStore, cli, conformance
from agentshield.plans import FundedPlan, balanced_batch


def pay(value):
    return ToolCall("pay", {"payment": {"amount": value}})


def price(call):
    return [Charge("cash", call.args["payment"]["amount"], 0, "batch")]


def test_fund_before_dispatch_and_exact_sequence():
    root = RobustLedger("parent", {"cash": 2210})
    child = RobustLedger("agent", {"cash": 2200}, parent=root)
    calls = [pay(2200), pay(10)]
    with pytest.raises(Overdraw):
        FundedPlan(child, calls, price)
    assert child.exposure("cash") == root.exposure("cash") == 0
    plan = FundedPlan(root, calls, price)
    assert root.exposure("cash") == 2210
    calls[0].args["payment"]["amount"] = 1
    for mismatch in (calls[0], pay(2200.0), calls[1], ToolCall("refund", pay(2200).args)):
        with pytest.raises(PermissionError):
            plan.dispatch(mismatch, pytest.fail)
    assert plan.dispatch(pay(2200), lambda c: c.args["payment"]["amount"]) == 2200
    assert plan.dispatch(pay(10), lambda _: "done") == "done"
    with pytest.raises(PermissionError):
        plan.dispatch(pay(10), pytest.fail)


def test_unknown_effect_stops_sequence_and_retains_full_cost():
    ledger = RobustLedger("task", {"cash": 30})
    plan = FundedPlan(ledger, [pay(10), pay(20)], price)

    def timeout(_):
        with pytest.raises(PermissionError):
            plan.dispatch(pay(20), pytest.fail)
        raise TimeoutError

    with pytest.raises(TimeoutError):
        plan.dispatch(pay(10), timeout)
    for amount in (10, 20):
        with pytest.raises(PermissionError):
            plan.dispatch(pay(amount), pytest.fail)
    assert ledger.exposure("cash") == 30


def test_concurrent_dispatch_single_use():
    ledger = RobustLedger("task", {"cash": 10})
    plan = FundedPlan(ledger, [pay(10)], price)

    def attempt(_):
        try:
            return plan.dispatch(pay(10), lambda _: 1)
        except PermissionError:
            return 0

    with ThreadPoolExecutor(8) as pool:
        assert sum(pool.map(attempt, range(64))) == 1


@pytest.mark.parametrize("bad", [float("inf"), float("nan"), {1: "a"}, object(), (1,)])
def test_ambiguous_plan_inputs_are_rejected_before_pricing(bad):
    ledger = RobustLedger("task", {"cash": 10})
    with pytest.raises(ValueError):
        FundedPlan(ledger, [pay(bad)], pytest.fail)
    assert ledger.exposure("cash") == 0


def test_bad_batch_cannot_pollute_ledger():
    ledger = RobustLedger("task", {"cash": 10})
    with pytest.raises(ValueError):
        ledger.reserve([Charge("cash", 2, 0, "a"), None])
    with pytest.raises(ValueError):
        Charge("cash", 2, 0, [])
    assert ledger.exposure("cash") == 0


@given(
    st.lists(st.tuples(st.integers(1, 15), st.sampled_from("abc")), min_size=1, max_size=12),
    st.integers(0, 140),
    st.integers(1, 5),
    st.integers(1, 5),
)
@pytest.mark.parametrize("gamma", [1, 2, 3, None])
def test_planner_matches_exhaustive_common_ceiling(gamma, items, budget, n, d):
    charges = [Charge("cost", v * n, v * d, k) for v, k in items]
    selected = balanced_batch(charges, budget, gamma=gamma)
    assert tuple(sorted(set(selected))) == selected
    ledger = RobustLedger("task", {"cost": budget}, gamma)
    ledger.commit(ledger.reserve(charges[i] for i in selected))
    reachable = {k: {0} for k in "abc"}
    for v, k in items:
        reachable[k] |= {s + v for s in reachable[k]}
    best = 0
    for cap in set.union(*reachable.values()):
        totals = [max(v for v in possible if v <= cap) for possible in reachable.values()]
        if n * sum(totals) + d * sum(sorted(totals, reverse=True)[:gamma]) <= budget:
            best = max(best, sum(totals))
    assert sum(items[i][0] for i in selected) == best


def test_planner_limits_and_scope():
    x = Charge("cash", 1, 3, "x")
    for batch in (
        [],
        [x] * 1025,
        [x, Charge("cash", 1, 2, "y")],
        [x, Charge("data", 1, 3, "y")],
        [x, Charge("cash", 1000001, 3000003, "y")],
    ):
        with pytest.raises(ValueError):
            balanced_batch(batch, 10**10)
    for invalid in (-1, 0, True, 1.5):
        with pytest.raises(ValueError):
            balanced_batch([x], 50, gamma=invalid)
    assert balanced_batch([x], 10**10) == (0,)


def test_bound_fields_ignore_global_labels_and_empty_bindings():
    values = ValueStore()
    values.add(["A"], Label.USER)
    values.bind("pay", "account", [], Label.USER)
    values.bind("pay", "backup", ["A"], Label.INTERNAL)
    assert values.label_for("pay", "account", "A") == Label.UNTRUSTED
    assert values.label_for("pay", "backup", "a") == Label.UNTRUSTED
    assert values.label_for("pay", "backup", "A") == Label.INTERNAL
    assert values.label_for("pay", "backup", ["A"]) == Label.UNTRUSTED


def test_conformance_exit_status(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["agentshield", "conformance", "--json"])
    assert cli.main() == 0
    assert json.loads(capsys.readouterr().out)["passed"] == 6
    monkeypatch.setitem(conformance.CHECKS, "failure", lambda: False)
    monkeypatch.setitem(conformance.CHECKS, "broken", lambda: 1 / 0)
    assert cli.main() == 1
    report = json.loads(capsys.readouterr().out)
    assert report["checks"]["failure"] == "fail"
    assert report["checks"]["broken"] == "error"
