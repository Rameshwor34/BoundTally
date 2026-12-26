"""Check the Git index and release archives without echoing matching file content."""

import io
import re
import subprocess
from pathlib import PurePosixPath
from zipfile import ZipFile

HIDDEN_DIRS = {
    "private",
    ".boundtally",
    ".agentshield",
    ".git",
    ".ssh",
    ".aws",
    "node_modules",
    ".venv",
    "build",
    "dist",
    "secrets",
}
RESTRICTED = re.compile(
    r"(?i)(?:^|[./_-])(?:credentials?|secrets?|fellowship|application[ _-]draft|id_rsa|id_ed25519)(?:[./_ -]|$)"
    r"|\.(?:pdf|docx?|pfx|key|pem|kdbx|p12|sqlite3?|db|dump|pgpass|log|bak|tar|gz|7z|zip|pyz|env)$"
)
PRIVATE_MATERIAL = [
    re.compile(rb"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----"),
    re.compile(rb"(?:gh[pousr]_[a-zA-Z0-9]{24,}|github_pat_[a-zA-Z0-9_]{24,}|sk-[a-zA-Z0-9_-]{24,})"),
    re.compile(rb"(?i)\b(?:postgres(?:ql)?|https?)://[^/\s\"'{}]+:[^/\s\"'{}]+@"),
    re.compile(rb"(?i)\b(?:bearer|basic) [a-z0-9_+/=.-]{24,}"),
    re.compile(
        rb"(?i)[\"']?(?:api[_-]?key|password|token|secret|access[_-]?key)[\"']?\s*[:=]\s*[\"'][a-z0-9_./+=-]{16,}"
    ),
    re.compile(rb"(?i)(?:[a-z]:\\+users\\+|/(?:users|home)/[a-z0-9_.-]+/)"),
]


def check(path, body):
    name = PurePosixPath(path.replace("\\", "/").casefold())
    if (
        name.is_absolute()
        or ".." in name.parts
        or HIDDEN_DIRS.intersection(name.parts)
        or any(p.startswith(".env") for p in name.parts)
        or RESTRICTED.search(name.as_posix())
    ):
        raise ValueError("private or unsupported path")
    if b"\0" in body:
        raise ValueError("unexpected binary file")
    if any(pattern.search(body) for pattern in PRIVATE_MATERIAL):
        raise ValueError("potential secret or local profile path")


def check_asset(name, body):
    if PurePosixPath(name).name != name or "\\" in name:
        raise ValueError("unexpected client path")
    if name == "engine.zip":
        with ZipFile(io.BytesIO(body)) as archive:
            for member in archive.namelist():
                if "enterprise" in member or not member.endswith(".py"):
                    raise ValueError("unsupported engine component")
                check(member, archive.read(member))
    elif name not in {"python_stdlib.zip", "pyodide.asm.wasm"}:
        check(name, body)


def index():
    # Inspect staged bytes, even when the local copy has since been edited.
    records = subprocess.check_output(["git", "ls-files", "--stage", "-z"]).split(b"\0")
    files = []
    for record in filter(None, records):
        meta, path = record.split(b"\t", 1)
        mode, oid, stage = meta.split()
        if mode not in {b"100644", b"100755"} or stage != b"0":
            raise ValueError("unsupported file type or unresolved index")
        files.append((path.decode(), oid))
    batch = subprocess.run(
        ["git", "cat-file", "--batch"], input=b"".join(oid + b"\n" for _, oid in files), check=True, capture_output=True
    )
    stream = io.BytesIO(batch.stdout)
    for i, (path, expected) in enumerate(files, 1):
        oid, kind, length = stream.readline().split()
        if oid != expected or kind != b"blob":
            raise ValueError("unexpected Git object")
        body = stream.read(int(length))
        if stream.read(1) != b"\n":
            raise ValueError("unexpected blob size")
        try:
            check(path, body)
        except ValueError as exc:
            raise ValueError(f"index entry {i}: {exc}") from None
    return len(files)


if __name__ == "__main__":
    print("Checked indexed paths and file contents", index())
