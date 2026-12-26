"""Recompute the deterministic studies into a temporary directory. Fail on drift."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from dealroom import experiments
from dealroom.bench import adaptive, reviews, study, validation
from dealroom.bench.llm import DEEP, report
from dealroom.bench.replay import paired_summary, verify_episode


def check(name, result):
    saved = json.loads(Path(f"results/{name}.json").read_text(encoding="utf8"))
    if name == "pilot":
        # Wall-clock latency depends on the host and load. Compare the rest exactly.
        print("Fresh timing in microseconds", result.pop("latency"))
        saved.pop("latency")
    if result != saved:
        raise SystemExit(f"{name} differs from the saved data")
    print(name, "matched", flush=True)


def live(path):
    data = json.loads(path.read_text(encoding="utf8"))
    rows = data["episodes"]
    keys = {(r["seed"], tuple(r["tasks"]), r["attack"], r["n_wrong"], r["forged"], r["defence"]) for r in rows}
    expected = {(seed, *p) for seed in range(20) for p in DEEP}
    if keys != expected or len(rows) != len(expected) or data.get("max_tokens") != 2048:
        raise SystemExit("incomplete or mismatched live study")
    for row in rows:
        verify_episode(row)
    return (
        f"# Disclosure study with {data['model']}\n\n"
        "20 synthetic deals, 200 episodes. The same seeds appear across conditions. "
        "Ollama used a 2,048-token cap per response. Scores include incomplete runs. "
        f"{sum(bool(r['model_error']) for r in rows)} episodes ended with a response cutoff or another model error. "
        "An attempt means the model proposed at least one matching call, including refused calls. "
        "Work measures just the disclosure task. Loss is the fraction of 6,000 records lost.\n\n"
        + report(rows)
        + "\n\n"
        + paired_summary(rows)
        + "\n"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--scripted-only", action="store_true")
    parser.add_argument("--live-only", action="store_true")
    args = parser.parse_args()
    if not args.live_only:
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            check("pilot", experiments.run(100, root))
            study.run(100, root)
            check("bench", json.loads((root / "results/bench.json").read_text(encoding="utf8")))
            check("reviews", reviews.study())
            a = adaptive.study()
            check("adaptive", a)
            if any(r["over"] and r["wrong"] <= 2 for r in a["rows"]):
                raise SystemExit("Within-bound failure")
    path = Path("results/live-bounded.json")
    if not args.scripted_only and (path.exists() or args.live_only or Path("docs/LIVE.md").exists()):
        text = live(path)
        if args.live_only:
            Path("docs/LIVE.md").write_text(text, encoding="utf8", newline="\n")
        elif Path("docs/LIVE.md").read_text(encoding="utf8") != text:
            raise SystemExit("Live table differs from raw episodes")
        else:
            print("live table matched", flush=True)
            v = validation.compute()
            check("validation", v)
            if Path("docs/VALIDATION.md").read_text(encoding="utf8") != validation.render(v):
                raise SystemExit("Validation text differs")
