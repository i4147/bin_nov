#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a CLI that downloads the best matching PyPI distribution for the running interpreter, with a rich progress bar and sha256 verification.

## Goal
Given a requirement such as "requests" or "requests==2.31.0", query the PyPI Simple JSON API, pick the highest compatible version (wheels preferred by tag fit, sdists as fallback), stream it to the destination directory (default ".") with checksum verification and a transient rich progress bar, and print the saved path on stdout.

## Interface
- Constants: PYPI = "https://pypi.org/simple/"; ACCEPT = "application/vnd.pypi.simple.v1+json"; CHUNK = 1024 * 1024; NO_TAG = 10**9 (sdist tag-priority sentinel).
- @dataclass(frozen=True, slots=True) Link: url: str, filename: str, requires_python: str | None = None, yanked: bool = False, sha256: str | None = None.
- current_tags() -> list[Tag]: cpython_tags(sys.version_info[:2]) first (only when interpreter_name() is "cp"), then compatible_tags(py, f"{interpreter_name()}{interpreter_version()}"); earlier entries have higher priority.
- fetch_links(client: httpx.Client, name: str) -> list[Link]: GET urljoin(PYPI, canonicalize_name(name) + "/") with the ACCEPT header, raise_for_status; each entry of the JSON "files" array becomes a Link with the absolute file URL, URL-decoded basename, requires-python, yanked flag, and sha256 taken from the "hashes" mapping.
- py_ok(spec: str | None) -> bool: empty or None is True; otherwise SpecifierSet(spec).contains(current major.minor, prereleases=True); InvalidSpecifier counts as True.
- select(links: list[Link], req: Requirement) -> tuple[Link, Version] | None: skip yanked links and links failing py_ok; wheels are parsed with parse_wheel_filename (invalid names skipped), must canonicalize to req.name, must satisfy req.specifier with prereleases allowed, and must contain at least one tag known to current_tags, their priority being the lowest such tag index; sdists (.tar.gz and .zip via parse_sdist_filename) get priority NO_TAG; the winner maximizes version first, then tag priority.
- download(client: httpx.Client, link: Link, dest_dir: Path) -> Path: creates dest_dir with parents; an existing destination logs "cached: {dest}" and returns it; otherwise streams to "{name}.part" through a transient rich Progress (filename field, bar, percentage, download size, speed, ETA) using content-length when present, hashing sha256 while streaming; a mismatch with link.sha256 raises ValueError("sha256 mismatch for {filename}"); the .part file is atomically renamed onto the destination; any failure removes the .part and re-raises; success logs "saved {dest}".
- main(argv: list[str] | None = None) -> int: argparse description "Download a package from PyPI."; positional requirement ("e.g. requests or 'requests==2.31.0'"); -d / --dest, type=Path, default Path() ("destination directory (default: .)"); -v / --verbose, action store_true. loguru writes to stderr at DEBUG when verbose else INFO, format "<level>{level: <8}</level> {message}". Uses one httpx.Client(follow_redirects=True, timeout=30.0). No match logs "no matching distribution for {requirement}" and returns 1; otherwise logs "selected {name} {version}", downloads to dest.expanduser().resolve(), prints the path, returns 0.

## Behavior & Invariants
- The printed path is the only stdout output; all diagnostics go through loguru on stderr.
- Downloads are resumable-free but crash-safe: a partial .part file never survives a failure.

## Constraints
 Third parties as used: httpx (Client with follow_redirects, stream, raise_for_status), packaging (requirements.Requirement; tags cpython_tags/compatible_tags/interpreter_name/interpreter_version; version Version/InvalidVersion; specifiers SpecifierSet/InvalidSpecifier; utils canonicalize_name/parse_wheel_filename/parse_sdist_filename/InvalidWheelFilename/InvalidSdistFilename — the utils and specifiers imports are local to the functions using them), loguru and rich.progress (imported locally in download/main). Entry: main() under the __main__ guard through SystemExit.
