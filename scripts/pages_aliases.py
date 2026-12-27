"""Stage script-free redirects for old GitHub Pages article URLs after site.py."""

import re
from pathlib import Path

from check_public import check_asset

BUILD = Path(__file__).resolve().parents[1] / "build"


def checked(path, *, directory=False):
    # Reject redirected paths, including Windows directory junctions.
    valid = path.is_dir() if directory else path.is_file()
    if not valid or path.is_symlink() or path.resolve(strict=True) != path:
        raise ValueError("expected a regular build directory or file")
    return path


def redirect(stem):
    if not re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", stem) or re.fullmatch(r"CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9]|INDEX", stem):
        raise ValueError("unexpected article name")
    href = f"../{stem}.html"
    title = stem.replace("_", " ")
    return f"""<!doctype html>
<html lang="en"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy"
 content="default-src 'none'; style-src 'self'; img-src 'self'; base-uri 'none'">
<meta http-equiv="refresh" content="0; url={href}">
<link rel="canonical" href="{href}">
<title>{title} | BoundTally</title>
<link rel="stylesheet" href="../reader.css">
<link rel="icon" href="../mark.svg"></head><body>
<main class="wrap moved"><div class="eyebrow">BoundTally / {title}</div><h1>This article has moved.</h1>
<p>If the new reader doesn't open automatically, follow the link below.</p>
<a href="{href}">Open article &rarr;</a></main></body></html>
""".encode()


def main():
    build = checked(BUILD, directory=True)
    site = checked(build / "site", directory=True)
    files = checked(build / "site-files.txt").read_text(encoding="utf8").splitlines()
    aliases = {}
    for name in files:
        if name == "index.html" or not name.lower().endswith(".html"):
            continue
        stem = name.removesuffix(".html")
        body = redirect(stem)
        checked(site / name)
        check_asset("index.html", body)
        alias = stem + ".md"
        if alias in aliases or alias in files:
            raise ValueError("duplicate or conflicting article alias")
        aliases[alias] = body
    if not aliases:
        raise ValueError("no HTML articles in manifest, run scripts/site.py first")

    root = build / "page-aliases"
    root.mkdir(exist_ok=True)
    checked(root, directory=True)
    if any(child.name not in aliases for child in root.iterdir()):
        raise ValueError("unexpected entry in page-aliases")
    for alias, body in aliases.items():
        folder = root / alias
        folder.mkdir(exist_ok=True)
        checked(folder, directory=True)
        if any(child.name != "index.html" for child in folder.iterdir()):
            raise ValueError("unexpected entry in article alias")
        target = folder / "index.html"
        if not target.exists():
            with target.open("xb") as output:
                output.write(body)
        if checked(target).read_bytes() != body:
            raise ValueError("existing alias differs from generated redirect")
    print(f"Verified {len(aliases)} legacy article redirects in build/page-aliases")


if __name__ == "__main__":
    main()
