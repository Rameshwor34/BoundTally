"""Policy control on an already locked tenant snapshot. No external I/O."""

import uuid

from .model import Fault, Rules, balances, digest

PROPOSAL_LIFETIME = 900


def public_balances(state, now):
    return [
        {k: v for k, v in r.items() if k != "inputs"}
        | {"nominal": r["inputs"]["nominal"], "surcharge": r["exposure"] - r["inputs"]["nominal"]}
        for r in balances(state, now)
    ]


def project(state, now, revision, rules, suspended):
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


def preview_key(who, state, preview, rules, suspended):
    # Distinguish replacing rules from merely changing suspension, even when
    # both would currently produce identical displayed balances.
    return digest(["preview", who.tenant, who.actor, state["head"], rules is not None, suspended, preview])


def _impact(state, preview):
    # Failed requests can advance the journal without affecting this proposal.
    # A new reviewer checkpoint suffices in that case. A changed projection,
    # question or review finding requires a fresh proposal.
    return digest(
        [
            {k: v for k, v in preview.items() if k != "sequence"},
            state["questions"],
            state["findings"],
        ]
    )


def _active(admins, actor, now):
    return actor in admins and (admins[actor] is None or admins[actor] > now)


def propose(state, now, who, admins, revision, rules, suspended, checkpoint):
    if not _active(admins, who.actor, now):
        raise Fault("administrator no longer active", 403)
    if not any(k.casefold() != who.actor.casefold() and _active(admins, k, now) for k in admins):
        raise Fault("another active administrator is required", 403)
    if suspended is not None and (rules is not None or suspended is not False or not state["suspended"]):
        raise Fault("propose a rule replacement or a separate resume", 422)
    _, preview = project(state, now, revision, rules, suspended)
    if checkpoint != preview_key(who, state, preview, rules, suspended):
        raise Fault("policy preview changed, preview again")
    existing = state.get("pending_policy")
    if existing and existing["expires"] > now and existing["proposer"] != who.actor:
        raise Fault("decide the existing proposal first")
    item = dict(
        id=uuid.uuid4().hex,
        proposer=who.actor,
        revision=revision,
        expires=now + PROPOSAL_LIFETIME,
        rules=rules.model_dump() if rules is not None else None,
        suspended=suspended,
        impact=_impact(state, preview),
    )
    state["pending_policy"] = item
    summary = dict(proposal=item["id"], expires=item["expires"], revision=revision)
    return summary, dict(
        **summary,
        policy=preview["policy"],
        resume=suspended is False,
        replaced=existing["id"] if existing else None,
    )


def _review(state, now, who, admins):
    item = state["pending_policy"]
    rules = Rules.model_validate(item["rules"]) if item["rules"] is not None else None
    draft, preview = project(state, now, item["revision"], rules, item["suspended"])
    reason = None
    if now >= item["expires"]:
        reason = "proposal expired"
    elif not _active(admins, item["proposer"], now):
        reason = "proposing administrator no longer active"
    elif _impact(state, preview) != item["impact"]:
        reason = "projected impact changed, request a new proposal"
    elif item["proposer"].casefold() == who.actor.casefold():
        reason = "a different administrator must approve"
    elif not _active(admins, who.actor, now):
        reason = "administrator no longer active"
    checkpoint = digest(["decision", who.tenant, who.actor, state["head"], item["id"], preview, reason])
    return draft, dict(
        id=item["id"],
        proposer=item["proposer"],
        revision=item["revision"],
        expires=item["expires"],
        rules=item["rules"],
        suspended=item["suspended"],
        preview=preview,
        checkpoint=checkpoint,
        can_approve=reason is None,
        reason=reason,
    )


def view(state, now, who, admins):
    if not state.get("pending_policy"):
        return None
    return _review(state, now, who, admins)[1]


def decide(state, now, who, admins, proposal, approve, checkpoint):
    item = state.get("pending_policy")
    if not item or item["id"] != proposal:
        raise Fault("proposal no longer pending")
    if not _active(admins, who.actor, now):
        raise Fault("administrator no longer active", 403)
    if type(approve) is not bool:
        raise Fault("explicit approval decision required", 422)
    draft, review = _review(state, now, who, admins)
    if checkpoint != review["checkpoint"]:
        raise Fault("policy review changed, refresh the proposal")
    if approve and not review["can_approve"]:
        raise Fault(review["reason"], 403 if item["proposer"].casefold() == who.actor.casefold() else 409)
    if approve:
        state.update(draft)
    del state["pending_policy"]
    result = dict(proposal=proposal, approved=approve, revision=state["revision"])
    return result, dict(
        **result,
        proposer=item["proposer"],
        policy=review["preview"]["policy"],
        suspended=state["suspended"],
        balances=review["preview"]["after" if approve else "before"],
    )
