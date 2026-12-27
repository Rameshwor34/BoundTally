"""One authoritative transaction per organization. Never hold a row lock during external I/O."""

import copy
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from .model import Fault, admit, balances, digest, initial


@dataclass(frozen=True)
class Identity:
    tenant: str
    actor: str
    role: str

    def require(self, *roles):
        if self.role not in roles:
            raise Fault("permission denied", 403)


def configure(db, tenant):
    db.execute("SELECT set_config('agentshield.tenant',%s,true)", (tenant,))
    db.execute("SET LOCAL lock_timeout='4s'")
    db.execute("SET LOCAL statement_timeout='8s'")


def provision(owner, tenant, rules):
    with psycopg.connect(owner, connect_timeout=5) as db:
        configure(db, tenant)
        state = initial(rules)
        policy = state.pop("rules")
        db.execute(
            "INSERT INTO organizations (tenant,state,policy) VALUES (%s,%s,%s)", (tenant, Jsonb(state), Jsonb(policy))
        )


def migrate(owner):
    with psycopg.connect(owner, connect_timeout=5) as db:
        db.execute("SET LOCAL lock_timeout='5s'")
        db.execute("SET LOCAL statement_timeout='30s'")
        db.execute(Path(__file__).with_name("schema.sql").read_text(encoding="utf8"))


def public_balances(state, now):
    return [
        {k: v for k, v in r.items() if k != "inputs"}
        | {"nominal": r["inputs"]["nominal"], "surcharge": r["exposure"] - r["inputs"]["nominal"]}
        for r in balances(state, now)
    ]


def event_hash(previous, event):
    return digest([previous, event])


def state_hash(state):
    # The event commits the resulting state. Exclude its own head to avoid a cycle.
    return digest({k: v for k, v in state.items() if k != "head"})


def _policy_change(state, now, revision, rules, suspended):
    """Calculate both review and commit with exactly the same policy transition."""
    if type(revision) is not int or revision != state["revision"]:
        raise Fault("policy revision conflict")
    if rules is None and suspended is None:
        raise Fault("policy update is empty", 422)
    draft = dict(state, revision=revision + 1)
    if rules is not None:
        draft["rules"] = rules.model_dump()
        draft["findings"] = {dim: {k: v for k, v in group.items() if v} for dim, group in state["findings"].items()}
        draft["questions"] = {}
    if suspended is not None:
        draft["suspended"] = suspended
    old = {(r["intent"]["kind"], r["intent"]["reference"]): r for r in state["rules"]["catalog"]}
    new = {(r["intent"]["kind"], r["intent"]["reference"]): r for r in draft["rules"]["catalog"]}
    preview = dict(
        revision=revision,
        sequence=state["seq"],
        suspended=draft["suspended"],
        policy=digest(draft["rules"]),
        reviews_reset=sum(q["pending"] for q in state["questions"].values()) if rules is not None else 0,
        catalog=dict(
            added=len(new.keys() - old.keys()),
            removed=len(old.keys() - new.keys()),
            changed=sum(old[k] != new[k] for k in old.keys() & new.keys()),
        ),
        before=public_balances(state, now),
        after=public_balances(draft, now),
    )
    return draft, preview


