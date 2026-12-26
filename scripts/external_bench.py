"""Fetch verified public inputs, then replay without networking or model credentials."""

import argparse
import concurrent.futures
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path, PurePosixPath
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
STUDY = ROOT / "research"
LOCK = STUDY / "upstream.json"
REPORT = ROOT / "results/external.json"
CACHE = ROOT / "build/references"
IMAGE = "boundtally-replay:1"


BANK_LOCK = STUDY / "banking-inputs.json"


def sources(banking=False):
    entries = json.loads(LOCK.read_text(encoding="utf8"))["repositories"]
    if banking:
        extra = json.loads(BANK_LOCK.read_text(encoding="utf8"))
        dojo = next(entry for entry in entries if entry["id"] == 5)
        dojo["inputs"].update(extra["files"]["5"])
        entries.append(dict(repository=extra["upstream"], commit=extra["revision"], id=11, inputs=extra["files"]["11"]))
    for entry in entries:
        if not (
            re.fullmatch(r"[\w.-]+/[\w.-]+", entry["repository"])
            and re.fullmatch("[a-f0-9]{40}", entry["commit"])
            and type(entry["id"]) is int
        ):
            raise ValueError("invalid upstream revision")
        for name, digest in entry["inputs"].items():
            if not re.fullmatch(r"[\w./-]+", name) or ".." in PurePosixPath(name).parts or name.startswith("/"):
                raise ValueError("invalid input path")
            relative = Path(str(entry["id"])) / name
            yield relative, f"https://raw.githubusercontent.com/{entry['repository']}/{entry['commit']}/{name}", digest


def stage(item, directory, offline):
    relative, url, digest = item
    cached = CACHE / relative
    if cached.exists():
        data = cached.read_bytes()
    elif offline:
        raise FileNotFoundError(f"missing cached input {relative}")
    else:
        with urlopen(url, timeout=45) as response:
            data = response.read(2_000_000)
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"unexpected input bytes for {relative}")
    if not cached.exists():
        cached.parent.mkdir(parents=True, exist_ok=True)
        cached.write_bytes(data)
    dest = directory / relative
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)


def execute(smoke, offline, demand=False, banking=False):
    CACHE.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=ROOT / "build") as tmp:
        # Expose only the public subtree. The temp root is private (0700 on POSIX).
        inputs = Path(tmp) / "public"
        inputs.mkdir()
        with concurrent.futures.ThreadPoolExecutor(6) as pool:
            list(pool.map(lambda item: stage(item, inputs, offline), sources(banking)))
        if sys.platform != "win32":
            for path in (inputs, *inputs.rglob("*")):
                path.chmod(0o755 if path.is_dir() else 0o644)
        if not offline:
            subprocess.run(
                ["docker", "build", "--platform=linux/amd64", "-t", IMAGE, "-"],
                input=(STUDY / "Dockerfile").read_bytes(),
                check=True,
                timeout=600,
            )
        args = [
            "docker",
            "run",
            "--rm",
            "--platform=linux/amd64",
            "--network=none",
            "--read-only",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--user=65534:65534",
            "--memory=1g",
            "--pids-limit=80",
            "--tmpfs=/tmp:rw,noexec,nosuid,size=64m",
            "-e",
            "PYTHONPATH=/project:/refs/1/sim:/refs/2:/refs/5/src:/refs/11",
            "-v",
            f"{inputs}:/refs:ro",
            "-v",
            f"{ROOT / 'src/boundtally'}:/project/boundtally:ro",
            "-v",
            f"{STUDY}:/work:ro",
            IMAGE,
            "python",
            "/work/banking_check.py" if banking else "/work/demand.py" if demand else "/work/replay.py",
        ]
        if smoke:
            args.append("--smoke")
        data = subprocess.check_output(args, timeout=600)
    result = json.loads(data)
    result["lock_sha256"] = hashlib.sha256(LOCK.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    if banking:
        result["banking_sha256"] = hashlib.sha256(BANK_LOCK.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--offline", action="store_true", help="reuse cached inputs and local replay image")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--smoke", action="store_true", help="three windows per experiment without writing")
    mode.add_argument("--save", action="store_true", help="replace the reference report")
    parser.add_argument("--demand", action="store_true", help="test the separate demand sensitivity study")
    parser.add_argument("--banking", action="store_true", help="compare offline scripted banking controls")
    args = parser.parse_args()
    if args.banking and (args.demand or args.smoke):
        parser.error("use --banking separately")
    if args.demand and args.smoke:
        parser.error("the sensitivity study requires all windows")
    report = execute(args.smoke, args.offline, args.demand, args.banking)
    path = REPORT.with_name("demand.json") if args.demand else REPORT
    if args.banking:
        path = REPORT.with_name("banking.json")
        for name, run in report["policies"].items():
            print(name, run["summary"])
    elif args.demand:
        for name, profile in report["profiles"].items():
            print(name, profile["gamma1"], profile["gamma2"])
    else:
        print(
            "AgentDojo reference tasks passed",
            sum(r["utility"] for r in report["banking"]["reference_unlimited"].values()),
        )
        for variant in ("uniform", "skew"):
            print(variant, report[variant]["summary"])
    if args.save:
        path.write_text(
            json.dumps(report, sort_keys=True, indent=2, allow_nan=False) + "\n", encoding="utf8", newline="\n"
        )
    elif not args.smoke:
        if report != json.loads(path.read_text(encoding="utf8")):
            raise ValueError("results differ from published report")
        print("All external replay results reproduced.")


if __name__ == "__main__":
    main()
