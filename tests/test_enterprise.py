"""Use a dedicated disposable PostgreSQL database, never a deployment, for the integration tests."""

import hashlib
import json
import os
import socket
import sqlite3
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager

import pytest

pytest.importorskip("psycopg")
pytest.importorskip("fastapi")

import httpx
import jwt
import psycopg
import uvicorn
from cryptography.hazmat.primitives.asymmetric import rsa
from pydantic import ValidationError

from boundtally.audit import AuditLog
from boundtally.enterprise.authority import Authority, Identity, migrate, provision
from boundtally.enterprise.edge import Edge
from boundtally.enterprise.model import (
    DAY,
    Evidence,
    Fault,
    Intent,
    Limits,
    Record,
    Request,
    Rules,
    admit,
    balances,
    initial,
    price,
)
from boundtally.enterprise.server import authenticate, create_app
from boundtally.reports import verify_report


@contextmanager
def running_app(authority, cfg):
    # Exercise a real TCP connection, including Host routing, disconnects and restarts.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        url = "http://127.0.0.1:" + str(listener.getsockname()[1])
        app = create_app(authority, cfg, url)
        server = uvicorn.Server(uvicorn.Config(app, access_log=False, log_level="error", ws="none"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            until = time.monotonic() + 8
            while not server.started and thread.is_alive() and time.monotonic() < until:
                time.sleep(0.01)
            assert server.started
            with httpx.Client(base_url=url, trust_env=False, timeout=5) as client:
                yield client
        finally:
            server.should_exit = True
            thread.join(8)
            assert not thread.is_alive()


def req(n=1, amount=50, rev=1):
    return Request(
        operation=f"op{n}",
        revision=rev,
        intent=Intent(kind="payment", reference=f"inv{n}", recipient=f"payee{n}", amount=amount),
    )


def policy(**kw):
    lim = Limits(daily=100, monthly_open=120, open_pct=100)
    items = [Record(intent=req(i).intent, group=f"g{i}", version="v1", offline=True) for i in range(1, 6)]
    return Rules(money_cents=lim, records=lim, catalog=items, **kw)


@pytest.fixture(scope="session")
def database():
    owner = os.getenv("BOUNDTALLY_TEST_OWNER")
    runtime = os.getenv("BOUNDTALLY_TEST_DB")
    if not owner or not runtime:
        pytest.skip("requires a dedicated BoundTally test database")
    migrate(owner)
    return owner, runtime


@pytest.fixture
def org(database):
    owner, runtime = database
    tenant = "test_" + uuid.uuid4().hex
    provision(owner, tenant, policy())
    return Authority(runtime), lambda role: Identity(tenant, role, role)


def test_catalog_and_owners():
    rules = policy(two_sources_from=25)
    r = rules.catalog[0]
    e = Evidence(owner="Sales", version="v1", valid_from=0, expires=100, intent=r.intent)
    r.evidence.extend(
        [e, e.model_copy(update={"owner": "sales"}), e.model_copy(update={"owner": "finance", "version": "old"})]
    )
    assert not price(initial(rules), req(), 10)["backed"]
    r.evidence.append(e.model_copy(update={"owner": "finance"}))
    assert price(initial(rules), req(), 10)["backed"]
    assert not price(initial(rules), req(), 100)["backed"]
    assert not price(initial(rules), req(), 10, True)["backed"]
    with pytest.raises(Fault):
        price(initial(rules), req(amount=49), 10)
    with pytest.raises(ValidationError):
        req(amount=True)
    intent = Intent(reference="file-1", recipient="client", kind="file")
    rules.catalog.append(Record(intent=intent, group="legal", version="v2", records=74))
    file = Request(operation="send", revision=1, intent=intent)
    assert price(initial(rules), file, 10)["nominal"] == 74
    with pytest.raises(Fault):
        price(initial(rules), file, 10, True)
    with pytest.raises(ValidationError):
        Intent(**(intent.model_dump() | {"records": 0}))


def test_window_and_quota():
    s = initial(policy(quota=2))
    admit(s, req(), 1, "east", "batch")
    admit(s, req(2), 1, "west")
    assert [r["exposure"] for r in balances(s, 32 * DAY)][:3] == [100] * 3
    s["ops"]["op2"]["status"] = "confirmed"
    assert [r["exposure"] for r in balances(s, DAY + 1)][:3] == [50, 50, 100]
    with pytest.raises(Fault, match="quota"):
        admit(s, req(3), 33 * DAY, "west")
    s["ops"]["op2"]["status"] = "released"
    assert admit(s, req(3), 33 * DAY, "east") == "dispatching"


def test_rls_and_role(org, database):
    a, u = org
    with a.db(u("viewer")) as db:
        assert db.execute("SELECT tenant FROM organizations").fetchall() == [(u("viewer").tenant,)]
        with pytest.raises(psycopg.errors.InsufficientPrivilege), db.transaction():
            db.execute("DELETE FROM journal")
    with pytest.raises(Fault, match="unsafe database"):
        Authority(database[0]).snapshot(u("admin"))
    with pytest.raises(Fault):
        a.snapshot(u("gateway"))
    with pytest.raises(Fault):
        a.allocate(u("submitter"), [req()])
    with pytest.raises(Fault):
        a.export(u("admin"))


def test_atomic_admission(org):
    a, u = org
    calls = []

    def compete(i):
        try:
            return a.execute(
                Identity(u("admin").tenant, f"worker{i}", "gateway"), req(i), lambda r: calls.append(r) is None
            )["status"]
        except Fault as exc:
            return str(exc)

    a.execute(u("gateway"), req(1), lambda _: True)
    with ThreadPoolExecutor(4) as pool:
        out = list(pool.map(compete, [2, 3, 4, 5]))
    assert out.count("confirmed") == len(calls) == 1
    s = a.snapshot(u("viewer"))
    assert s["seq"] == 7 and s["counts"]["denied"] == 3 and s["balances"][0]["remaining"] == 0
    assert a.execute(
        Identity(u("viewer").tenant, "worker" + calls[0].operation[2:], "gateway"),
        calls[0],
        lambda _: pytest.fail("dispatched twice"),
    )["replayed"]
    with pytest.raises(Fault, match="key conflict"):
        a.execute(u("gateway"), req(1, 49), None)
    with pytest.raises(Fault, match="business reference"):
        a.execute(u("gateway"), req().model_copy(update={"operation": "new"}), None)
    with pytest.raises(Fault, match="budget"):
        a.allocate(u("gateway"), [req(5 if calls[0] != req(5) else 2)])


def test_lost_outcome_dispute_and_export(org):
    a, u = org

    def lost(_):
        raise TimeoutError

    assert a.execute(u("submitter"), req(), lost)["status"] == "unknown"
    s = Authority(a.dsn).snapshot(u("viewer"))
    assert s["unknown"][0]["actor"] == "submitter"
    assert s["balances"][0]["remaining"] == 50
    with pytest.raises(Fault):
        a.reconcile(u("admin"), "op1", False, "bank")
    a.reconcile(u("reconciler"), "op1", False, "bank-234")
    with pytest.raises(Fault):
        a.reconcile(u("reconciler"), "op1", True, "bank")
    a.execute(u("gateway"), req(2), lambda _: True)
    report = a.export(u("auditor"))
    assert "payee" not in json.dumps(report) and "inv2" not in json.dumps(report)
    assert "individual charges" in verify_report(report, report["head"])
    chain = AuditLog()
    for item in report["entries"]:
        event = item["event"]
        if "charge" in event:
            event["charge"]["nominal"] = 0
        chain.append(event)
    with pytest.raises(ValueError, match="inconsistent"):
        verify_report(dict(entries=chain.entries, head=chain.head))


def test_review_and_suspend(org):
    a, u = org
    rules = policy(questions=1, rho=0)
    rules.catalog[0] = rules.catalog[0].model_copy(update={"expected_pct": 0})
    assert a.activate(u("admin"), 1, rules, single_admin=True) == 2
    with pytest.raises(Fault):
        a.execute(u("gateway"), req(1, 45, 2), None)
    assert not a.snapshot(u("viewer"))["questions"]
    assert a.execute(u("gateway"), req(rev=2), None)["status"] == "review"
    s = a.snapshot(u("reviewer"))
    q = s["questions"][0]
    assert q["preview"]["wrong"][0]["exposure"] == 0
    a.review(u("reviewer"), q["key"], s["seq"], False, "ticket01")
    with pytest.raises(Fault):
        a.review(u("reviewer"), q["key"], s["seq"], True, "ticket02")
    a.execute(u("gateway"), req(rev=2), lambda _: True)
    assert a.snapshot(u("viewer"))["balances"][0]["exposure"] == 0
    a.activate(u("admin"), 2, rules, single_admin=True)
    assert a.snapshot(u("viewer"))["balances"][0]["exposure"] == 50
    with pytest.raises(Fault, match="refresh"):
        a.execute(u("gateway"), req(2, rev=2), None)
    a.activate(u("admin"), 3, suspended=True)
    with pytest.raises(Fault, match="paused"):
        a.allocate(u("gateway"), [req(2, rev=4)])


def test_atomic_batch_and_sync(org, tmp_path):
    a, u = org
    g = u("gateway")

    def issue(rs):
        return a.allocate(g, rs)

    with pytest.raises(Fault):
        issue([req(1), req(2), req(3)])
    assert not a.snapshot(u("viewer"))["operations"]
    edge = Edge.reserve(tmp_path / "edge.db", [req(), req(2)], issue)
    with pytest.raises(Fault):
        edge.execute(req(amount=45), None)
    assert edge.status()["deferred"]
    assert edge.execute(req(), lambda _: True) == "confirmed"
    with pytest.raises(Fault):
        edge.execute(req(), None)
    assert edge.status()["remaining"]["money_cents"] == 50

    def sync(k, v):
        return a.sync(g, k, v)

    with pytest.raises(Fault):
        a.sync(Identity(g.tenant, "else", "gateway"), edge.batch["id"], [])
    with pytest.raises(Fault):
        sync(edge.batch["id"], [dict(seq=2, operation="op1", status="confirmed")])
    with pytest.raises(TimeoutError):
        edge.settle(lambda *_: (_ for _ in ()).throw(TimeoutError()))
    with pytest.raises(Fault):
        edge.execute(req(2), None)
    receipt = Edge.recover(edge.path).settle(sync)
    assert edge.settle(sync) == receipt
    with pytest.raises(Fault):
        sync(edge.batch["id"], [])
    assert a.snapshot(u("viewer"))["balances"][0]["remaining"] == 50


def test_offline_reboot_and_clock(org, tmp_path, monkeypatch):
    a, u = org
    edge = Edge.reserve(tmp_path / "batch", [req(), req(2)], lambda rs: a.allocate(u("gateway"), rs))
    edge.wall -= 5
    with pytest.raises(Fault):
        edge.execute(req(), None)
    assert not edge.status()["usable"]
    cold = Edge.recover(edge.path)
    assert not cold.status()["usable"]
    with pytest.raises(Fault):
        cold.execute(req(2), None)
    cold.settle(lambda k, v: a.sync(u("gateway"), k, v))
    s = a.snapshot(u("viewer"))
    assert len(s["unknown"]) == 2 and s["balances"][1]["remaining"] == 0


def test_local_state_divergence(org, tmp_path):
    a, u = org
    edge = Edge.reserve(tmp_path / "batch", [req(), req(2)], lambda rs: a.allocate(u("gateway"), rs))
    edge.execute(req(), lambda _: False)
    with sqlite3.connect(edge.path) as db:
        db.execute("DELETE FROM entries")
    assert not edge.status()["usable"]
    with pytest.raises(Fault):
        edge.execute(req(2), None)
    with pytest.raises(Fault):
        edge.settle(None)


def test_identity_rotation():
    now = int(time.time())
    member = dict(tenant="A", actor="B", role="reviewer", subject="local", hashes=[hashlib.sha256(b"active").hexdigest()])
    cfg = {"members": [member]}
    assert authenticate("Bearer active", cfg).actor == "B"
    member["hashes"] = []
    with pytest.raises(Fault):
        authenticate("Bearer active", cfg)
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    cfg["identity"] = dict(public_key=key.public_key(), issuer="issuer", audience="shield")
    claims = dict(sub="local", organization="A", iat=now, exp=now + 60, iss="issuer", aud="shield")

    def signed(**kw):
        return authenticate("Bearer " + jwt.encode(claims | kw, key, algorithm="RS256"), cfg)

    assert signed().role == "reviewer"
    for bad in (dict(aud="other"), dict(organization="C"), dict(exp=now - 1)):
        with pytest.raises(Fault):
            signed(**bad)
    member["disabled"] = True
    with pytest.raises(Fault):
        signed()


def test_service(org, tmp_path):
    a, u = org
    cfg = tmp_path / "access.json"
    tenant = u("admin").tenant

    def configure(role):
        member = dict(tenant=tenant, actor="test", role=role, hashes=[hashlib.sha256(b"demo").hexdigest()])
        cfg.write_text(json.dumps(dict(members=[member], adapters={tenant: dict(simulation=True)}, synthetic=True)))

    configure("viewer")
    with running_app(a, cfg) as client:
        assert client.get("/api/state").status_code == 401
        client.headers.update({"Authorization": "Bearer demo"})
        assert client.get("/api/state").json()["tenant"] == tenant
        assert client.get("/api/state", headers={"Origin": "https://elsewhere.invalid"}).status_code == 403
        assert client.post("/api/execute", json=req().model_dump()).status_code == 403
        configure("submitter")
        assert client.post("/api/execute", json={}).status_code == 422
        assert client.post("/api/execute", json={"x": "a" * 530000}).status_code == 413
        assert (
            client.post("/api/execute", content='{"a":1,"a":1}', headers={"content-type": "application/json"}).status_code
            == 400
        )
        ver = "2026-07-28"
        params = {
            "name": "submit_effect",
            "arguments": req().model_dump(),
            "_meta": {"io.modelcontextprotocol/protocolVersion": ver},
        }
        body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": params}
        headers = {"Mcp-Method": "tools/call", "Mcp-Name": "submit_effect", "MCP-Protocol-Version": ver}
        assert client.post("/mcp", json=body).status_code == 400
        assert client.post("/mcp", json=body, headers=headers | {"Mcp-Name": "other"}).status_code == 400
        assert client.post("/mcp", json=body, headers=headers).json()["result"]["isError"] is False
        assert client.post("/api/execute", json=req().model_dump()).json()["replayed"]
        configure("viewer")
        assert client.get("/api/state").json()["metrics"]["requests"] > 1


def test_record_scope_is_enforced_before_review_or_offline_spend(org):
    a, u = org
    rules = policy(questions=1)
    r = rules.catalog[0]
    rules.catalog[0] = r.model_copy(update=dict(actors=["east"], expected_pct=10))
    a.activate(u("admin"), 1, rules, single_admin=True)
    with pytest.raises(Fault, match="scope"):
        a.execute(u("gateway"), req(rev=2), None)
    with pytest.raises(Fault, match="scope"):
        a.allocate(u("gateway"), [req(rev=2)])
    assert not a.snapshot(u("viewer"))["questions"]
    good = Identity(u("viewer").tenant, "east", "gateway")
    batch = a.allocate(good, [req(rev=2)])
    assert batch["items"]["op1"]["amount"] == 50
    with pytest.raises(Fault, match="different actor"):
        a.execute(u("submitter"), req(rev=2), None)
    rules.catalog[0] = r.model_copy(update=dict(starts=1, ends=150))
    assert price(initial(rules), req(), 100)["nominal"] == 50
    with pytest.raises(Fault, match="execution window"):
        price(initial(rules), req(), 100, True)
    with pytest.raises(Fault, match="execution window"):
        price(initial(rules), req(), 150)


def test_differential_ledger(org, tmp_path):
    from boundtally import Charge, Overdraw, RobustLedger
    from boundtally.store import SqliteLedger

    a, u = org
    lim = Limits(daily=280, monthly_open=280, open_pct=100)
    catalog = [
        Record(intent=req(i).intent, group="team" + str(i % 4), version="A", expected_pct=20 + i) for i in range(1, 18)
    ]
    rules = Rules(money_cents=lim, records=lim, catalog=catalog)
    a.activate(u("admin"), 1, rules, single_admin=True)
    dim = "money_cents"
    mem = RobustLedger("day", {dim: 280}, 2)
    sql = SqliteLedger(tmp_path / "ledger.db", "day", {dim: 280}, 2)
    outcomes = set()
    for i, r in enumerate(catalog, 1):
        base = (50 * r.expected_pct + 99) // 100
        charge = Charge(dim, base, 50 - base, r.group)
        accepted = []
        for ledger in (mem, sql):
            try:
                ledger.commit(ledger.reserve([charge]))
                accepted.append(True)
            except Overdraw:
                accepted.append(False)
        try:
            a.execute(u("gateway"), req(i, rev=2), lambda _: True)
            accepted.append(True)
        except Fault as exc:
            assert "budget" in str(exc)
            accepted.append(False)
        assert len(set(accepted)) == 1
        outcomes.add(accepted[0])
        assert mem.exposure(dim) == sql.exposure(dim) == a.snapshot(u("viewer"))["balances"][0]["exposure"]
    assert outcomes == {True, False}


def test_journal_and_state_rollback(org, monkeypatch):
    a, u = org
    a.execute(u("gateway"), req(), lambda _: True)
    before = a.snapshot(u("viewer"))
    execute = psycopg.Connection.execute

    def intercept(self, query, *args, **kwargs):
        if str(query).startswith("UPDATE organizations"):
            raise RuntimeError("write interrupted")
        return execute(self, query, *args, **kwargs)

    monkeypatch.setattr(psycopg.Connection, "execute", intercept)
    with pytest.raises(RuntimeError, match="interrupted"):
        a.execute(u("gateway"), req(2), lambda _: True)
    after = a.snapshot(u("viewer"))
    assert before["head"] == after["head"] and before["operations"] == after["operations"]
    assert verify_report(a.export(u("auditor")))


def test_gateway_over_http_and_concurrent_review(org, tmp_path):
    from boundtally.enterprise.edge import Remote

    a, u = org
    rules = policy(questions=1, rho=0)
    rules.catalog[2] = rules.catalog[2].model_copy(update={"expected_pct": 10})
    a.activate(u("admin"), 1, rules, single_admin=True)
    tenant = u("admin").tenant
    members = [
        dict(tenant=tenant, actor=role, role=role, hashes=[hashlib.sha256(role.encode()).hexdigest()])
        for role in ("reviewer", "gateway", "submitter")
    ]
    cfg = tmp_path / "access.json"
    cfg.write_text(json.dumps(dict(members=members, synthetic=True, adapters={tenant: dict(simulation=True)})))
    with running_app(a, cfg) as client:
        remote = Remote(str(client.base_url), "gateway")
        item = req(rev=2)
        edge = remote.reserve(tmp_path / "edge.sqlite", [item, req(2, rev=2)])
        assert edge.execute(item, lambda _: True) == "confirmed"
        assert remote.sync(edge) == remote.sync(Edge.recover(edge.path))
        remote.close()
        client.headers.update({"authorization": "Bearer submitter"})
        assert client.post("/api/execute", json=req(3, rev=2).model_dump()).json()["status"] == "review"
        client.headers.update({"authorization": "Bearer reviewer"})

        def get_question():
            state = client.get("/api/state").json()
            q = state["questions"][0]
            return dict(key=q["key"], seq=state["seq"], wrong=False, basis="ticket07", checkpoint=q["checkpoint"])

        assert client.post("/api/review", json=get_question() | {"checkpoint": "0" * 64}).status_code == 409
        question = get_question()
        assert client.post("/api/review", json=question).status_code == 200
        assert client.post("/api/review", json=question).status_code == 409
        assert not client.get("/api/state").json()["questions"]


def test_revoked_admission_retains_grant(org, tmp_path):
    a, u = org
    g = u("gateway")
    edge = Edge.reserve(tmp_path / "grant.db", [req()], lambda items: a.allocate(g, items))
    a.activate(u("admin"), 1, suspended=True)
    assert a.snapshot(u("viewer"))["balances"][0]["reserved"] == 50
    assert edge.execute(req(), lambda _: True) == "confirmed"
    edge.settle(lambda grant, entries: a.sync(g, grant, entries))
    assert a.snapshot(u("viewer"))["balances"][0]["exposure"] == 50
    with pytest.raises(Fault):
        a.allocate(g, [req(2, rev=2)])


def test_actual_hub_outage_and_return(org, tmp_path):
    from boundtally.enterprise.edge import Remote

    a, u = org
    cfg = tmp_path / "membership.json"
    cfg.write_text(
        json.dumps(
            {
                "members": [
                    dict(
                        tenant=u("gateway").tenant,
                        actor="gateway",
                        role="gateway",
                        hashes=[hashlib.sha256(b"fixture").hexdigest()],
                    )
                ]
            }
        )
    )
    with running_app(a, cfg) as client:
        remote = Remote(str(client.base_url), "fixture")
        assert remote.client.get("/api/ready").json()["ready"]
        edge = remote.reserve(tmp_path / "requests.db", [req(1), req(2)])
    # Nothing is listening on the original TCP port.
    with pytest.raises(httpx.TransportError):
        remote.client.get("/api/ready", timeout=3)
    calls = []

    def dispatch(r):
        calls.append(r.operation)
        return True

    assert edge.execute(req(), dispatch) == "confirmed"
    with pytest.raises(Fault):
        edge.execute(req(3), dispatch)
    with pytest.raises(Fault):
        edge.execute(req(), dispatch)
    with pytest.raises(httpx.TransportError):
        remote.sync(edge)
    remote.close()
    assert calls == ["op1"]
    assert a.snapshot(u("viewer"))["balances"][0]["reserved"] == 100
    with running_app(Authority(a.dsn), cfg) as client:
        remote = Remote(str(client.base_url), "fixture")
        recovered = Edge.recover(edge.path)
        assert remote.sync(recovered) == remote.sync(recovered)
        remote.close()
    row = a.snapshot(u("viewer"))["balances"][0]
    assert row["reserved"] == 0 and row["remaining"] == 50


def test_store_detects_partial_restore(org):
    a, u = org
    a.execute(u("gateway"), req(), lambda _: True)
    with a.db(u("admin")) as db:
        db.execute("UPDATE organizations SET state=jsonb_set(state,'{ops}','{}') WHERE tenant=%s", (u("admin").tenant,))
    with pytest.raises(Fault, match="differs"):
        a.snapshot(u("viewer"))
    with pytest.raises(Fault, match="differs"):
        a.execute(u("gateway"), req(2), lambda _: True)


def test_gateway_origin():
    from boundtally.enterprise.edge import Remote

    for url in ("http://other.invalid", "http://127.0.0.1:80" + "@other.invalid", "https://host/sub", "https://host?q=1"):
        with pytest.raises(ValueError):
            Remote(url, "fixture")


def test_busy_tenant_does_not_exhaust_another(org, database, tmp_path):
    a, u = org
    first = u("viewer").tenant
    second = "other_" + uuid.uuid4().hex
    provision(database[0], second, policy())
    cfg = tmp_path / "members.json"
    cfg.write_text(
        json.dumps(
            {
                "members": [
                    dict(tenant=name, actor="viewer", role="viewer", hashes=[hashlib.sha256(name.encode()).hexdigest()])
                    for name in (first, second)
                ]
            }
        )
    )
    ready = threading.Barrier(9, timeout=8)
    release = threading.Event()

    class Hold(Authority):
        def snapshot(self, who):
            if who.tenant == first:
                ready.wait()
                if not release.wait(10):
                    raise TimeoutError()
            return super().snapshot(who)

    with running_app(Hold(a.dsn), cfg) as client, ThreadPoolExecutor(8) as callers:

        def fetch(name):
            return client.get("/api/state", headers={"Authorization": "Bearer " + name}).status_code

        pending = [callers.submit(fetch, first) for _ in range(8)]
        try:
            ready.wait()
            assert fetch(first) == 429
            assert fetch(second) == 200
        finally:
            release.set()
        assert [f.result() for f in pending] == [200] * 8


def test_simulated_expiry_during_reservation(org, tmp_path, monkeypatch):
    from boundtally.enterprise import edge

    a, u = org
    timer = [11.0]
    monkeypatch.setattr(edge, "elapsed", lambda: timer[0])

    def slow_issue(items):
        issued = a.allocate(u("gateway"), items)
        timer[0] += issued["expires"] - issued["issued"]
        return issued

    batch = Edge.reserve(tmp_path / "delayed.db", [req()], slow_issue)
    with pytest.raises(Fault, match="ended"):
        batch.execute(req(), lambda _: pytest.fail("expired authority was used"))
    assert not batch.status()["usable"]
    assert a.snapshot(u("viewer"))["balances"][0]["reserved"] == 50
    batch.settle(lambda k, v: a.sync(u("gateway"), k, v))
    assert a.snapshot(u("viewer"))["balances"][0]["reserved"] == 0


def test_pool_reuse_after_commit_and_rollback(org, database):
    first, u = org
    second = "pool_" + uuid.uuid4().hex
    provision(database[0], second, policy())
    other = Identity(second, "viewer", "viewer")
    with Authority.pooled(first.dsn, 1) as a:
        a.execute(u("gateway"), req(), lambda _: True)
        with a.db(u("viewer")) as conn:
            pid = conn.info.backend_pid
        with pytest.raises(psycopg.errors.DivisionByZero), a.db(u("admin")) as conn:
            conn.execute("SELECT 1/0")
        with a.pool.connection() as conn:
            assert conn.info.backend_pid == pid
            assert conn.execute("SELECT count(*) FROM organizations").fetchone() == (0,)
            assert conn.execute("SELECT count(*) FROM journal").fetchone() == (0,)
        with a.db(other) as conn:
            assert conn.info.backend_pid == pid
            assert conn.execute("SELECT tenant FROM organizations").fetchall() == [(second,)]
        assert not a.snapshot(other)["operations"]
        assert verify_report(a.export(u("auditor")))
        assert a.snapshot(u("viewer"))["balances"][0]["remaining"] == 50
    assert a.pool.closed


def test_checkpoint_verification(org, tmp_path):
    from boundtally.enterprise.checkpoint import capture, save, verify

    a, u = org
    tenants = [u("admin").tenant]
    path = tmp_path / "checkpoint.json"
    save(path, capture(a, tenants))
    verify(a, tenants, path)
    a.execute(u("gateway"), req(), lambda _: True)
    with pytest.raises(Fault, match="mismatch"):
        verify(a, tenants, path)
    with pytest.raises(FileExistsError):
        save(path, capture(a, tenants))
    with pytest.raises(ValueError):
        capture(a, tenants * 2)
    with pytest.raises(Fault):
        a.verified_state(u("viewer"))


def test_checkpoint_detects_db_rollback(org, database):
    a, u = org
    viewer = u("viewer")
    a.execute(u("gateway"), req(), lambda _: True)
    with a.db(viewer) as db:
        old = db.execute("SELECT state FROM organizations").fetchone()[0]
    a.execute(u("gateway"), req(2), lambda _: True)
    with a.db(viewer) as db:
        db.execute("UPDATE organizations SET state=%s WHERE tenant=%s", (psycopg.types.json.Jsonb(old), viewer.tenant))
    with pytest.raises(Fault, match="incomplete"):
        a.export(u("auditor"))


def test_access_validation_and_redaction(tmp_path):
    from boundtally.enterprise.config import check_url, read_config

    path = tmp_path / "config.json"
    dummy = hashlib.sha256(b"example").hexdigest()
    member = {"tenant": "Test", "actor": "review", "role": "reviewer", "hashes": [dummy]}
    good = {"members": [member], "synthetic": True, "adapters": {"Test": {"simulation": True}}}
    path.write_text(json.dumps(good))
    assert read_config(path)["synthetic"]
    for invalid in [
        {"members": [member, member | {"actor": "duplicate"}]},
        {"members": [member | {"hashes": [hashlib.sha256(b"").hexdigest()]}]},
        {"members": [member | {"role": "unassigned"}]},
        {"members": [member | {"disabled": "false"}]},
        {"members": [member | {"subject": "missing-issuer"}]},
        {"members": [member], "adapters": {"Test": {"simulation": True}}},
        good | {"adapters": {"Test": {"url": "https://adapter.invalid", "token": dummy}}},
        {"members": [member], "adapters": {"Test": {"url": "http://adapter.invalid", "token": dummy}}},
    ]:
        path.write_text(json.dumps(invalid))
        with pytest.raises(ValueError) as event:
            read_config(path)
        assert dummy not in str(event.value)
    path.write_text('{"members":[],"members":[]}')
    with pytest.raises(ValueError):
        read_config(path)
    for url in ("http://public.invalid", "https://user@site.invalid", "https://user.invalid/path"):
        with pytest.raises(ValueError):
            check_url(url, origin=True)
    assert check_url("http://127.0.0.1:90", origin=True) == "127.0.0.1:90"


def test_service_refuses_invalid_reload_and_recovers(org, tmp_path):
    a, u = org
    path = tmp_path / "access.json"
    credential = "example-rotation"
    member = dict(
        tenant=u("viewer").tenant, role="viewer", actor="viewer", hashes=[hashlib.sha256(credential.encode()).hexdigest()]
    )
    valid = json.dumps(dict(members=[member]))
    path.write_text(valid)
    with running_app(a, path) as client:
        client.headers.update({"Authorization": "Bearer " + credential})
        assert client.get("/api/ready").status_code == 200
        path.write_text("{")
        assert client.get("/api/ready").status_code == 503
        path.write_text(valid)
        assert client.get("/api/ready").status_code == 200
        path.write_text(json.dumps(dict(members=[member | dict(disabled=True)])))
        assert client.get("/api/ready").status_code == 401


def test_mounted_database_file(tmp_path, monkeypatch):
    from boundtally.enterprise.config import database_source

    source = tmp_path / "database"
    source.write_text("dbname=test\n")
    monkeypatch.delenv("BOUNDTALLY_DATABASE", raising=False)
    monkeypatch.setenv("BOUNDTALLY_DATABASE_FILE", str(source))
    assert database_source() == "dbname=test"
    monkeypatch.setenv("BOUNDTALLY_DATABASE", "dbname=other")
    with pytest.raises(ValueError):
        database_source()


def test_legacy_inline_catalog_moves_without_checkpoint_change(org):
    from boundtally.enterprise.checkpoint import capture

    a, u = org
    view = u("viewer")
    a.execute(u("submitter"), req(), lambda _: True)
    checkpoint = capture(a, [view.tenant])
    with a.db(view) as db:
        db.execute(
            """UPDATE organizations SET state=state||jsonb_build_object('rules',policy),
                     policy=NULL WHERE tenant=%s""",
            (view.tenant,),
        )
    assert capture(a, [view.tenant]) == checkpoint
    with pytest.raises(Fault):
        a.execute(u("submitter"), req(2, 49), None)
    with a.db(view) as db:
        state, policy_value = db.execute("SELECT state,policy FROM organizations").fetchone()
        assert "rules" not in state and policy_value == policy().model_dump()
    assert a.snapshot(view)["balances"][0]["remaining"] == 50
    assert verify_report(a.export(u("auditor")))


def test_checkpoint_still_covers_separate_policy(org):
    a, u = org
    viewer = u("viewer")
    a.execute(u("gateway"), req(), lambda _: True)
    with a.db(viewer) as db:
        db.execute(
            """UPDATE organizations SET policy=jsonb_set(policy,'{quota}','5000')
                     WHERE tenant=%s""",
            (viewer.tenant,),
        )
    with pytest.raises(Fault, match="differs from journal"):
        a.snapshot(viewer)


def test_provision_only_creates_once_and_redacts_dsn(database, tmp_path, capsys):
    from boundtally.enterprise.admin import main

    tenant = "T" + uuid.uuid4().hex
    policy = "examples/finance/enterprise-policy.json"
    owner = tmp_path / "owner"
    owner.write_text(database[0])
    main(["check", policy])
    main(["migrate", "--owner-file", str(owner)])
    args = ["provision", "--owner-file", str(owner), "--tenant", tenant, policy]
    main(args)
    with pytest.raises(SystemExit) as stop:
        main(args)
    assert stop.value.code == 1
    err = capsys.readouterr().err
    assert "already exists" in err and database[0] not in err
    a = Authority(database[1])
    s = a.snapshot(Identity(tenant, "admin", "admin"))
    assert s["revision"] == 1 and len(s["rules"]["catalog"]) == 2
    assert not s["operations"]


def test_read_only_change_preview_bound_to_the_reviewed_snapshot(org, tmp_path):
    a, u = org
    admin = u("admin")
    a.execute(u("submitter"), req(), lambda _: True)
    original = a.snapshot(admin)
    rules = policy()
    rules.catalog.pop()
    rules = rules.model_copy(update={"money_cents": Limits(daily=40, monthly_open=120, open_pct=100)})
    with pytest.raises(Fault, match="permission"):
        a.preview_policy(u("viewer"), 1, rules)
    preview = a.preview_policy(admin, 1, rules)
    assert preview["catalog"] == {"added": 0, "changed": 0, "removed": 1}
    assert preview["before"][0]["remaining"] == 50
    assert preview["after"][0]["remaining"] == -10
    assert "payee1" not in json.dumps(preview)
    assert a.snapshot(admin)["head"] == original["head"]
    with pytest.raises(Fault, match="preview changed"):
        a.activate(admin, 1, policy(), checkpoint=preview["checkpoint"], single_admin=True)
    assert a.snapshot(admin)["revision"] == 1
    preview = a.preview_policy(admin, 1, rules)
    a.execute(u("submitter"), req(2), lambda _: True)
    with pytest.raises(Fault, match="preview changed"):
        a.activate(admin, 1, rules, checkpoint=preview["checkpoint"], single_admin=True)
    latest = a.preview_policy(admin, 1, rules)
    assert a.activate(admin, 1, rules, checkpoint=latest["checkpoint"], single_admin=True) == 2
    assert a.snapshot(admin)["balances"] == latest["after"]


def test_admin_preview_endpoint(org, tmp_path):
    a, u = org
    cfg = tmp_path / "access.json"
    tenant = u("admin").tenant
    member = dict(tenant=tenant, actor="test", role="admin", hashes=[hashlib.sha256(b"demo").hexdigest()])
    cfg.write_text(json.dumps(dict(members=[member], adapters={tenant: dict(simulation=True)}, synthetic=True)))
    with running_app(a, cfg) as client:
        body = {"revision": 1, "rules": policy().model_dump()}
        del body["rules"]["quota"]
        url = "/api/policy/preview"
        assert client.post(url, json=body).status_code == 401
        client.headers.update({"Authorization": "Bearer demo"})
        assert client.post(url, json={"revision": 1}).status_code == 422
        info = client.post(url, json=body).json()
        assert info["effective_rules"]["quota"] == 1000
        assert len(info["after"]) == 6
        assert client.get("/api/state").json()["seq"] == 0
        assert client.post("/api/policy", json=body | {"checkpoint": info["checkpoint"]}).status_code == 200
        assert client.post(url, json=body).status_code == 409


def test_batch_budget_admission_is_indivisible_and_role_limited(org):
    a, u = org
    called = []

    def adapter(batch, rows):
        called.append(batch)
        return {r.operation: True for r in rows}

    for items, message in [
        ([], "1 to 25"), ([req(i) for i in range(26)], "1 to 25"),
        ([req(), req()], "duplicate"),
        ([req(), req(2), req(3)], "budget exceeded"),
        ([req(), req(2, amount=35)], "trusted record"),
        ([req(), req(2, rev=2)], "refresh policy"),
    ]:
        with pytest.raises(Fault, match=message):
            a.execute_batch(u("gateway"), items, adapter)
    with pytest.raises(Fault, match="permission"):
        a.execute_batch(u("viewer"), [req()], adapter)
    assert called == []
    view = a.snapshot(u("admin"))
    assert not view["operations"] and view["balances"][0]["remaining"] == 100
    assert all(e["denied"] for e in view["events"])
    a.activate(u("admin"), 1, suspended=True)
    with pytest.raises(Fault, match="paused"):
        a.execute_batch(u("gateway"), [req(rev=2)], adapter)
    assert not called


def test_batch_concurrent_retries_change_no_rights(org):
    a, u = org
    seen = []
    requests = [req(), req(2)]

    def adapter(batch, items):
        seen.append(batch)
        snapshot = a.snapshot(u("viewer"))
        assert snapshot["balances"][0]["remaining"] == 0
        assert all(op["status"] == "dispatching" for op in snapshot["operations"])
        return {r.operation: True for r in items}

    def submit(_):
        return a.execute_batch(u("gateway"), requests, adapter)

    with ThreadPoolExecutor(6) as workers:
        outcomes = list(workers.map(submit, range(10)))
    assert len(seen) == 1 and sum(not r["replayed"] for r in outcomes) == 1
    assert all(r["batch"] == seen[0] for r in outcomes)
    assert submit(0)["statuses"] == {"op1": "confirmed", "op2": "confirmed"}
    assert a.execute(u("gateway"), req(), lambda _: seen.append("bad"))["replayed"]
    for who, group in [
        (u("submitter"), requests), (u("gateway"), requests[::-1]), (u("gateway"), [req()]),
        (u("gateway"), [req(), req(3)]), (u("gateway"), [req(amount=10), req(2)]),
    ]:
        with pytest.raises(Fault, match="conflicting"):
            a.execute_batch(who, group, adapter)
    assert len(seen) == 1
    assert verify_report(a.export(u("auditor")))


@pytest.mark.parametrize("response", [None, {"op1": True}, {"op1": 1, "op2": True}, {"unexpected": True}, "error"])
def test_unknown_batch_outcomes_keep_all_charges(org, response):
    a, u = org

    def dispatch(batch, requests):
        if response == "error":
            raise TimeoutError
        return response

    result = a.execute_batch(u("submitter"), [req(), req(2)], dispatch)
    assert result["statuses"] == {"op1": "unknown", "op2": "unknown"}
    assert a.snapshot(u("viewer"))["balances"][0]["remaining"] == 0
    assert a.execute_batch(u("submitter"), [req(), req(2)], lambda *_: pytest.fail("repeated"))["replayed"]
    a.reconcile(u("reconciler"), "op1", False, "confirmed-absent")
    a.reconcile(u("reconciler"), "op2", True, "confirmed-posted")
    assert a.snapshot(u("viewer"))["balances"][0]["remaining"] == 50


def test_batch_mixed_outcomes_and_review(org):
    a, u = org
    rules = policy(questions=2, review_pct=10)
    edited = rules.catalog[1].model_copy(update={"expected_pct": 20})
    rules.catalog[1] = edited
    a.activate(u("admin"), 1, rules, single_admin=True)
    group = [req(rev=2), req(2, rev=2)]
    held = a.execute_batch(u("gateway"), group, lambda *_: pytest.fail("premature dispatch"))
    assert held["review_at"] == 2 and not held["statuses"]
    assert not a.snapshot(u("viewer"))["operations"]
    a.activate(u("admin"), 2, policy(), single_admin=True)
    response = a.execute_batch(
        u("gateway"), [req(rev=3), req(2, rev=3)], lambda *_: {"op1": True, "op2": False}
    )
    assert response["statuses"] == {"op1": "confirmed", "op2": "unknown"}
    assert len(a.snapshot(u("viewer"))["unknown"]) == 1


def test_batch_adapter_requires_explicit_endpoint_and_checks_response(monkeypatch):
    from boundtally.enterprise.config import Adapter
    from boundtally.enterprise.server import connector

    who = Identity("A", "edge", "gateway")
    base = {"url": "https://stub.invalid/one", "token": "demo"}
    for invalid in ("https://other.invalid/batch", "http://stub.invalid/batch", base["url"]):
        with pytest.raises(ValidationError):
            Adapter(**base, batch_url=invalid)
    cfg = {"adapters": {"A": base}}
    with pytest.raises(Fault, match="does not support batch"):
        connector(cfg, who, batch=True)
    base["batch_url"] = "https://stub.invalid/batch"
    reply = {"batch": "other", "confirmed": {"op1": True}}
    old = httpx.Client

    def transport(request):
        assert str(request.url) == base["batch_url"]
        assert request.headers["Idempotency-Key"] == "plan"
        assert json.loads(request.content)["requests"] == [req().model_dump()]
        return httpx.Response(200, json=reply)

    monkeypatch.setattr(httpx, "Client", lambda **kw: old(transport=httpx.MockTransport(transport), **kw))
    send = connector(cfg, who, batch=True)
    assert send("plan", [req()]) is None
    reply["batch"] = "plan"
    assert send("plan", [req()]) == {"op1": True}


def test_batch_http_and_replay(org, tmp_path):
    a, u = org
    cfg = tmp_path / "access.json"
    tenant = u("admin").tenant
    member = dict(tenant=tenant, actor="test", role="submitter", hashes=[hashlib.sha256(b"demo").hexdigest()])
    cfg.write_text(json.dumps(dict(members=[member], adapters={tenant: dict(simulation=True)}, synthetic=True)))
    with running_app(a, cfg) as client:
        url = "/api/execute/batch"
        body = [req().model_dump(), req(2).model_dump()]
        assert client.post(url, json=body).status_code == 401
        client.headers.update({"Authorization": "Bearer demo"})
        assert client.post(url, json=[]).status_code == 422
        assert client.post(url, json=body + [req(3).model_dump()]).status_code == 409
        result = client.post(url, json=body).json()
        assert result["statuses"] == {"op1": "confirmed", "op2": "confirmed"}
        assert client.post(url, json=body).json() == result | {"replayed": True}


def test_batch_threshold_can_depend_on_earlier_proposals(org):
    a, u = org
    rules = policy(questions=2, review_pct=30)
    for i in range(2):
        rules.catalog[i] = rules.catalog[i].model_copy(update={"group": "shared", "expected_pct": 60})
    a.activate(u("admin"), 1, rules, single_admin=True)
    group = [req(rev=2), req(2, rev=2)]
    for request in group:
        state = initial(rules)
        state["revision"] = 2
        assert admit(state, request, 100, "gateway") == "dispatching"
    held = a.execute_batch(u("gateway"), group, lambda *_: pytest.fail("unexpected dispatch"))
    assert held["review_at"] == 2 and held["statuses"] == {}
    state = a.snapshot(u("admin"))
    assert not state["operations"] and len(state["questions"]) == 1
    assert state["balances"][0]["remaining"] == 100
    q = state["questions"][0]
    assert q["projected"] == 40 and q["batch"] == held["batch"]
    with pytest.raises(Fault, match="review pending"):
        a.execute_batch(u("gateway"), group, lambda *_: pytest.fail("unexpected dispatch"))
    view = a.snapshot(u("reviewer"))
    q = view["questions"][0]
    a.review(u("reviewer"), q["key"], view["seq"], False, "checked", q["checkpoint"])
    result = a.execute_batch(u("gateway"), group, lambda _, rows: {r.operation: True for r in rows})
    assert result["statuses"] == {"op1": "confirmed", "op2": "confirmed"}


def proposal(authority, who, admins, rules, revision=1, suspended=None):
    preview = authority.preview_policy(who, revision, rules, suspended)
    return authority.propose_policy(
        who, admins, revision=revision, rules=rules, suspended=suspended, checkpoint=preview["checkpoint"]
    )


def decision(view, approve=True):
    return dict(proposal=view["id"], checkpoint=view["checkpoint"], approve=approve)


def test_dual_administration_persists_and_serializes_decisions(org):
    a, u = org
    first = u("admin")
    second = Identity(first.tenant, "finance", "admin")
    third = Identity(first.tenant, "risk", "admin")
    admins = {p.actor: None for p in (first, second, third)}
    rules = policy(gamma=3)
    with pytest.raises(Fault, match="second administrator"):
        a.activate(first, 1, rules)
    token = proposal(a, first, admins, rules)
    assert a.snapshot(u("viewer"))["pending_policy"] is None
    view = a.snapshot(first, admins=admins)
    assert view["revision"] == 1 and view["rules"]["gamma"] == 2
    assert view["pending_policy"]["id"] == token["proposal"]
    assert not view["pending_policy"]["can_approve"]
    with pytest.raises(Fault, match="different administrator"):
        a.decide_policy(first, admins, **decision(view["pending_policy"]))
    other = Authority(a.dsn)
    snapshots = [other.snapshot(p, admins=admins)["pending_policy"] for p in (second, third)]
    assert all(v["can_approve"] for v in snapshots)
    assert snapshots[0]["checkpoint"] != snapshots[1]["checkpoint"]

    def approve(pair):
        person, review = pair
        try:
            return other.decide_policy(person, admins, **decision(review))["revision"]
        except Fault as err:
            assert "no longer pending" in str(err)
            return None

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(approve, zip([second, third], snapshots, strict=True)))
    assert results.count(2) == results.count(None) == 1
    data = a.snapshot(first, admins=admins)
    assert data["revision"] == 2 and data["rules"] == rules.model_dump()
    assert data["pending_policy"] is None
    assert data["counts"]["policy_approve"] == 1
    assert "payee1" not in json.dumps(data["events"])
    assert data["events"][1]["detail"]["proposer"] == first.actor
    verified, _ = a.verified_state(u("auditor"))
    assert verified["revision"] == 2


def test_dual_control_reservation_invalidates_projection_and_pause_cancels(org):
    a, u = org
    first = u("admin")
    second = Identity(first.tenant, "checker", "admin")
    admins = {"admin": None, "checker": None}

    def review():
        return a.snapshot(second, admins=admins)["pending_policy"]

    first_id = proposal(a, first, admins, policy(gamma=3))["proposal"]
    old = review()
    assert old["can_approve"]
    a.allocate(u("gateway"), [req()])
    with pytest.raises(Fault, match="review changed"):
        a.decide_policy(second, admins, **decision(old))
    assert not review()["can_approve"]
    with pytest.raises(Fault, match="impact changed"):
        a.decide_policy(second, admins, **decision(review()))
    replacement = proposal(a, first, admins, policy(gamma=3))
    assert replacement["proposal"] != first_id
    assert review()["can_approve"]
    pending = review()
    assert a.activate(second, 1, suspended=True) == 2
    assert a.snapshot(first)["suspended"] and review() is None
    with pytest.raises(Fault, match="no longer pending"):
        a.decide_policy(second, admins, **decision(pending))
    with pytest.raises(Fault, match="second administrator"):
        a.activate(first, 2, suspended=False)
    with pytest.raises(Fault, match="second administrator"):
        a.activate(first, 2, policy(), suspended=True)
    proposal(a, first, admins, None, 2, False)
    a.decide_policy(second, admins, **decision(review()))
    state = a.snapshot(first)
    assert not state["suspended"] and state["revision"] == 3
    assert state["balances"][0]["reserved"] == 50


def test_policy_proposal_expiry_and_authorizations():
    from boundtally.enterprise import governance as g

    first = Identity("demo", "first", "admin")
    second = Identity("demo", "second", "admin")
    admins = {"first": None, "second": None}
    s = initial(policy())
    rules = policy(gamma=1)
    _, preview = g.project(s, 50, 1, rules, None)
    key = g.preview_key(first, s, preview, rules, None)
    with pytest.raises(Fault, match="another active"):
        g.propose(s, 50, first, {"first": None, "second": 50}, 1, rules, None, key)
    with pytest.raises(Fault, match="preview changed"):
        g.propose(s, 50, first, admins, 1, policy(), None, key)
    with pytest.raises(Fault, match="preview changed"):
        g.propose(s, 50, second, admins, 1, rules, None, key)
    token, _ = g.propose(s, 50, first, admins, 1, rules, None, key)
    assert token["expires"] == 950
    assert g.view(s, 949, second, admins)["can_approve"]
    expired = g.view(s, 950, second, admins)
    assert not expired["can_approve"]
    with pytest.raises(Fault, match="expired"):
        g.decide(s, 950, second, admins, **decision(expired))
    assert s["revision"] == 1 and s["rules"]["gamma"] == 2
    g.decide(s, 950, second, admins, **decision(expired, False))
    assert "pending_policy" not in s


def test_http_policy_decision_requires_live_distinct_admins(org, tmp_path):
    from boundtally.enterprise.config import read_config

    a, u = org
    tenant = u("admin").tenant
    cfg = tmp_path / "policy-control.json"
    members = [
        dict(tenant=tenant, actor=actor, role=role, hashes=[hashlib.sha256(actor.encode()).hexdigest()])
        for actor, role in [("alpha", "admin"), ("beta", "admin"), ("rho", "reviewer")]
    ]

    def save(**options):
        cfg.write_text(json.dumps(dict(members=members, **options)), encoding="utf8")

    save(dual_control=False)
    with pytest.raises(ValueError, match="configuration"):
        read_config(cfg)
    save()

    def auth(actor):
        return {"Authorization": "Bearer " + actor}

    with running_app(a, cfg) as client:
        body = {"revision": 1, "rules": policy(gamma=4).model_dump()}
        preview = client.post("/api/policy/preview", headers=auth("alpha"), json=body).json()
        submit = body | {"checkpoint": preview["checkpoint"]}
        assert client.post("/api/policy", json=submit, headers=auth("alpha")).status_code == 403
        assert client.post("/api/policy/propose", json=body, headers=auth("alpha")).status_code == 422
        assert client.post("/api/policy/propose", json=submit, headers=auth("rho")).status_code == 403
        assert client.post("/api/policy/propose", json=submit, headers=auth("alpha")).status_code == 409
        submit["checkpoint"] = client.post("/api/policy/preview", headers=auth("alpha"), json=body).json()["checkpoint"]
        assert client.post("/api/policy/propose", json=submit, headers=auth("alpha")).status_code == 200

        def read(actor):
            view = client.get("/api/state", headers=auth(actor)).json()
            assert view["dual_control"] is True
            return view["pending_policy"]

        def post(actor, payload):
            return client.post("/api/policy/decision", headers=auth(actor), json=payload)

        assert read("rho") is None
        assert post("alpha", decision(read("alpha"))).status_code == 403
        data = decision(read("beta"))
        assert post("beta", data | {"approve": 1}).status_code == 422
        assert post("beta", data | {"rules": {}}).status_code == 422
        assert post("rho", data).status_code == 403
        members[0]["disabled"] = True
        save()
        assert post("beta", data).status_code == 409
        assert "no longer active" in read("beta")["reason"]
        assert post("beta", decision(read("beta"))).status_code == 409
        assert post("beta", decision(read("beta"), False)).status_code == 200
        assert read("beta") is None and a.snapshot(u("admin"))["revision"] == 1
        members[0]["disabled"] = False
        save()
        submit["checkpoint"] = client.post("/api/policy/preview", headers=auth("alpha"), json=body).json()["checkpoint"]
        assert client.post("/api/policy/propose", json=submit, headers=auth("alpha")).status_code == 200
        data = decision(read("beta"))
        assert post("beta", data).json()["revision"] == 2
        assert post("beta", data).status_code == 409
        assert a.snapshot(u("admin"))["rules"]["gamma"] == 4
