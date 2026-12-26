"""Safety checks for release and repository contents. All fixtures are synthetic."""

import io
import runpy
from pathlib import Path
from zipfile import ZipFile

import pytest

guard = runpy.run_path(str(Path(__file__).parents[1] / "scripts" / "check_public.py"))


@pytest.mark.parametrize(
    "path",
    [
        "private/note.md",
        "results/Credentials.json",
        ".env.production",
        "config/key.pem",
        "build/test.json",
        "notes/proposal.pdf",
        "results/example.sqlite",
        "../test.py",
        ".agentshield/demo/access.json",
        "src/notes/fellowship-draft.md",
    ],
)
def test_sensitive_paths(path):
    with pytest.raises(ValueError):
        guard["check"](path, b"example")


@pytest.mark.parametrize(
    "body",
    [
        b"Authorization: Bearer " + b"x" * 36,
        b"connection = " + b"postgresql:" + b"//user:" + b"value@database.invalid",
        b"-----BEGIN " + b"PRIVATE KEY-----",
        b"opaque content" + bytes(10),
        b"password=" + b"'" + b"q" * 40 + b"'",
    ],
)
def test_private_contents_do_not_appear_in_errors(body):
    with pytest.raises(ValueError) as exc:
        guard["check"]("docs/setup.md", body)
    assert body.decode() not in str(exc.value)


def test_browser_archive_boundaries():
    data = io.BytesIO()
    with ZipFile(data, "w") as z:
        z.writestr("agentshield/enterprise/server.py", "")
    with pytest.raises(ValueError):
        guard["check_asset"]("engine.zip", data.getvalue())
    guard["check"]("src/agentshield/kernel.py", b"def decide(): pass")
