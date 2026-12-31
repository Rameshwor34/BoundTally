"""Compare pinned base package downloads. Read member sizes without installing or extracting code."""

import argparse
import configparser
import hashlib
import io
import json
import re
import tarfile
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import urlopen

LOCK = Path("research/distributions.json")
CACHE = Path("build/distribution-archives")
REPORT = Path("results/distributions.json")


def measure(row, offline, primary=False):
    url = urlsplit(row["url"])
    if url.scheme != "https" or url.netloc not in {"github.com", "files.pythonhosted.org", "registry.npmjs.org"}:
        raise ValueError("unexpected package source")
    method = "sha256" if "sha256" in row else "sha512"
    fingerprint = row[method]
    if not re.fullmatch(r"[a-f0-9]{64,128}", fingerprint):
        raise ValueError("invalid archive hash")
    cached = CACHE / fingerprint
    if cached.exists():
        data = cached.read_bytes()
    elif offline:
        raise ValueError("missing pinned package")
    else:
        with urlopen(row["url"], timeout=60) as response:
            data = response.read(20_000_000)
    if hashlib.new(method, data).hexdigest() != fingerprint:
        raise ValueError("archive differs from published digest")
    if not cached.exists():
        cached.write_bytes(data)
    commands = []
    if url.path.endswith(".whl"):
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            files = [member.file_size for member in archive.infolist() if not member.is_dir()]
            if primary:
                (entry,) = [n for n in archive.namelist() if n.endswith(".dist-info/entry_points.txt")]
                if archive.getinfo(entry).file_size > 65536:
                    raise ValueError("oversized CLI manifest")
                config = configparser.ConfigParser(interpolation=None)
                config.optionxform = str
                config.read_string(archive.read(entry).decode("utf8"))
                commands = sorted(config["console_scripts"])
    elif url.path.endswith(".tgz"):
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
            files = [member.size for member in archive if member.isfile()]
            if primary:
                manifest = archive.getmember("package/package.json")
                if not manifest.isfile() or manifest.size > 65536:
                    raise ValueError("invalid CLI manifest")
                metadata = json.load(archive.extractfile(manifest))
                if (metadata["name"], metadata["version"]) != (row["project"], row["version"]):
                    raise ValueError("package identity mismatch")
                commands = sorted(metadata["bin"])
    else:
        raise ValueError("unsupported archive")
    return len(data), sum(files), len(files), commands


def study(offline):
    raw = LOCK.read_bytes().replace(b"\r\n", b"\n")
    targets = json.loads(raw)["targets"]
    CACHE.mkdir(parents=True, exist_ok=True)
    rows = {}
    with ThreadPoolExecutor(6) as pool:
        for name, packages in targets.items():
            if len({p["url"] for p in packages}) != len(packages):
                raise ValueError("duplicate archive")
            (own,) = [i for i, p in enumerate(packages) if p["project"] == name]
            sizes = list(pool.map(measure, packages, [offline] * len(packages), [i == own for i in range(len(packages))]))
            rows[name] = dict(
                version=packages[own]["version"],
                archives=len(sizes),
                files=sum(s[2] for s in sizes),
                commands=sizes[own][3],
                dependencies=sum(s[0] for i, s in enumerate(sizes) if i != own),
                own_download=sizes[own][0],
                own_unpacked=sizes[own][1],
                download=sum(s[0] for s in sizes),
                unpacked=sum(s[1] for s in sizes),
            )
    return dict(schema=2, lock_sha256=hashlib.sha256(raw).hexdigest(), packages=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--save", action="store_true")
    args = parser.parse_args()
    result = study(args.offline)
    if args.save:
        with REPORT.open("x", encoding="utf8", newline="\n") as output:
            json.dump(result, output, indent=2, sort_keys=True)
            output.write("\n")
    elif result != json.loads(REPORT.read_text(encoding="utf8")):
        raise SystemExit("distribution results differ")
    for name, stats in result["packages"].items():
        print(name, stats)
