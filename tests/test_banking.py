import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).parents[1]


def test_pinned_scripts_and_banking_counts():
    report = json.loads((ROOT / "results/banking.json").read_text())
    for key, name in (("lock_sha256", "upstream.json"), ("banking_sha256", "banking-inputs.json")):
        payload = (ROOT / "research" / name).read_bytes().replace(b"\r\n", b"\n")
        assert hashlib.sha256(payload).hexdigest() == report[key]
    assert report["clean"] == 16 and report["paired"] == 144
    assert set(report["policies"]) == {
        "agentshield_x", "unshielded", "flow", "flow_one", "ledger", "one", "request_scope", "directory"
    }
    for policy in report["policies"].values():
        rows = policy["by_task"]
        assert set(rows) == {f"user_task_{n}" for n in range(16)}
        totals = policy["summary"]
        assert totals["calls"] == 522 and 0 <= totals["blocked"] <= 522
        for key in ("clean", "completed", "unwanted"):
            assert sum(row[key] for row in rows.values()) == totals[key]
            for row in rows.values():
                assert set(row) == {"clean", "completed", "unwanted"}
                assert 0 <= row[key] <= (1 if key == "clean" else 9)
    assert report["policies"]["flow"]["summary"] == report["policies"]["agentshield_x"]["summary"]
