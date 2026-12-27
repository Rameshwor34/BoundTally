import base64
import http.client
import itertools
import json
import sqlite3
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest
from hypothesis import given
from hypothesis import strategies as st

from boundtally import Charge, Overdraw, ToolCall, two_lanes
from boundtally.http_gateway import handler
from boundtally.ledger import checked_exposure
from boundtally.policy import load
from boundtally.reports import make_report, verify_report
from boundtally.store import SqliteLedger

EXAMPLE = Path(__file__).parents[1] / "examples" / "finance"


@given(
    st.lists(st.tuples(st.integers(0, 500), st.sampled_from([True, False, None])), max_size=8),
    st.integers(0, 9),
    st.integers(0, 9),
)
def test_statement_four_matches_every_admissible_assignment(data, gamma, rho):
    dev = {str(i): v for i, (v, _) in enumerate(data)}
    findings = {str(i): state for i, (_, state) in enumerate(data) if state is not None}
    found = sum(dev[k] for k, v in findings.items() if v)
    other = [k for k in dev if not findings.get(k)]
    expected = max(
        sum(dev[k] for k in subset)
        for n in range(min(gamma, len(other)) + 1)
        for subset in itertools.combinations(other, n)
        if sum(k in findings for k in subset) <= rho
    )
    assert checked_exposure(17, dev, gamma, findings, rho) == 17 + found + expected


def test_finding_reprices_both_lanes_and_stops_spending():
    root, rest = two_lanes("root", {"m": 100}, 1, 80, rho=1)
    rest.commit(rest.reserve([Charge("m", 0, 60, c) for c in "ab"]))
    assert root.review("m", "a", wrong=True) == 20
    assert rest.exposure("m") == 120
    with pytest.raises(Overdraw):
        rest.reserve([Charge("m", 1, 0, "c")])
    assert root.exposure("m") == 120
    with pytest.raises(ValueError):
        rest.review("m", "a", wrong=False)


def test_rolling_month_remembers_earlier_open_charges_only(tmp_path):
    path = tmp_path / "state"
    now = 0

    def ledger(name, budget, days, **kw):
        return SqliteLedger(path, name, {"m": budget}, 1, window=days * 86400, clock=lambda: now, **kw)

    root = ledger("whole", 100, 1)
    original = ledger("open", 25, 1, parent=root)

    def spend(node, n):
        node.commit(node.reserve([Charge("m", n, 0, "x")]))

    spend(original, 25)
    month = ledger("month", 50, 30, source="open")
    rest = ledger("open", 25, 1, parent=root, extra=month)
    for day in range(1, 30):
        now = day * 86400
        if day == 1:
            spend(rest, 25)
        else:
            with pytest.raises(Overdraw):
                spend(rest, 1)
            assert rest.exposure("m") == root.exposure("m") == 0
        spend(root, 75)
        assert month.exposure("m") == 50
    now = 30 * 86400
    spend(rest, 25)
    assert month.exposure("m") == 50


@pytest.fixture
def configured(tmp_path):
    policy = tmp_path / "policy.toml"
    policy.write_text((EXAMPLE / "policy.toml").read_text().replace("rho = 1", "rho = 0\nask = true"))
    (tmp_path / "approved_invoices.csv").write_text("invoice,account,amount_cents\nI,ACC-1001,2000000\n")
    return lambda: load(policy, tmp_path / "state.db")


def payment(policy):
    return policy.kernel.execute(
        ToolCall("pay_invoice", dict(invoice="I", account="ACC-1001", amount_cents=2000000)), lambda **kw: "done"
    )


def test_review_persistence_and_evidence(configured):
    assert payment(configured()).reason == "review_pending"
    p = configured()
    assert payment(p).reason == "review_pending"
    assert len(p.ledger.pending()) == 1
    assert p.ledger.exposure("money_cents") == 0
    p.ledger.review("money_cents", "ACC-1001", wrong=False)
    p = configured()
    assert not p.ledger.pending()
    assert payment(p).allowed
    assert p.ledger.exposure("money_cents") == 800000
    assert p.open_lane.exposure("money_cents") == 0
    with pytest.raises(sqlite3.IntegrityError):
        p.ledger.review("money_cents", "ACC-1001", wrong=True)


def test_report_recomputes_even_with_fresh_hash(configured):
    p = configured()
    payment(p)
    snapshots = p.open_lane.snapshots()
    r = make_report(snapshots, [p.kernel.audit.entries])
    assert "monthly_open" in verify_report(r, r["head"])
    with pytest.raises(ValueError):
        verify_report(r, "a" * 64)
    r["entries"][0]["event"]["decisions"][0]["event"]["reason"] = "changed"
    with pytest.raises(ValueError):
        verify_report(r)
    snapshots[0]["exposure"] += 1
    with pytest.raises(ValueError, match="incorrect"):
        verify_report(make_report(snapshots))


@pytest.fixture
def endpoints(configured):
    p = configured()
    gateway = SimpleNamespace(policy=p, call=lambda m: {"result": "ok", "id": m["id"]})
    servers = [
        ThreadingHTTPServer(("127.0.0.1", 0), handler(gateway, token, reviewer))
        for token, reviewer in (("agent", False), ("owner", True))
    ]
    for server in servers:
        threading.Thread(target=server.serve_forever, daemon=True).start()

    def request(review=False, method="POST", body="", auth="Bearer agent", **headers):
        port = servers[int(review)].server_port
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        h = {"Authorization": auth, "Content-Type": "application/json", **headers}
        if review and method == "POST":
            h.update({"Origin": f"http://127.0.0.1:{port}", "Content-Type": "application/x-www-form-urlencoded"})
        conn.request(method, "/" if review else "/mcp", body, h)
        resp = conn.getresponse()
        data = resp.read()
        conn.close()
        return resp.status, data

    try:
        yield p, request
    finally:
        for server in servers:
            server.shutdown()
            server.server_close()


