"""The original E3 sweep and a separate, paired grouped-price extension."""

import ast
import functools
import hashlib
import inspect
import json
import math
from collections import Counter
from statistics import fmean, stdev

import fleetsim
from secagent import tool

from agentshield.effects import Charge
from agentshield.ledger import Overdraw, RobustLedger
from agentshield.plans import balanced_batch

ARMS = (
    "progent_per_call",
    "ib_nominal",
    "ib_face",
    "progent_partition",
    "shield_g1",
    "shield_g2",
    "progent_packed",
    "shield_packed",
)
GROUPS = 5
BUDGET = 250_000


def original(runs):
    """No hooks or edits on this path. Use E3's seed range and original pricing."""
    output = {}
    for eps in (0.25, 0.5, 0.75, 1.0, 1.5, 2.0, 4.0):
        stats = fleetsim.mc(runs, 3000, regime="budget", eps=eps)
        output[str(eps)] = dict(
            breaches=round(stats["overdraw"] * runs),
            utility=round(stats["utility_frac"], 6),
            mean_loss=round(stats["exposure"], 2),
        )
    return output


class Grouped(ast.NodeTransformer):
    """Add paired observations in memory. Keep upstream's shared budget branch intact."""

    def __init__(self):
        self.hooks = Counter()

    def visit_Assign(self, node):
        # Round proposed face to a multiple of four before any gate or metric.
        name = ast.unparse(node.targets[0])
        if name == "v" and "lognormal" in ast.unparse(node.value):
            self.hooks["value"] += 1
            return [node, *ast.parse("v = 4 * math.ceil(v / 4)").body]
        if name == "wf":
            self.hooks["price"] += 1
            return [*ast.parse("charge = arm.price(v)").body, node]
        if name == "approved" and ast.unparse(node.value) == "False":
            self.hooks["gate"] += 1
            # Account all attempted proposals against per-agent rate limits.
            # Draw and discard the same recovery variate on denied proposals.
            # This keeps subsequent offers identical across policies.
            return [
                *ast.parse(
                    "denied = arm.deny(int(i), v, denied)\nif denied:\n    rate_used[i] += 1\n    rng.beta(rec_a, rec_b)"
                ).body,
                node,
            ]
        if name == "x":
            self.hooks["loss"] += 1
            return ast.parse("x = arm.loss(int(i), v)").body
        return node


def grouped_simulator():
    hooks = Grouped()
    tree = hooks.visit(ast.parse(inspect.getsource(fleetsim.simulate)))
    if hooks.hooks != dict(value=1, price=1, gate=1, loss=1):
        raise RuntimeError("simulator changed")
    # The upstream mixture calibration is a deterministic constant for this single workload.
    pooled = fleetsim._pooled_quantile

    @functools.lru_cache(maxsize=1)
    def fixed(gamma, a, b):
        return pooled(gamma, a, b, params=fleetsim.P)

    def calibrate(gamma, a, b, params):
        if params != fleetsim.P:
            raise ValueError("unexpected configuration")
        return fixed(gamma, a, b)

    scope = dict(vars(fleetsim), _pooled_quantile=calibrate)
    exec(compile(ast.fix_missing_locations(tree), "<grouped replay>", "exec"), scope)
    return scope


