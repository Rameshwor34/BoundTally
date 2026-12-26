"""Pure decision rules shared by the online authority and offline issuer."""

import hashlib
import json
from collections import defaultdict
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from agentshield.ledger import checked_exposure

DAY = 86400
Key = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,79}$")]
Amount = Annotated[int, Field(gt=0, le=10**14)]
Percent = Annotated[int, Field(ge=0, le=100)]


class Schema(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class Intent(Schema):
    reference: Key
    recipient: Key
    kind: Literal["payment", "file"]
    amount: Amount | None = None

    @model_validator(mode="after")
    def units(self):
        if (self.amount is None) != (self.kind == "file"):
            raise ValueError("only payments specify the amount")
        return self


class Request(Schema):
    operation: Key
    revision: Amount
    intent: Intent


class Evidence(Schema):
    owner: Key
    version: Key
    valid_from: int
    expires: int
    intent: Intent


class Record(Schema):
    intent: Intent
    group: Key
    version: Key
    records: Amount | None = None
    expected_pct: Percent = 100
    evidence: list[Evidence] = Field(default_factory=list, max_length=16)
    offline: bool = False
    actors: list[Key] | None = Field(default=None, max_length=100)
    starts: int = Field(default=0, ge=0)
    ends: int | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def units(self):
        if (self.records is None) != (self.intent.kind == "payment"):
            raise ValueError("file charges require trusted record counts")
        if self.ends is not None and self.starts >= self.ends:
            raise ValueError("empty execution window")
        if self.actors is not None and len(self.actors) != len(set(self.actors)):
            raise ValueError("duplicate actor")
        return self


class Limits(Schema):
    daily: Amount
    monthly_open: Amount
    open_pct: Percent = 25


class Rules(Schema):
    money_cents: Limits
    records: Limits
    gamma: int = Field(default=2, ge=0, le=1000)
    rho: int = Field(default=1, ge=0, le=1000)
    quota: Amount = 1000
    two_sources_from: Amount = 1_000_000
    review_pct: Percent = 20
    questions: int = Field(default=0, ge=0, le=100)
    lifetime: int = Field(default=120, ge=1, le=900)
    catalog: list[Record] = Field(max_length=10000)

    @model_validator(mode="after")
    def unique(self):
        if len(set((r.intent.kind, r.intent.reference) for r in self.catalog)) != len(self.catalog):
            raise ValueError("duplicate catalog reference")
        return self


class Fault(ValueError):
    def __init__(self, reason, code=409):
        super().__init__(reason)
        self.code = code


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def initial(rules):
    return dict(
        rules=rules.model_dump(),
        revision=1,
        suspended=False,
        clock=0,
        ops={},
        grants={},
        questions={},
        findings={},
        head="0" * 64,
        seq=0,
        counts={},
    )


def price(state, request, now, offline=False, actor=None):
    p = state["rules"]
    if state["suspended"]:
        raise Fault("organization paused", 403)
    if request.revision != state["revision"]:
        raise Fault("refresh policy")
    intent = request.intent.model_dump()
    item = next((r for r in p["catalog"] if r["intent"] == intent), None)
    if not item:
        raise Fault("intent does not match a trusted record", 403)
    allowed = item.get("actors")
    if allowed is not None and actor not in allowed:
        raise Fault("record outside actor scope", 403)
    expiry = item.get("ends")
    if now < item.get("starts", 0) or (
        expiry is not None and (now >= expiry or (offline and now + p["lifetime"] > expiry))
    ):
        raise Fault("record outside execution window", 403)
    if offline and not item["offline"]:
        raise Fault("online approval required", 403)
    amount = intent["amount"] or item["records"]
    money = intent["kind"] == "payment"
    dim = "money_cents" if money else "records"
    owners = {
        e["owner"].casefold()
        for e in item["evidence"]
        if e["version"] == item["version"] and e["intent"] == intent and e["valid_from"] <= now < e["expires"]
    }
    backed = not offline and len(owners) >= (2 if money and amount >= p["two_sources_from"] else 1)
    # Offline authority is charged at the full ceiling and against every open cap.
    nominal = amount if offline else (amount * item["expected_pct"] + 99) // 100
    return dict(
        dim=dim,
        group=item["group"],
        nominal=nominal,
        extra=amount - nominal,
        backed=backed,
        version=item["version"],
        ref=intent["kind"] + "." + intent["reference"],
        fingerprint=digest(intent),
        at=now,
        revision=request.revision,
    )


def active(op, now, window):
    return op["status"] != "released" and (
        op["status"] in {"reserved", "unknown", "dispatching"} or op["at"] > now - window
    )


def totals(operations, dim, window, only_open, now):
    nominal = escrow = 0
    groups = defaultdict(int)
    for op in operations:
        if op["dim"] != dim or (only_open and op["backed"]) or not active(op, now, window):
            continue
        nominal += op["nominal"]
        groups[op["group"]] += op["extra"]
        if op["status"] == "reserved":
            escrow += op["nominal"]
    return nominal, dict(groups), escrow


def balances(state, now):
    policy = state["rules"]
    rows = []
    for dim in ("money_cents", "records"):
        cfg = policy[dim]
        daily = cfg["daily"]
        for lane, window, budget in (
            ("all", DAY, daily),
            ("open", DAY, daily * cfg["open_pct"] // 100),
            ("monthly_open", 30 * DAY, cfg["monthly_open"]),
        ):
            nominal, dev, escrow = totals(state["ops"].values(), dim, window, lane != "all", now)
            findings = state["findings"].get(dim, {})
            inputs = dict(nominal=nominal, deviations=dev, findings=findings, gamma=policy["gamma"], rho=policy["rho"])
            exposure = checked_exposure(**inputs)
            rows.append(
                dict(
                    ledger=lane,
                    dimension=dim,
                    budget=budget,
                    exposure=exposure,
                    inputs=inputs,
                    reserved=escrow,
                    remaining=budget - exposure,
                    window=window,
                )
            )
    return rows


def admit(state, request, now, actor, grant=None):
    key = request.operation
    if key in state["ops"]:
        raise Fault("operation key already in use")
    op = price(state, request, now, bool(grant), actor)
    existing = [o for o in state["ops"].values() if o["status"] != "released"]
    if any(o["ref"] == op["ref"] for o in existing):
        raise Fault("business reference already reserved")
    policy = state["rules"]
    if len(existing) >= policy["quota"]:
        raise Fault("operation quota exhausted")
    dim, group = op["dim"], op["group"]
    qkey = dim + "." + group
    if group not in state["findings"].get(dim, {}):
        questions = state["questions"]
        _, dev, _ = totals(existing, dim, DAY, False, now)
        projected = dev.get(group, 0) + op["extra"]
        if qkey in questions and questions[qkey]["pending"]:
            raise Fault("review pending")
        if len(questions) < policy["questions"] and projected * 100 > policy[dim]["daily"] * policy["review_pct"]:
            if grant:
                raise Fault("review online before allocation")
            questions[qkey] = dict(pending=True, dim=dim, group=group, projected=projected, at=now, operation=key)
            return "review"
    op.update(status="reserved" if grant else "dispatching", actor=actor, grant=grant)
    state["ops"][key] = op
    for row in balances(state, now):
        if row["dimension"] == dim and (row["ledger"] == "all" or not op["backed"]) and row["remaining"] < 0:
            del state["ops"][key]
            raise Fault(row["ledger"] + " budget exceeded")
    return op["status"]