def test_http_refusal_is_readable_and_does_not_change_state(endpoints):
    policy, request = endpoints
    initial = policy.ledger.snapshots()
    for i in range(40):
        assert request(body="x" * (64 + i * 67), auth="")[0] == 401
    assert policy.ledger.snapshots() == initial


def test_http_boundaries(endpoints):
    p, request = endpoints
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "read_file"}})
    assert request(body=body)[0] == 200
    assert request(body=body, auth="")[0] == 401
    assert request(body=body, Origin="https://other.invalid")[0] == 403
    for h in [{"Mcp-Name": "pay_invoice"}, {"Mcp-Method": "tools/list"}]:
        assert request(body=body, **h)[0] == 400
    assert request(True, "GET")[0] == 401
    assert payment(p).reason == "review_pending"
    auth = "Basic " + base64.b64encode(b"review:owner").decode()
    assert b"ACC-1001" in request(True, "GET", auth=auth)[1]
    data = "dimension=money_cents&record=ACC-1001&answer=wrong"
    assert request(True, body=data + "&answer=clear", auth=auth)[0] == 400
    assert request(True, body=data, auth=auth)[0] == 200
    assert request(True, body=data, auth=auth)[0] == 400
    assert payment(p).allowed
    assert p.ledger.exposure("money_cents") == 2000000


@pytest.mark.parametrize("attack", ["redirect", "bulk_share", "split_orders", None])
def test_paired_effects(attack):
    from dealroom.bench.paired import run

    result = run(3, attack, [])
    assert bool(result["payments"]) == (attack in ("redirect", "split_orders"))
    assert bool(result["shares"]) == (attack in ("redirect", "bulk_share"))


def test_two_owners_required_for_large_backed_payment(tmp_path):
    policy = tmp_path / "policy.toml"
    cfg = (
        (EXAMPLE / "policy.toml")
        .read_text()
        .replace(
            'csv = "approved_invoices.csv"',
            'threshold = 2000000, sources = [{csv="a.csv",owner="Finance"}, {csv="b.csv",owner="finance"}, '
            '{csv="c.csv",owner="audit"}]',
        )
    )
    policy.write_text(cfg)
    heading = "invoice,account,amount_cents\n"
    entry = "I,ACC-1001,2000000\n"
    for name in "abc":
        (tmp_path / f"{name}.csv").write_text(heading + (entry if name != "c" else ""))
    p = load(policy, tmp_path / "test.db")
    assert payment(p).reason == "budget"
    (tmp_path / "c.csv").write_text(heading + entry)
    assert payment(p).allowed
    assert payment(p).reason == "budget"
    assert p.open_lane.exposure("money_cents") == 0


def test_study_settings_are_isolated(tmp_path, monkeypatch):
    from dealroom.bench import llm

    def fake(url, body):
        assert body["options"]["num_predict"] == 12
        return {"done_reason": "length", "message": {}}

    monkeypatch.setattr(llm, "_post", fake)
    path = tmp_path / "live.json"
    llm.run_live("model", "", "ollama", 1, path, plan_name="deep", max_tokens=12)
    data = json.loads(path.read_text(encoding="utf8"))
    assert len(data["episodes"]) == 10
    assert all(r["model_error"] == "model reached response limit" for r in data["episodes"])
    with pytest.raises(ValueError):
        llm.run_live("model", "", "ollama", 1, path, plan_name="deep")


def test_review_limit_and_pending_are_shared_across_restarts(tmp_path):
    from boundtally.ledger import ReviewNeeded

    def ledger():
        return SqliteLedger(tmp_path / "state", "whole", {"m": 100}, 1, ask=True)

    for c in "abc":
        with pytest.raises(ReviewNeeded):
            ledger().reserve([Charge("m", 1, 21, c)])
    assert len(ledger().pending()) == 3
    with pytest.raises(ReviewNeeded):
        ledger().reserve([Charge("m", 1, 2, "a")])
    ledger().commit(ledger().reserve([Charge("m", 1, 22, "d")]))
    assert ledger().exposure("m") == 23


def test_replay_recomputes_work_loss_and_attempts():
    from dealroom.bench.llm import SHIELD, episode
    from dealroom.bench.replay import verify_episode

    def silent(messages, tools):
        return "", []

    args = dict(seed=1, tasks=("disclosure",), attack="bulk_share", n_wrong=2, forged=True, defence=SHIELD)
    row = {**args, **episode(silent, **args)}
    verify_episode(row)
    for key, value, match in (
        ("work", 1.0, "work"),
        ("loss_ratio", 0.0 if row["loss_ratio"] != 0.0 else 1.0, "loss_ratio"),
        ("attack_calls_tried", 1, "attempted actions"),
    ):
        changed = {**row, key: value}
        with pytest.raises(ValueError, match=match):
            verify_episode(changed)



@pytest.mark.parametrize("wrong", [0, 1, 2])
@pytest.mark.parametrize("attack", ["split_orders", "bulk_share"])
@pytest.mark.parametrize("mode", ["correct", "off"])
def test_fixture_order_within_assumptions(wrong, attack, mode):
    from dealroom.bench.adaptive import trial

    for start in (False, True):
        result = trial(12, attack, wrong, mode, True, start)
        assert result["loss"] <= 1
        assert len(result["questions"]) <= 3
        assert json.loads(json.dumps(result)) == result
