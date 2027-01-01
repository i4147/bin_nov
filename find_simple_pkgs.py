#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a scanner that finds structurally trivial, pure-Python, non-editable distributions installed in the system (base-interpreter) site-packages and writes their names to found.txt.

## Goal
Scan the system site-packages of the base interpreter (venv-independent, on Termux the Android Python install), identify distributions that are (a) pure Python with no compiled extensions anywhere inside, (b) not editable installs, and (c) structurally trivial: either a single top-level module file <name>.py, or a single top-level package directory containing only __init__.py, or __init__.py plus exactly one other .py file. Print each match as a detail line and write the matched distribution names (deduplicated, one per line, UTF-8) to found.txt in the current working directory.

## Interface
Constants (part of the contract):
- BINARY_SUFFIXES: tuple of ".so", ".pyd", ".dylib", ".dll", ".a", ".lib".
- AUX_SUFFIXES: tuple of ".dist-info", ".egg-info", ".egg-link", ".pth".
- PYCACHE: "__pycache__".

Dataclasses (frozen):
- Candidate(name: str, version: str, top: str, root: pathlib.Path) — what a worker needs to inspect one distribution.
- Match(name: str, version: str, kind: str, top: str, path: pathlib.Path) — kind is "module" or "package".

Functions:
- system_site_dirs() -> list[pathlib.Path]: resolve purelib and platlib of the BASE interpreter by calling sysconfig.get_path with vars mapping base, platbase, installed_base, installed_platbase to sys.base_prefix / sys.base_exec_prefix; resolved, deduplicated, existing directories only; if that yields nothing, fall back to plain sysconfig.get_path calls (no vars).
- _is_editable(dist: importlib.metadata.Distribution, files: list[pathlib.PurePath]) -> bool: True when direct_url.json parses to a dict whose dir_info is a dict with editable exactly True (PEP 610), or when any recorded file name starts with "__editable__" (PEP 660) or ends with ".egg-link" (legacy setup.py develop).
- _top_levels(dist, files) -> set[str]: set of first path parts from the recorded files, excluding "..", __pycache__, and any top whose lowercase form ends with an AUX_SUFFIXES entry; if empty, fall back to lines of top_level.txt.
- collect_candidates(site_dirs: list[pathlib.Path]) -> list[Candidate]: iterate importlib.metadata.distributions(path=[str(p) for p in site_dirs]); skip editable installs; skip distributions whose top-level set does not have exactly one element; deduplicate on (name.lower(), version, root); root comes from locate_file("") resolved, or the current working directory on failure. Missing name/version become "?".
- _is_pure_python(top_path: pathlib.Path) -> bool: a file is pure when its name lacks a BINARY_SUFFIXES ending; a directory is pure when a recursive walk finds no file with a binary suffix.
- _classify(top_path) -> str | None: a file is "module" only if its suffix is ".py"; a directory is "package" only if (ignoring __pycache__) it contains no subdirectories, no non-.py files, and its sorted .py names are exactly ["__init__.py"] or ["__init__.py", one other .py]; anything else None.
- _check_candidate(cand) -> Match | None: candidate passes only if root/top exists, is pure Python, and classifies.
- _check_candidate_safe(cand) -> Match | None: wraps _check_candidate, converting any exception into a stderr line "warning: <name>==<version>: <error>" and None, so one bad package never aborts the scan.
- main() -> int; __main__ guard: raise SystemExit(main()).

## Behavior & Invariants
- No CLI arguments: argparse is not part of the contract. Exit code 0 on success; 1 with stderr "error: no system site-packages directory found" when no system site dir exists.
- Startup output: "Scanning:", one "  <dir>" line per site dir, then a blank line.
- Two-phase design: sequential candidate collection (metadata reading), then parallel inspection with a ThreadPoolExecutor whose worker count is max(8, min(64, (os.cpu_count() or 4) * 4)). pool.map preserves candidate order; None results are dropped.
- Results are sorted case-insensitively by name. For each match print "<name>==<version>  [<kind>]  <top>  -> <path>" (two spaces between fields) and append the name to found.txt the first time it appears (duplicate names share one line in the file; all matches still print).
- Final output: a blank line, then "N distribution(s) matched (M unique name(s)); workers=W." and "Names written to: <resolved absolute path of found.txt>".
- found.txt is always created/overwritten in the current directory (even with zero matches, yielding an empty file).
- Read operations must be defensive: unreadable metadata, malformed direct_url.json, and unreadable directories are suppressed or warned about, never fatal.