class Authority:
    def __init__(self, dsn, *, pool=None):
        self.dsn = dsn
        self.pool = pool

    @classmethod
    @contextmanager
    def pooled(cls, dsn, size=12):
        if not 1 <= size <= 64:
            raise ValueError("pool size must be 1 to 64")
        with ConnectionPool(
            conninfo=dsn,
            min_size=0,
            max_size=size,
            open=False,
            max_waiting=2 * size,
            kwargs={"connect_timeout": 4},
            timeout=4,
            max_idle=60,
            check=ConnectionPool.check_connection,
        ) as pool:
            yield cls(dsn, pool=pool)

    @contextmanager
    def db(self, who, *, consistent=False):
        connection = self.pool.connection() if self.pool is not None else psycopg.connect(self.dsn, connect_timeout=4)
        with connection as db:
            if consistent:
                db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            configure(db, who.tenant)
            flags = db.execute("""SELECT r.rolsuper OR r.rolbypassrls OR c.relowner=r.oid OR NOT c.relrowsecurity
                OR NOT c.relforcerowsecurity FROM pg_roles r CROSS JOIN pg_class c
                WHERE r.rolname=current_user AND c.oid IN ('organizations'::regclass,'journal'::regclass)""").fetchall()
            if len(flags) != 2 or any(x[0] for x in flags):
                raise Fault("unsafe database role or schema", 503)
            yield db

    def _read(self, db, who, lock=False):
        row = db.execute(
            "SELECT state,policy FROM organizations WHERE tenant=%s" + (" FOR UPDATE" if lock else ""), (who.tenant,)
        ).fetchone()
        if not row:
            raise Fault("unknown organization", 403)
        state, policy = row
        if ("rules" in state) == (policy is not None):
            raise Fault("missing or ambiguous policy", 503)
        if policy is not None:
            state["rules"] = policy
        last = db.execute(
            "SELECT event,previous,head,seq FROM journal WHERE tenant=%s ORDER BY seq DESC LIMIT 1", (who.tenant,)
        ).fetchone()
        if last and last[3] != state["seq"]:
            raise Fault("journal or organization snapshot incomplete", 503)
        if state["seq"]:
            if not last or last[2] != state["head"] or event_hash(last[1], last[0]) != last[2]:
                raise Fault("journal checkpoint missing or inconsistent", 503)
            # Older demo snapshots gain a state commitment on their next successful transaction.
            if (last[0].get("state_hash") is not None or state.get("schema") == 2) and last[0].get(
                "state_hash"
            ) != state_hash(state):
                raise Fault("state differs from journal checkpoint", 503)
        elif state["head"] != "0" * 64:
            raise Fault("invalid initial checkpoint", 503)
        now = int(db.execute("SELECT floor(extract(epoch FROM clock_timestamp()))::bigint").fetchone()[0])
        if now < state["clock"]:
            raise Fault("clock rollback, admission paused", 503)
        return state, now

    def change(self, who, action, mutate):
        denied = None
        with self.db(who) as db:
            state, now = self._read(db, who, True)
            # Policy changes always replace the complete rules object. Other writes share its read-only view.
            original_rules = state["rules"]
            draft = copy.deepcopy(state, {id(original_rules): original_rules})
            try:
                result, detail = mutate(draft, now)
                state = draft
            except Fault as exc:
                denied = exc
                detail = {"reason": str(exc)}
                result = None
            state["schema"] = 2
            state["clock"] = now
            state["seq"] += 1
            category = "denied" if denied else action
            counts = state["counts"]
            counts[category] = counts.get(category, 0) + 1
            previous = state["head"]
            event = dict(
                id=uuid.uuid4().hex,
                seq=state["seq"],
                tenant=who.tenant,
                actor=who.actor,
                role=who.role,
                at=now,
                action=action,
                denied=bool(denied),
                revision=state["revision"],
                detail=detail,
                state_hash=state_hash(state),
            )
            state["head"] = event_hash(previous, event)
            db.execute(
                "INSERT INTO journal VALUES (%s,%s,%s,%s,%s)",
                (who.tenant, state["seq"], Jsonb(event), previous, state["head"]),
            )
            policy = state.pop("rules")
            if policy is original_rules:
                db.execute(
                    """UPDATE organizations SET state=%s,policy=COALESCE(policy,state->'rules')
                               WHERE tenant=%s""",
                    (Jsonb(state), who.tenant),
                )
            else:
                db.execute(
                    "UPDATE organizations SET state=%s,policy=%s WHERE tenant=%s",
                    (Jsonb(state), Jsonb(policy), who.tenant),
                )
        if denied:
            raise denied
        return result

    def preview_policy(self, who, revision, rules=None, suspended=None):
        who.require("admin")
        with self.db(who, consistent=True) as db:
            state, now = self._read(db, who)
        _, preview = _policy_change(state, now, revision, rules, suspended)
        return dict(preview, checkpoint=digest([who.tenant, who.actor, state["head"], preview]))

    def activate(self, who, revision, rules=None, suspended=None, checkpoint=None):
        who.require("admin")

        def update(s, now):
            draft, preview = _policy_change(s, now, revision, rules, suspended)
            if checkpoint is not None and checkpoint != digest([who.tenant, who.actor, s["head"], preview]):
                raise Fault("policy preview changed, preview again")
            s.update(draft)
            return s["revision"], dict(
                suspended=s["suspended"], policy=preview["policy"], balances=preview["after"]
            )

        return self.change(who, "policy", update)

    def execute(self, who, req, dispatch):
        who.require("gateway", "submitter")
        key = req.operation

        def start(s, now):
            previous = s["ops"].get(key)
            if previous:
                if previous["actor"] != who.actor:
                    raise Fault("operation belongs to a different actor", 403)
                if previous["fingerprint"] != digest(req.intent.model_dump()):
                    raise Fault("operation key conflict")
                return {"status": previous["status"], "replayed": True}, {"operation": key, "retry": True}
            status = admit(s, req, now, who.actor)
            return {"status": status, "replayed": False}, {"operation": key, "charge": s["ops"].get(key)}

        first = self.change(who, "admit", start)
        if first["replayed"] or first["status"] != "dispatching":
            return first
        try:
            ok = dispatch(req) is True
        except Exception:
            ok = False

        def finish(s, now):
            op = s["ops"][key]
            if op["status"] == "dispatching":
                op.update(status="confirmed" if ok else "unknown", at=now)
            return {"status": op["status"], "replayed": False}, {"operation": key, "status": op["status"]}

        return self.change(who, "dispatch", finish)

    def execute_batch(self, who, requests, dispatch):
        """Admit the entire ordered batch before one adapter call. Outcomes can differ per item."""
        who.require("gateway", "submitter")
        batch = tuple(requests)
        if not 1 <= len(batch) <= 25:
            raise Fault("expected 1 to 25 operations", 422)
        keys = tuple(r.operation for r in batch)
        if len(set(keys)) != len(keys):
            raise Fault("duplicate batch operation", 422)
        batch_id = digest([who.tenant, who.actor, [r.model_dump() for r in batch]])

        def result(s, replayed):
            return dict(batch=batch_id, replayed=replayed, statuses={k: s["ops"][k]["status"] for k in keys})

        def start(s, now):
            ops = s["ops"]
            if any(k in ops for k in keys):
                if not all(
                    k in ops and ops[k]["actor"] == who.actor and ops[k].get("batch") == batch_id for k in keys
                ):
                    raise Fault("batch contains a conflicting operation")
                return result(s, True), dict(batch=batch_id, retry=True)
            known_questions = set(s["questions"])
            for position, req in enumerate(batch, 1):
                if admit(s, req, now, who.actor) != "dispatching":
                    # Keep the reviewer question, but no part of this proposal is reserved.
                    for key in keys[: position - 1]:
                        del ops[key]
                    question_key, = s["questions"].keys() - known_questions
                    question = s["questions"][question_key]
                    question.update(batch=batch_id, position=position, size=len(batch))
                    return (
                        dict(batch=batch_id, replayed=False, statuses={}, review_at=position),
                        dict(batch=batch_id, review_at=position),
                    )
                ops[req.operation]["batch"] = batch_id
            return result(s, False), dict(batch=batch_id, charges={k: ops[k] for k in keys})

        first = self.change(who, "admit_batch", start)
        if first["replayed"] or "review_at" in first:
            return first
        confirmed = set()
        try:
            # The remote adapter receives one committed group, never a sequence of
            # independently dispatched requests. Uncertain effects stay charged.
            response = dispatch(batch_id, batch)
            if (
                type(response) is dict
                and response.keys() == set(keys)
                and all(type(v) is bool for v in response.values())
            ):
                confirmed = {k for k in keys if response[k]}
        except Exception:
            pass

        def finish(s, now):
            for key in keys:
                op = s["ops"][key]
                if op["status"] == "dispatching":
                    op.update(status="confirmed" if key in confirmed else "unknown", at=now)
            final = result(s, False)
            return final, dict(batch=batch_id, statuses=final["statuses"])

        return self.change(who, "dispatch_batch", finish)

    def reconcile(self, who, key, occurred, reference):
        who.require("reconciler")

        def settle(s, now):
            op = s["ops"].get(key)
            if not op or not (op["status"] == "unknown" or (op["status"] == "dispatching" and now - op["at"] >= 300)):
                raise Fault("no unresolved operation or dispatch still active")
            if type(occurred) is not bool or not reference.strip():
                raise Fault("external confirmation required")
            # A manual negative requires operator confirmation that late execution is impossible.
            op.update(status="confirmed" if occurred else "released", at=now)
            return op["status"], dict(operation=key, status=op["status"], reference=reference)

        return self.change(who, "reconcile", settle)

    def review(self, who, key, seq, wrong, basis, checkpoint=None):
        who.require("reviewer")

        def decide(s, now):
            q = s["questions"].get(key)
            if s["seq"] != seq or not q or not q["pending"]:
                raise Fault("review changed, reload the preview")
            if type(wrong) is not bool or not basis.strip():
                raise Fault("review basis required")
            before = public_balances(s, now)
            if checkpoint is not None and digest(before) != checkpoint:
                raise Fault("balances changed, reload the preview")
            s["findings"].setdefault(q["dim"], {})[q["group"]] = wrong
            q.update(pending=False, wrong=wrong)
            after = public_balances(s, now)
            return after, dict(record=key, wrong=wrong, basis=basis, before=before, after=after)

        return self.change(who, "review", decide)

    def allocate(self, who, requests):
        who.require("gateway")

        def issue(s, now):
            if not 1 <= len(requests) <= 100:
                raise Fault("invalid batch")
            grant = uuid.uuid4().hex
            items = {}
            for req in requests:
                admit(s, req, now, who.actor, grant)
                op = s["ops"][req.operation]
                items[req.operation] = dict(request=req.model_dump(), amount=op["nominal"], dimension=op["dim"])
            expiry = now + s["rules"]["lifetime"]
            s["grants"][grant] = dict(
                owner=who.actor, revision=s["revision"], issued=now, expires=expiry, keys=list(items), sealed=False
            )
            return dict(tenant=who.tenant, owner=who.actor, id=grant, issued=now, expires=expiry, items=items), dict(
                grant=grant, operations=list(items), expires=expiry
            )

        return self.change(who, "allocate", issue)

    def sync(self, who, grant, entries):
        who.require("gateway")

        def close(s, now):
            batch = s["grants"].get(grant)
            if not batch or batch["owner"] != who.actor:
                raise Fault("wrong allocation owner", 403)
            if batch["sealed"]:
                if batch["receipt"] != digest(entries):
                    raise Fault("conflicting settlement")
                return batch["receipt"], {"grant": grant, "retry": True}
            seen = set()
            for i, entry in enumerate(entries, 1):
                key = entry["operation"]
                if (
                    entry["seq"] != i
                    or key not in batch["keys"]
                    or key in seen
                    or entry["status"] not in {"unknown", "confirmed"}
                ):
                    raise Fault("invalid settlement sequence")
                seen.add(key)
                s["ops"][key].update(status=entry["status"], at=now)
            for key in set(batch["keys"]) - seen:
                s["ops"][key].update(status="released", at=now)
            batch.update(sealed=True, receipt=digest(entries), settled=now)
            return batch["receipt"], dict(grant=grant, entries=entries)

        return self.change(who, "settle", close)

    def snapshot(self, who):
        who.require("admin", "viewer", "auditor", "reviewer", "reconciler")
        with self.db(who, consistent=True) as db:
            s, now = self._read(db, who)
            events = db.execute(
                "SELECT event FROM journal WHERE tenant=%s AND seq<=%s ORDER BY seq DESC LIMIT 30", (who.tenant, s["seq"])
            ).fetchall()
        rows = public_balances(s, now)
        queue = []
        for key, q in s["questions"].items():
            if not q["pending"]:
                continue
            preview = {}
            for wrong in (False, True):
                draft = dict(s, findings=copy.deepcopy(s["findings"]))
                draft["findings"].setdefault(q["dim"], {})[q["group"]] = wrong
                preview["wrong" if wrong else "clear"] = [
                    r for r in public_balances(draft, now) if r["dimension"] == q["dim"]
                ]
            queue.append(dict(q, key=key, preview=preview, checkpoint=digest(rows)))
        operations = sorted((dict(id=k, **v) for k, v in s["ops"].items()), key=lambda v: (-v["at"], v["id"]))
        unknown = [
            v for v in operations if v["status"] == "unknown" or (v["status"] == "dispatching" and now - v["at"] >= 300)
        ]
        grants = [dict(id=k, **g) for k, g in s["grants"].items() if not g["sealed"]]
        alerts = [r["dimension"] + " / " + r["ledger"] + " exceeds limit" for r in rows if r["remaining"] < 0]
        if unknown:
            alerts.append(
                "1 operation needs reconciliation"
                if len(unknown) == 1
                else f"{len(unknown)} operations need reconciliation"
            )
        if any(g["expires"] <= now for g in grants):
            alerts.append("Expired offline authority awaits settlement")
        if s["suspended"]:
            alerts.append("New admissions paused")
        return dict(
            tenant=who.tenant,
            role=who.role,
            actor=who.actor,
            now=now,
            seq=s["seq"],
            revision=s["revision"],
            suspended=s["suspended"],
            balances=rows,
            operations=operations[:100],
            unknown=unknown,
            grants=grants,
            alerts=alerts,
            questions=queue,
            counts=s["counts"],
            head=s["head"],
            events=[e[0] for e in events],
            rules=s["rules"] if who.role == "admin" else None,
        )

    def verified_state(self, who):
        """Read the snapshot and its complete journal at one database snapshot, in bounded batches."""
        who.require("auditor")
        with self.db(who, consistent=True) as db:
            state, now = self._read(db, who)
            head = "0" * 64
            count = 0
            with db.cursor(name="shield_journal") as chain:
                chain.itersize = 128
                chain.execute("SELECT seq,event,previous,head FROM journal WHERE tenant=%s ORDER BY seq", (who.tenant,))
                for number, (seq, event, prev, current) in enumerate(chain, 1):
                    if (
                        seq != number
                        or prev != head
                        or event["seq"] != number
                        or event["tenant"] != who.tenant
                        or event_hash(prev, event) != current
                    ):
                        raise Fault("journal inconsistent", 503)
                    head = current
                    count += 1
            if head != state["head"] or count != state["seq"]:
                raise Fault("journal incomplete", 503)
            return state, now

    def export(self, who):
        from .report import export

        return export(*self.verified_state(who))
