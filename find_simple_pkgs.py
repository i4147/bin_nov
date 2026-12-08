#!/data/data/com.termux/files/usr/bin/env python

"""
find_simple_pkgs.py

Scan the *system* site-packages and report distributions that are

  * pure Python (no compiled extension modules anywhere inside),
  * NOT editable installs, and
  * structurally trivial, i.e. exactly one of:
        1. a single top-level  <name>.py  module file, or
        2. a single top-level  <name>/  package directory whose only
           contents are __init__.py, or __init__.py + exactly one
           other .py file (e.g. __init__.py + core.py).

Matching distribution names are written to ./found.txt (one per line).

Requires Python >= 3.12 (uses pathlib.Path.walk).
Tested on Termux / CPython 3.14.
"""

from __future__ import annotations
from dataclasses import dataclass
import importlib.metadata as md
import os
import pathlib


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
    import contextlib
    import sys
    import sysconfig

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
    import json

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
