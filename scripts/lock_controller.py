"""Refresh the Linux amd64 controller lock in the exact interpreter used by the image."""

import json
import re
import subprocess
import tomllib
from pathlib import Path
from urllib.parse import urlparse


def main():
    base = Path("deploy/Dockerfile").read_text().splitlines()[0].split()[1]
    deps = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf8"))["project"]["optional-dependencies"][
        "enterprise"
    ]
    args = [
        "docker",
        "run",
        "--rm",
        "--platform",
        "linux/amd64",
        "--read-only",
        "--cap-drop",
        "ALL",
        "--tmpfs",
        "/tmp:rw,nosuid,size=128m",
        base,
        "python",
        "-m",
        "pip",
        "install",
        "--quiet",
        "--disable-pip-version-check",
        "--ignore-installed",
        "--no-cache-dir",
        "--only-binary=:all:",
        "--dry-run",
        "--report",
        "-",
        *deps,
    ]
    report = json.loads(subprocess.check_output(args, timeout=180))
    lines = []
    for package in report["install"]:
        meta = package["metadata"]
        link = package["download_info"]
        url = urlparse(link["url"])
        sha = link["archive_info"]["hashes"]["sha256"]
        if (
            url.scheme != "https"
            or url.hostname != "files.pythonhosted.org"
            or not url.path.endswith(".whl")
            or not re.fullmatch("[a-f0-9]{64}", sha)
        ):
            raise ValueError("unexpected package origin or format")
        name = re.sub(r"[-_.]+", "-", meta["name"].lower())
        lines.append(f"{name}=={meta['version']} --hash=sha256:{sha}")
    if not lines:
        raise ValueError("empty resolution")
    Path("deploy/controller-lock.txt").write_text("\n".join(sorted(lines)) + "\n", encoding="ascii", newline="\n")
    print(f"Locked {len(lines)} controller wheels for linux/amd64.")


if __name__ == "__main__":
    main()