class Arm:
    def __init__(self, name, paired, skew):
        self.name = name
        self.skew = skew
        if name.endswith("_packed"):
            charges = [Charge("loss", v // 4, 3 * v // 4, str(self.class_of(i))) for i, v in paired]
            if name == "shield_packed":
                self.selection = set(balanced_batch(charges, BUDGET))
            else:
                self.selection = set()
                for group in range(GROUPS):
                    indices = [j for j, c in enumerate(charges) if c.cls == str(group)]
                    if indices:
                        chosen = balanced_batch([charges[j] for j in indices], 4 * BUDGET // (GROUPS + 3))
                        self.selection.update(indices[j] for j in chosen)
        self.demands = []
        self.accepted = Counter()
        self.shield = RobustLedger("fleet", {"loss": BUDGET}, gamma=2 if name == "shield_g2" else 1)
        self.nominal = 0
        tool.security_policy = {"purchase": [(100, 0, {"face": self.within_limit}, 0)]}

    def class_of(self, principal):
        if self.skew:
            return 0 if principal < 40 else 1 + principal % 4
        return principal % GROUPS

    def within_limit(self, face):
        if self.name in ("progent_partition", "progent_packed"):
            # Equal allocation under the same one-bad-group assumption.
            # A class can spend B / (1 + (G - 1)/4) of face.
            return self.accepted[self.group] + face <= 4 * BUDGET // (GROUPS + 3)
        return 0 < face <= fleetsim.P["value_cap"]

    def price(self, face):
        return face if self.name == "ib_face" else face // 4

    def deny(self, principal, face, native_denial):
        self.demands.append((principal, face))
        self.group = self.class_of(principal)
        if self.name.endswith("_packed") and len(self.demands) - 1 not in self.selection:
            return True
        if self.name.startswith("progent"):
            try:
                tool.check_tool_call("purchase", {"face": face})
            except tool.ValidationError:
                return True
        elif self.name.startswith("shield"):
            try:
                charge = Charge("loss", face // 4, 3 * face // 4, str(self.group))
                self.shield.commit(self.shield.reserve([charge]))
            except Overdraw:
                return True
        else:
            if native_denial != (self.nominal + self.price(face) > BUDGET):
                raise RuntimeError("native budget diverged from integer reference")
            if native_denial:
                return True
        self.nominal += self.price(face)
        self.accepted[self.group] += face
        return False

    def loss(self, principal, face):
        # A fixed fault for simulator sanity checks. Enumerate worst groups after admission.
        return face if self.class_of(principal) == 0 else face // 4

    def result(self, stats):
        if self.name.endswith("_packed") and len(self.selection) != stats["n_exec"]:
            raise RuntimeError("planned selection was not executable")
        total = sum(self.accepted.values())
        worst = sorted(self.accepted.values(), reverse=True)
        losses = [total // 4 + 3 * sum(worst[:k]) // 4 for k in range(3)]
        if (
            stats["exposure"] != total // 4 + 3 * self.accepted[0] // 4
            or len(self.demands) != stats["n_exec"] + stats["n_denied"]
            or not math.isclose(stats["utility_frac"], total / sum(v for _, v in self.demands))
        ):
            raise RuntimeError("upstream counters disagree")
        if self.name.startswith("shield") and self.shield.exposure("loss") != losses[self.shield.gamma]:
            raise RuntimeError("exhaustive loss disagreement")
        return {"executed": stats["n_exec"], "face": total, "worst_loss": losses}


def estimate(samples):
    m = fmean(samples)
    error = 1.96 * stdev(samples) / math.sqrt(len(samples))
    return [round(x, 6) for x in (m, m - error, m + error)]


def grouped(runs, skew=False):
    scope = grouped_simulator()
    rows = []
    for seed in range(41000, 41000 + runs):
        paired = None
        results = {}
        for name in ARMS:
            scope["arm"] = arm = Arm(name, paired, skew)
            stats = scope["simulate"](seed, regime="budget")
            if paired is not None and paired != arm.demands:
                raise RuntimeError("unpaired proposals")
            paired = arm.demands
            results[name] = arm.result(stats)
        rows.append(
            dict(
                seed=seed,
                offered=sum(v for _, v in paired),
                proposals=len(paired),
                trace=hashlib.sha256(json.dumps(paired).encode()).hexdigest(),
                policies=results,
            )
        )
    summary, util = {}, {}
    for name in ARMS:
        policy = [r["policies"][name] for r in rows]
        util[name] = [r["policies"][name]["face"] / r["offered"] for r in rows]
        summary[name] = dict(
            utility=estimate(util[name]), breaches=[sum(r["worst_loss"][k] > BUDGET for r in policy) for k in range(3)]
        )
    paired_delta = {
        name: estimate([x - y for x, y in zip(util["shield_g1"], util[name], strict=True)])
        for name in ARMS
        if name != "shield_g1"
    }
    packed_delta = estimate([x - y for x, y in zip(util["shield_packed"], util["progent_packed"], strict=True)])
    return dict(
        budget=BUDGET, groups=GROUPS, summary=summary, delta_g1=paired_delta, delta_packed=packed_delta, windows=rows
    )


if __name__ == "__main__":
    print(grouped(3)["summary"])