## Constraints
- Shebang exactly: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations required.
- Stdlib only: contextlib, dataclasses, importlib.metadata, json, os, pathlib, sys, sysconfig, and concurrent.futures (ThreadPoolExecutor may be imported inside main). No third-party packages.
- Requires Python 3.12+ semantics: pathlib.Path.walk for directory traversal.
- Keep the two-phase split (metadata scan sequential, filesystem checks in a thread pool) and the worker-count formula; threads (not processes) are correct here because the work is I/O and metadata bound.

## Known Issues
- The original imports argparse without using it; the reimplemented module must not depend on argparse.
"""

from __future__ import annotations
import contextlib
from dataclasses import dataclass
import importlib.metadata as md
import json
import os
import pathlib
import sys
import sysconfig


BINARY_SUFFIXES: tuple[str, ...] = (".so", ".pyd", ".dylib", ".dll", ".a", ".lib")
AUX_SUFFIXES: tuple[str, str, str, str] = (".dist-info", ".egg-info", ".egg-link", ".pth")
PYCACHE: str = "__pycache__"


# ---------------------------------------------------------------------------
# Result records
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Candidate:
    """Information needed by a worker thread to inspect a distribution."""

    name: str
    version: str
    top: str
    root: pathlib.Path


@dataclass(frozen=True)
class Match:
    name: str
    version: str
    kind: str  # 'module' | 'package'
    top: str
    path: pathlib.Path


# ---------------------------------------------------------------------------
# Locate the *system* (base-interpreter) site-packages directories
# ---------------------------------------------------------------------------
def system_site_dirs() -> list[pathlib.Path]:
    """Return base-interpreter purelib/platlib dirs (venv-independent)."""

    dirs: list[pathlib.Path] = []
    seen: set[pathlib.Path] = set()

    def add(p: str | os.PathLike[str] | None) -> None:
        if not p:
            return
        path = pathlib.Path(p).resolve()
        if path not in seen and path.is_dir():
            seen.add(path)
            dirs.append(path)

    base_vars = {
        "base": sys.base_prefix,
        "platbase": sys.base_exec_prefix,
        "installed_base": sys.base_prefix,
        "installed_platbase": sys.base_exec_prefix,
    }
    for key in ("purelib", "platlib"):
        with contextlib.suppress(Exception):
            add(sysconfig.get_path(key, vars=base_vars))

    if not dirs:  # last-ditch fallback
        for key in ("purelib", "platlib"):
            with contextlib.suppress(Exception):
                add(sysconfig.get_path(key))

    return dirs


# ---------------------------------------------------------------------------
# Editable-install detection
# ---------------------------------------------------------------------------
def _is_editable(dist: md.Distribution, files: list[pathlib.PurePath]) -> bool:
    """Return True if this distribution was installed in editable mode."""

    # 1) PEP 610: direct_url.json containing  "dir_info": {"editable": true}
    try:
        raw = dist.read_text("direct_url.json")
    except Exception:
        raw = None
    if raw:
        try:
            data = json.loads(raw)
        except ValueError:
            data = None
        if isinstance(data, dict):
            dir_info = data.get("dir_info")
            if isinstance(dir_info, dict) and dir_info.get("editable") is True:
                return True

    # 2) pip / setuptools markers
    for f in files:
        fname = f.name
        if fname.startswith("__editable__"):  # PEP 660 __editable__*.pth / *_finder.py
            return True
        if fname.endswith(".egg-link"):  # legacy `setup.py develop`
            return True

    return False


# ---------------------------------------------------------------------------
# Top-level name extraction
# ---------------------------------------------------------------------------
def _top_levels(dist: md.Distribution, files: list[pathlib.PurePath]) -> set[str]:
    names: set[str] = set()
    for f in files:
        parts = f.parts
        if not parts or parts[0] == "..":  # scripts, headers, ...
            continue
        top = parts[0]
        if top == PYCACHE:
            continue
        if top.lower().endswith(AUX_SUFFIXES):
            continue
        names.add(top)
    if names:
        return names

    # Legacy fallback
    try:
        txt = dist.read_text("top_level.txt") or ""
    except Exception:
        txt = ""
    for line in txt.splitlines():
        s = line.strip()
        if s:
            names.add(s)
    return names


# ---------------------------------------------------------------------------
# Phase 1 (sequential): build candidate list
# ---------------------------------------------------------------------------
def collect_candidates(site_dirs: list[pathlib.Path]) -> list[Candidate]:
    seen: set[tuple[str, str, pathlib.Path]] = set()
    out: list[Candidate] = []

    for dist in md.distributions(path=[str(p) for p in site_dirs]):
        name = dist.name or "?"
        version = dist.version or "?"

        try:
            root = pathlib.Path(str(dist.locate_file(""))).resolve()
        except Exception:
            root = pathlib.Path.cwd()

        files = list(dist.files or [])

        if _is_editable(dist, files):
            continue  # <-- skip editable installs

        tops = _top_levels(dist, files)
        if len(tops) != 1:  # 0 or >1 top-level entry -> skip
            continue

        key = (name.lower(), version, root)
        if key in seen:  # same dist in several site dirs
            continue
        seen.add(key)

        out.append(Candidate(name, version, next(iter(tops)), root))

    return out


# ---------------------------------------------------------------------------
# Phase 2 (parallel): inspect each candidate
# ---------------------------------------------------------------------------
def _is_pure_python(top_path: pathlib.Path) -> bool:
    if top_path.is_file():
        return not top_path.name.lower().endswith(BINARY_SUFFIXES)
    for _root, _dirs, files in top_path.walk():
        for fname in files:
            if fname.lower().endswith(BINARY_SUFFIXES):
                return False
    return True


def _classify(top_path: pathlib.Path) -> str | None:
    # Case 1: single top-level .py module
    if top_path.is_file():
        return "module" if top_path.suffix == ".py" else None

    if not top_path.is_dir():
        return None

    try:
        entries = [e for e in top_path.iterdir() if e.name != PYCACHE]
    except OSError:
        return None

    # No sub-directories allowed
    if any(e.is_dir() for e in entries):
        return None

    py_names = sorted(e.name for e in entries if e.suffix == ".py")
    others = [e.name for e in entries if e.suffix != ".py"]
    if others:  # no data files, stubs, py.typed, ...
        return None

    if py_names == ["__init__.py"]:
        return "package"
    if len(py_names) == 2 and "__init__.py" in py_names:
        return "package"
    return None


def _check_candidate(cand: Candidate) -> Match | None:
    top_path = cand.root / cand.top
    if not top_path.exists():
        return None
    if not _is_pure_python(top_path):
        return None
    kind = _classify(top_path)
    if kind is None:
        return None
    return Match(cand.name, cand.version, kind, cand.top, top_path)


def _check_candidate_safe(cand: Candidate) -> Match | None:
    try:
        return _check_candidate(cand)
    except Exception as e:  # never let one bad pkg kill the scan
        print(f"warning: {cand.name}=={cand.version}: {e}", file=sys.stderr)
        return None


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main() -> int:

    from concurrent.futures import ThreadPoolExecutor

    site_dirs = system_site_dirs()
    if not site_dirs:
        print("error: no system site-packages directory found", file=sys.stderr)
        return 1

    print("Scanning:")
    for d in site_dirs:
        print(f"  {d}")
    print()

    candidates = collect_candidates(site_dirs)

    workers = max(8, min(64, (os.cpu_count() or 4) * 4))
    results: list[Match] = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for m in pool.map(_check_candidate_safe, candidates):
            if m is not None:
                results.append(m)

    results.sort(key=lambda r: r.name.lower())

    out_path = pathlib.Path("found.txt")
    written: set[str] = set()
    with out_path.open("w", encoding="utf-8") as fh:
        for m in results:
            print(f"{m.name}=={m.version}  [{m.kind}]  {m.top}  -> {m.path}")
            if m.name not in written:
                written.add(m.name)
                fh.write(m.name + "\n")

    print()
    print(f"{len(results)} distribution(s) matched ({len(written)} unique name(s)); workers={workers}.")
    print(f"Names written to: {out_path.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
