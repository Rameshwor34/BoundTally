"""From the repository root, run npm ci --prefix site first."""

import json
import runpy
import shutil
import subprocess
from pathlib import Path
from zipfile import ZipFile, ZipInfo

from check_public import check_asset

from boundtally import Charge, Overdraw, RobustLedger


def invoice_example():
    """Replay the worked example through the same reservation path as the core."""
    prior = [
        Charge("loss", 150, 100, "A"),
        Charge("loss", 130, 80, "A"),
        Charge("loss", 160, 120, "B"),
        Charge("loss", 180, 40, "C"),
    ]
    invoice = Charge("loss", 50, 50, "A")
    budget = 1000
    scenarios = []
    for gamma in range(4):
        ledger = RobustLedger("example", {"loss": budget}, gamma)
        for charge in prior:
            ledger.commit(ledger.reserve([charge]))
        before = ledger.exposure("loss")
        try:
            ledger.commit(ledger.reserve([invoice]))
        except Overdraw as exc:
            proposed = exc.exposure
            accepted = False
        else:
            proposed = ledger.exposure("loss")
            accepted = True
        retained = ledger.exposure("loss")
        if retained != (proposed if accepted else before) or accepted != (proposed <= budget):
            raise ValueError("invoice outcome disagrees with the reservation")
        scenarios.append(dict(before=before, proposed=proposed, accepted=accepted, left=budget - retained))
    totals = {}
    for charge in [*prior, invoice]:
        totals[charge.cls] = totals.get(charge.cls, 0) + charge.deviation
    return dict(
        budget=budget,
        nominal=sum(c.nominal for c in prior) + invoice.nominal,
        vendors=sorted(totals.items(), key=lambda item: -item[1]),
        scenarios=scenarios,
    )


out = Path("build/site")
out.mkdir(parents=True, exist_ok=True)
assets = [
    "index.html",
    "mark.svg",
    "app.js",
    "product.js",
    "worker.js",
    "demo.py",
    "style.css",
    "reader.css",
    "reader.js",
]
runtime = ["pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "pyodide-lock.json", "python_stdlib.zip"]
for name in assets:
    shutil.copy(Path("site") / name, out)
for name in runtime:
    shutil.copy(Path("site/node_modules/pyodide") / name, out)
shutil.copy("LICENSE", out / "LICENSE.txt")
shutil.copy("site/NOTICE.txt", out / "NOTICE.txt")
with ZipFile(out / "engine.zip", "w") as z:
    modules = {
        "boundtally": (
            "__init__",
            "audit",
            "capabilities",
            "effects",
            "kernel",
            "ledger",
            "provenance",
            "reports",
            "policy",
            "inspection",
            "rpc",
        ),
        "dealroom": ("__init__",),
        "dealroom/bench": ("__init__", "agents", "deal", "defences", "env"),
    }
    for package, names in modules.items():
        for name in names:
            relative = f"{package}/{name}.py"
            z.writestr(ZipInfo(relative), Path("src", relative).read_text(encoding="utf8").encode())
studies = (
    "bench",
    "pilot",
    "reviews",
    "adaptive",
    "validation",
    "external",
    "demand",
    "banking",
    "batch",
    "distributions",
    "coverage",
)
for name in studies:
    shutil.copy(f"results/{name}.json", out)
documents = (
    "BENCH",
    "THEORY",
    "RESULTS",
    "THREAT_MODEL",
    "V04",
    "LIVE",
    "PROTOCOL",
    "VALIDATION",
    "EXTERNAL",
    "DEMAND",
    "BANKING",
    "MEASUREMENTS",
    "GOVERNANCE",
    "COVERAGE",
)
subprocess.run(
    ["node", "site/render.cjs", str(out), *documents],
    input=json.dumps(invoice_example()).encode(),
    check=True,
)
demo = runpy.run_path("site/demo.py")["simulate"]()
(out / "initial.json").write_text(json.dumps(demo), encoding="utf8")

# Publish only summaries. The original model traces stay out of the static site.
live = Path("docs/LIVE.md")
lines = live.read_text(encoding="utf8").splitlines()
rows = [line.strip("|").split("|") for line in lines if line.count("|") == 10 and not line.startswith("|---")]
if len(rows) != 11:
    raise ValueError("expected the header and ten conditions in docs/LIVE.md")
(out / "model.json").write_text(json.dumps({"note": lines[2], "rows": rows}), encoding="utf8")
files = assets + runtime + ["math.css", "engine.zip", "model.json", "initial.json", "LICENSE.txt", "NOTICE.txt"]
files += [f"{name}.html" for name in documents] + [f"{name}.json" for name in studies]
for filename in files:
    path = out / filename
    if path.is_symlink():
        raise ValueError("unexpected public symlink")
    check_asset(filename, path.read_bytes())
Path("build/site-files.txt").write_text("\n".join(sorted(files)) + "\n", encoding="utf8")
