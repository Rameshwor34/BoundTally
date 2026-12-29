"""Build the source ZIP, static ZIP, offline zipapp and checksum list from the tested distribution."""

import hashlib
import json
import sys
import tarfile
import tomllib
from importlib import metadata
from pathlib import Path, PurePosixPath
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from check_public import check, check_asset

DIST = Path("dist/release")
VERSION = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf8"))["project"]["version"]
PREFIX = f"boundtally-{VERSION}"


def write(archive, name, data):
    info = ZipInfo(name)
    info.external_attr = 0o100644 << 16
    archive.writestr(info, data, compress_type=ZIP_DEFLATED)


def bundle():
    sdist = DIST / f"{PREFIX}.tar.gz"
    wheel = DIST / f"{PREFIX}-py3-none-any.whl"
    source = DIST / f"BoundTally-{VERSION}.zip"
    site = DIST / "BoundTally-lab.zip"
    launcher = DIST / "BoundTally-Lab.pyz"
    with tarfile.open(sdist) as tar, ZipFile(source, "w") as z:
        paths = set()
        for item in sorted(tar.getmembers(), key=lambda entry: entry.name):
            path = PurePosixPath(item.name).relative_to(PREFIX)
            if item.isdir() or ".egg-info" in str(path) or str(path) in {"PKG-INFO", "setup.cfg"}:
                continue
            if not item.isfile() or ".." in path.parts or set(path.parts) & {"private", "node_modules", ".env", ".git"}:
                raise ValueError(f"unexpected archive member {path}")
            if path.parts[0] == "results" and path.name not in {
                "bench.json",
                "pilot.json",
                "adaptive.json",
                "reviews.json",
                "live-bounded.json",
                "validation.json",
                "controller.json",
                "external.json",
                "demand.json",
                "banking.json",
                "batch.json",
                "coverage.json",
                "distributions.json",
                "qwen2.5-7b.json",
            }:
                raise ValueError(f"unexpected results file {path}")
            if (
                path.parts[0] == "results"
                and path.name == "qwen2.5-7b.json"
                and str(path) != "results/models/qwen2.5-7b.json"
            ):
                raise ValueError("unexpected model archive")
            paths.add(str(path))
            data = tar.extractfile(item).read()
            check(str(path), data)
            write(z, f"BoundTally/{path}", data)
        needed = {
            "results/live-bounded.json",
            "results/validation.json",
            "results/external.json",
            "results/demand.json",
            "research/demand.py",
            "research/banking_check.py",
            "research/banking-inputs.json",
            "results/banking.json",
            "docs/BANKING.md",
            "docs/MEASUREMENTS.md",
            "docs/BATCH.md",
            "docs/GOVERNANCE.md",
            "docs/COVERAGE.md",
            "research/coverage.py",
            "results/coverage.json",
            "scripts/action_summary.py",
            "src/boundtally/enterprise/governance.py",
            "research/distributions.json",
            "results/batch.json",
            "results/distributions.json",
            "scripts/distribution_study.py",
            "scripts/batch_bench.py",
            "src/boundtally/evidence.py",
            "docs/INTEGRATIONS.md",
            "docs/PILOT.md",
            "site/product.js",
            "src/boundtally/session.py",
            "src/boundtally/langchain.py",
            "src/boundtally/inspection.py",
            "SECURITY.md",
            "docs/DEMAND.md",
            "research/upstream.json",
            "research/replay.py",
            "research/dealroom_setting.py",
            "research/check_arena.py",
            "research/arena-linux.txt",
            "research/arena.Dockerfile",
            "research/arena.Dockerfile.dockerignore",
            "scripts/control_arena_check.py",
            "research/Dockerfile",
            "action.yml",
            "docs/EXTERNAL.md",
            "docs/ENTERPRISE.md",
            "docs/OPERATIONS.md",
            "deploy/Dockerfile",
            "deploy/Dockerfile.dockerignore",
            "deploy/compose.yaml",
            "deploy/controller-lock.txt",
            "deploy/probe.py",
            "scripts/check_public.py",
            "scripts/restore_drill.py",
            "docs/PROTOCOL.md",
            "src/boundtally/enterprise/ui/index.html",
            "src/boundtally/enterprise/schema.sql",
            "docs/LIVE.md",
            "scripts/site.py",
            "scripts/pages_aliases.py",
            "site/render.cjs",
            "site/notation.cjs",
            "site/reader.js",
            "site/reader.css",
            "docs/THEORY.md",
            "tests/toy_mcp_server.py",
            "examples/finance/approved_invoices.csv",
            "site/package-lock.json",
            "src/boundtally/cli.py",
        }
        if needed - paths:
            raise ValueError(f"incomplete source archive: {needed - paths}")
    files = Path("build/site-files.txt").read_text(encoding="utf8").splitlines()
    with ZipFile(site, "w") as website, ZipFile(launcher, "w") as app:
        write(app, "__main__.py", Path("scripts/launch_lab.py").read_bytes())
        for name in sorted(files):
            if Path(name).name != name or name.startswith("."):
                raise ValueError(name)
            payload = (Path("build/site") / name).read_bytes()
            check_asset(name, payload)
            if (
                name in ("python_stdlib.zip", "pyodide.asm.wasm")
                and payload != Path("site/node_modules/pyodide", name).read_bytes()
            ):
                raise ValueError("runtime does not match installed distribution")
            write(website, name, payload)
            write(app, "site/" + name, payload)
    for path in (wheel, source, site, launcher):
        with ZipFile(path) as z:
            if z.testzip() is not None:
                raise ValueError(f"unreadable archive: {path}")
    with ZipFile(wheel) as archive:
        for part in ("schema.sql", "ui/index.html", "ui/console.js", "ui/console.css"):
            if archive.read("boundtally/enterprise/" + part) != Path("src/boundtally/enterprise", part).read_bytes():
                raise ValueError("wheel content differs")
    with ZipFile(site) as archive, ZipFile(source) as tree:
        if set(archive.namelist()) != set(files):
            raise ValueError("unexpected public file")
        inputs = {f: hashlib.sha256(tree.read(f)).hexdigest() for f in sorted(tree.namelist())}
    lock = json.loads(Path("site/package-lock.json").read_text(encoding="utf8"))
    modules = {
        name: dict(version=item["version"], integrity=item.get("integrity"))
        for name, item in lock["packages"].items()
        if name
    }
    python = {d.metadata["Name"]: d.version for d in metadata.distributions() if d.metadata.get("Name")}
    inventory = DIST / "build-inputs.json"
    inventory.write_text(
        json.dumps(
            dict(
                version=VERSION,
                python_version=sys.version.split()[0],
                source_sha256=inputs,
                python_environment=python,
                npm_lock=modules,
                enterprise_requirements=tomllib.loads(Path("pyproject.toml").read_text(encoding="utf8"))["project"][
                    "optional-dependencies"
                ]["enterprise"],
            ),
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf8",
        newline="\n",
    )
    manifest = [
        hashlib.sha256(p.read_bytes()).hexdigest() + "  " + p.name
        for p in (wheel, sdist, source, site, launcher, inventory)
    ]
    (DIST / "SHA256SUMS").write_text("\n".join(manifest) + "\n", encoding="ascii", newline="\n")
    print("\n".join(manifest))


if __name__ == "__main__":
    bundle()