"""

from __future__ import annotations
import argparse
from dataclasses import dataclass
import hashlib
from pathlib import Path
import sys
from typing import TYPE_CHECKING, Any, Iterable
from urllib.parse import unquote, urljoin, urlparse

import httpx
from packaging.requirements import Requirement
from packaging.tags import Tag, compatible_tags, cpython_tags, interpreter_name, interpreter_version
from packaging.version import InvalidVersion, Version


PYPI: str = "https://pypi.org/simple/"
ACCEPT: str = "application/vnd.pypi.simple.v1+json"
CHUNK: int = 1024 * 1024
NO_TAG: int = 10**9


@dataclass(frozen=True, slots=True)
class Link:
    url: str
    filename: str
    requires_python: str | None = None
    yanked: bool = False
    sha256: str | None = None


def current_tags() -> list[Tag]:

    py = sys.version_info[:2]
    interp = f"{interpreter_name()}{interpreter_version()}"
    tags = list(cpython_tags(py)) if interpreter_name() == "cp" else []
    tags += list(compatible_tags(py, interp))
    return tags


def fetch_links(client: httpx.Client, name: str) -> list[Link]:

    from packaging.utils import canonicalize_name

    url = urljoin(PYPI, canonicalize_name(name) + "/")
    r = client.get(url, headers={"Accept": ACCEPT})
    r.raise_for_status()
    base = str(r.url)
    out = []
    for f in r.json().get("files", []):
        full = urljoin(base, f["url"])
        out.append(
            Link(
                url=full,
                filename=unquote(urlparse(full).path.rsplit("/", 1)[-1]),
                requires_python=f.get("requires-python"),
                yanked=bool(f.get("yanked")),
                sha256=(f.get("hashes") or {}).get("sha256"),
            )
        )
    return out


def py_ok(spec: str | None) -> bool:

    from packaging.specifiers import InvalidSpecifier, SpecifierSet

    if not spec:
        return True
    try:
        return SpecifierSet(spec).contains(f"{sys.version_info.major}.{sys.version_info.minor}", prereleases=True)
    except InvalidSpecifier:
        return True


def select(links: list[Link], req: Requirement) -> tuple[Link, Version] | None:

    from packaging.utils import (
        InvalidSdistFilename,
        InvalidWheelFilename,
        canonicalize_name,
        parse_sdist_filename,
        parse_wheel_filename,
    )

    tag_index = {t: i for i, t in enumerate(current_tags())}
    best_key: tuple[Version, int] | None = None
    best: tuple[Link, Version] | None = None
    for link in links:
        if link.yanked or not py_ok(link.requires_python):
            continue
        fn = link.filename
        if fn.endswith(".whl"):
            try:
                name, version, _, tags = parse_wheel_filename(fn)
            except (InvalidWheelFilename, InvalidVersion):
                continue
            if canonicalize_name(name) != canonicalize_name(req.name):
                continue
            if not req.specifier.contains(version, prereleases=True):
                continue
            prios = [tag_index[t] for t in tags if t in tag_index]
            if not prios:
                continue
            combined = min(prios)
        elif fn.endswith((".tar.gz", ".zip")):
            try:
                name, version = parse_sdist_filename(fn)
            except (InvalidSdistFilename, InvalidVersion):
                continue
            if canonicalize_name(name) != canonicalize_name(req.name):
                continue
            if not req.specifier.contains(version, prereleases=True):
                continue
            combined = NO_TAG
        else:
            continue
        key = (version, -combined)
        if best_key is None or key > best_key:
            best_key = key
            best = (link, version)
    return best


def download(client: httpx.Client, link: Link, dest_dir: Path) -> Path:

    from loguru import logger
    from rich.progress import BarColumn, DownloadColumn, Progress, TextColumn, TimeRemainingColumn, TransferSpeedColumn

    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / link.filename
    if dest.exists():
        logger.info("cached: {}", dest)
        return dest
    tmp = dest.with_name(dest.name + ".part")
    tmp.unlink(missing_ok=True)
    sha = hashlib.sha256()
    try:
        with Progress(
            TextColumn("[bold blue]{task.fields[filename]}", justify="right"),
            BarColumn(bar_width=None),
            "[progress.percentage]{task.percentage:>3.1f}%",
            "•",
            DownloadColumn(),
            "•",
            TransferSpeedColumn(),
            "•",
            TimeRemainingColumn(),
            transient=True,
        ) as progress:
            task = progress.add_task("download", filename=link.filename, total=None)
            with client.stream("GET", link.url) as r:
                r.raise_for_status()
                total = r.headers.get("content-length")
                if total and total.isdigit():
                    progress.update(task, total=int(total))
                with tmp.open("wb") as f:
                    for chunk in r.iter_bytes(CHUNK):
                        f.write(chunk)
                        sha.update(chunk)
                        progress.update(task, advance=len(chunk))
        if link.sha256 and sha.hexdigest() != link.sha256:
            msg = f"sha256 mismatch for {link.filename}"
            raise ValueError(msg)
        tmp.replace(dest)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise
    logger.success("saved {}", dest)
    return dest


def main(argv: list[str] | None = None) -> int:

    from loguru import logger

    ap = argparse.ArgumentParser(description="Download a package from PyPI.")
    ap.add_argument("requirement", help="e.g. requests or 'requests==2.31.0'")
    ap.add_argument("-d", "--dest", type=Path, default=Path(), help="destination directory (default: .)")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args(argv)
    logger.remove()
    logger.add(sys.stderr, level="DEBUG" if args.verbose else "INFO", format="<level>{level: <8}</level> {message}")
    req = Requirement(args.requirement)
    with httpx.Client(follow_redirects=True, timeout=30.0) as client:
        links = fetch_links(client, req.name)
        result = select(links, req)
        if result is None:
            logger.error("no matching distribution for {}", args.requirement)
            return 1
        link, version = result
        logger.info("selected {} {}", req.name, version)
        path = download(client, link, args.dest.expanduser().resolve())
        print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
