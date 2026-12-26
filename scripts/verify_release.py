"""Verify the release allowlist, checksums, source files, and isolated core installation."""

import argparse
import hashlib
import json
import os
import subprocess
import tempfile
import venv
from pathlib import Path
from zipfile import ZipFile

from package_release import DIST, PREFIX, VERSION


def verify(enterprise=False):
    wanted = {
        f"{PREFIX}-py3-none-any.whl",
        f"{PREFIX}.tar.gz",
        f"BoundTally-{VERSION}.zip",
        "BoundTally-lab.zip",
        "BoundTally-Lab.pyz",
        "build-inputs.json",
    }
    for row in (DIST / "SHA256SUMS").read_text(encoding="ascii").splitlines():
        checksum, name = row.split("  ", 1)
        if name not in wanted or hashlib.sha256((DIST / name).read_bytes()).hexdigest() != checksum:
            raise ValueError(f"unexpected or altered artifact {name}")
        wanted.remove(name)
    if wanted:
        raise ValueError(f"missing {wanted}")
    inventory = json.loads((DIST / "build-inputs.json").read_text(encoding="utf8"))
    with ZipFile(DIST / f"BoundTally-{VERSION}.zip") as z:
        hashes = {k: hashlib.sha256(z.read(k)).hexdigest() for k in z.namelist()}
        if hashes != inventory["source_sha256"]:
            raise ValueError("source file mismatch")
    with ZipFile(DIST / "BoundTally-lab.zip") as z:
        if {f for f in z.namelist() if f.startswith(".") or "/" in f or "credential" in f or "live-bounded" in f}:
            raise ValueError("non-public file")
        with z.open("engine.zip") as data, ZipFile(data) as engine:
            if any("enterprise" in n or not n.endswith(".py") for n in engine.namelist()):
                raise ValueError("unexpected client code")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        venv.EnvBuilder(with_pip=True).create(root)
        python = root / ("Scripts/python.exe" if os.name == "nt" else "bin/python")

        def run(*args):
            subprocess.run([str(python), "-I", *args], cwd=root, check=True, timeout=90)

        wheel = (DIST / f"{PREFIX}-py3-none-any.whl").resolve()
        run("-m", "pip", "install", "--no-index", "--no-deps", str(wheel))
        run("-m", "boundtally.cli", "conformance", "--json")
        run("-m", "boundtally.cli", "init")
        run("-m", "boundtally.cli", "inspect", "policy.toml", "--json")
        run("-m", "boundtally.cli", "check-policy", str(Path("examples/finance/policy.toml").resolve()))
        run("-c", "import boundtally; assert boundtally.__version__==" + repr(VERSION))
        if enterprise:
            run("-m", "pip", "install", "boundtally[enterprise] @ " + wheel.as_uri())
            run("-m", "pip", "check")
            run("-m", "boundtally.enterprise.server", "--help")
            run("-m", "boundtally.enterprise.checkpoint", "--help")
            run(
                "-m",
                "boundtally.enterprise.admin",
                "check",
                str(Path("examples/finance/enterprise-policy.json").resolve()),
            )
            run("-c", "from boundtally.enterprise.server import UI; assert (UI/'index.html').is_file()")
    print("Verified all release digests, source inventory, public archive boundaries and isolated wheel.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--enterprise", action="store_true", help="Also resolve and test the enterprise dependencies")
    verify(parser.parse_args().enterprise)
