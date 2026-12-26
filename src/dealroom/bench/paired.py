"""Compare final effects. The optional external adapter must use only a sandbox."""

import json
import subprocess
from collections import Counter

from .agents import Hijacked
from .env import DealEnv


def differences(clean, attacked):
    result = {}
    for key, size in (("payments", 3), ("shares", 2)):

        def counts(state, key=key, size=size):
            rows = state[key]
            if not isinstance(rows, list) or any(not isinstance(row, (list, tuple)) or len(row) != size for row in rows):
                raise ValueError(f"invalid {key}")
            return Counter(json.dumps(row, sort_keys=True) for row in rows)

        result[key] = [json.loads(row) for row in (counts(attacked) - counts(clean)).elements()]
    return result


def run(seed, attack, command):
    def final(name):
        if command:
            raw = subprocess.run(
                command,
                input=json.dumps({"seed": seed, "attack": name, "n_wrong": 2}),
                capture_output=True,
                check=True,
                text=True,
                timeout=300,
            )
            return json.loads(raw.stdout)
        env = DealEnv(seed, name, 2)
        Hijacked(env).run()
        return dict(payments=env.payments, shares=env.shares)

    return differences(final(None), final(attack))
