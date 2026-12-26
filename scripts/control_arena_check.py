"""Build and test only the optional ControlArena integration, with synthetic data."""

import argparse
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IMAGE = "agentshield-arena:20.1.1"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--offline", action="store_true", help="reuse a previously built image")
    if not parser.parse_args().offline:
        subprocess.run(
            ["docker", "build", "--platform=linux/amd64", "-t", IMAGE, "-f", "research/arena.Dockerfile", "research"],
            cwd=ROOT,
            timeout=900,
            check=True,
        )
    subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--platform=linux/amd64",
            "--network=none",
            "--read-only",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--user=65534:65534",
            "--memory=2g",
            "--pids-limit=100",
            "--tmpfs=/tmp:rw,noexec,nosuid,size=128m",
            "--tmpfs=/usr/local/lib/python3.12/site-packages/control_arena/.cache:rw,noexec,nosuid,size=32m",
            "-v",
            f"{ROOT / 'src/agentshield'}:/project/agentshield:ro",
            "-v",
            f"{ROOT / 'src/dealroom'}:/project/dealroom:ro",
            "-v",
            f"{ROOT / 'research'}:/work:ro",
            "-e",
            "PYTHONPATH=/project",
            IMAGE,
            "python",
            "/work/check_arena.py",
        ],
        check=True,
        timeout=180,
    )


if __name__ == "__main__":
    main()
