#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a Termux CLI that scans a project tree for the third-party modules its Python files and notebooks import, resolves each one to a distribution and version from the local PyPI index plus a cached online lookup, and writes or prints a requirements.txt.

## Goal

The tool runs on Android/Termux against a target directory (default: current directory). Input: .py sources and .ipynb notebooks found by walking the tree. Output: one requirement line per needed distribution, pinned when a version could be resolved, either written to requirements.txt inside the target directory or printed to stdout.

## Interface

Module constants: PYPI_INDEX_PATH "/sdcard/data/pip.json"; CACHE_DIR Path.home() / ".cache" / "piplist"; CACHE_TTL 86400 (seconds); OPTIONAL_EXC ("ImportError", "ModuleNotFoundError"); IMPORT_TO_PKG built from dh.PKG_MAPPING (dict distribution name to import name, first mapping wins per import name); STDLIB_SET built from dh.STDLIB.

Functions (exact signatures): normalize(name: str) -> str (lowercase, collapse runs of "-", "_", "." into "-"); cache_key(module: str) -> str (first 16 hex chars of sha256 of the module name); read_cache(module) -> object or a missing sentinel (stale, corrupt, or absent cache means missing); write_cache(module, value) -> None (best-effort, swallows all errors); load_pypi_index(path=PYPI_INDEX_PATH) -> set of normalized keys (dict keys or list items; unreadable index logs a warning and yields an empty set); get_installed_packages(python=None) -> dict normalized name to (original name, version or None), produced by running [python or sys.executable, "-m", "pip", "freeze"] with stderr merged into stdout, skipping blank and "#" comment lines; get_imports_info(module, pypi_server="https://pypi.python.org/pypi/", proxy=None) -> str | None (GET the module's /json endpoint with a 15 second timeout and the given proxies; HTTP 200 parses with yarg.json2package and returns module + "==" + str(latest_release_id); HTTP 300+ becomes yarg HTTPError and returns None; requests.RequestException logs debug and returns None); get_imports_info_cached(module, proxy=None) (cache first, then network, result stored in cache either way); extract_imports_from_source(source, include_optional=False) -> list of first dotted components; extract_imports_from_notebook(path, include_optional=False) -> list; get_project_imports(directory, ignore_dirs, include_optional=False) -> list of (module, source file path) pairs; is_local_module(name, source_file) -> bool (true when name.py or name/__init__.py sits next to the file, or any ancestor directory contains name/__init__.py); apply_pin(name, version, style) -> str ("none" or falsy version gives the bare name, "exact" gives name==version, "compatible" gives name~=version, "minimal" gives name>=version); resolve_online(pkg, index, proxy) (None when a non-empty index lacks the normalized package, else the cached lookup); read_ignores(path) -> set of non-blank, non-comment stripped lines (failure logs a warning, returns empty set); init(args: dict) -> int; main() -> None.

CLI (argparse): -p/--path str; -P/--python str (interpreter for pip freeze); -r/--proxy str; -i/--pin choices exact, compatible, minimal, none, default exact; -e/--exclude nargs="*"; -I/--include nargs="*"; -g/--ignore-dir nargs="*"; -G/--ignore-file str; -n/--include-optional, -k/--keep-installed, -o/--overwrite, -d/--dry-run, -s/--stdout, -v/--verbose, -q/--quiet all store_true. Exit codes: 0 success (also on KeyboardInterrupt), 2 when the target path is not a directory.

## Behavior & Invariants

- Logging via loguru to stderr, message-only format; level WARNING when --quiet, DEBUG when --verbose, otherwise INFO.
- Import extraction: AST walk over each source; imports guarded by a try whose handler is a bare except or catches ImportError/ModuleNotFoundError (single name or in a tuple) count as optional and are excluded unless --include-optional. Notebooks contribute each code cell's imports; unparsable sources contribute nothing.
- Pipeline: collected pairs are filtered (stdlib skipped, local modules skipped, first source wins per module name), sorted by module name, mapped through IMPORT_TO_PKG (identity when unknown), deduplicated preserving order, then filtered by --exclude (plus --ignore-file contents, all normalized) and --include.
- Version resolution: distributions already installed are taken from pip freeze; the rest are looked up online concurrently in a ThreadPoolExecutor of 8 threads; lookup exceptions are logged at debug and treated as unresolved. If a non-empty index lacks the normalized package a "not on PyPI, skipping" warning is logged; otherwise an unresolved package logs "could not resolve version" and is stored with no version.
- Output lines: with default flags, distributions whose normalized name is installed are dropped (--keep-installed keeps them, pinned to the installed version). Entries without a version are dropped. Lines are deduplicated and sorted case-insensitively.
- --stdout or --dry-run: print the newline-joined lines (plus a final newline only when non-empty) and exit 0 without touching any file. Otherwise the target is <path>/requirements.txt (or requirements.txt in the current directory when no path was given). When the target exists and --overwrite is not set, its non-blank, non-comment lines are merged in. The file is written with dh.atomic_write (temporary file plus rename).

## Constraints

Stdlib modules: argparse, ast, concurrent.futures, contextlib, hashlib, json, os, pathlib, re, subprocess, sys, time, typing. Third-party exactly: dh (PKG_MAPPING, SKIP_DIRS, STDLIB, atomic_write(path, text) performing temp-file-plus-rename), loguru, requests, yarg (json2package(text) yielding an object with latest_release_id; yarg.exceptions.HTTPError constructed with status_code and reason). Keep the sha256-keyed disk cache with TTL, the 8-thread lookup pool, AST-based optional-import detection, and atomic file writes.

## Known Issues

The module docstring advertises "--pin" as a boolean and lists options inconsistently; the authoritative interface is the argparse contract above, with -i/--pin selecting the pinning style.
"""

from __future__ import annotations
import argparse
import ast
import concurrent.futures
import contextlib
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from typing import TYPE_CHECKING, Any, Iterable, Sequence

from dh import PKG_MAPPING, SKIP_DIRS, STDLIB, atomic_write
from loguru import logger
import requests
from yarg import json2package
from yarg.exceptions import HTTPError


PYPI_INDEX_PATH: str = "/sdcard/data/pip.json"
CACHE_DIR = Path.home() / ".cache" / "piplist"
CACHE_TTL: int = 86400
OPTIONAL_EXC: tuple[str, str] = ("ImportError", "ModuleNotFoundError")
log = logger
_MISSING = object()


def normalize(name: str) -> str:

    return re.sub(r"[-_.]+", "-", name).lower()


IMPORT_TO_PKG: dict[str, Any] = {}
for _pkg, _imp in PKG_MAPPING.items():
    IMPORT_TO_PKG.setdefault(_imp, _pkg)
STDLIB_SET: set[Any] = set(STDLIB) if not isinstance(STDLIB, set) else STDLIB


def cache_key(module: str) -> str:

    return hashlib.sha256(module.encode("utf-8")).hexdigest()[:16]


def read_cache(module: str) -> object:

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    p = CACHE_DIR / (cache_key(module) + ".json")
    if not p.exists():
        return _MISSING
    try:
        data = json.loads(p.read_text())
    except Exception:
        return _MISSING
    if time.time() - data.get("ts", 0) > CACHE_TTL:
        return _MISSING
    return data.get("value", _MISSING)


def write_cache(module: str, value: Any) -> None:

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    p = CACHE_DIR / (cache_key(module) + ".json")
    with contextlib.suppress(Exception):
        atomic_write(p, json.dumps({"ts": time.time(), "value": value}))


def load_pypi_index(path: Path | str = PYPI_INDEX_PATH):

    try:
        data = json.loads(Path(path).read_text())
    except Exception as e:
        log.warning("could not load PyPI index {}: {}", path, e)
        return set()
    keys = data.keys() if isinstance(data, dict) else data
    return {normalize(k) for k in keys}


def get_installed_packages(python: Any = None):

    python = python or sys.executable
    cmd = [python, "-m", "pip", "freeze"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    stdout, _ = proc.communicate()
    result = {}
    for line in stdout.splitlines():
        line = line.decode("utf-8", errors="ignore").strip()
        if not line or line.startswith("#"):
            continue
        if "==" in line:
            name, version = line.split("==", 1)
        else:
            name, version = line, None
        result[normalize(name)] = (name, version)
    return result


def get_imports_info(module: str, pypi_server: str = "https://pypi.python.org/pypi/", proxy: Any = None) -> str | None:

    try:
        response = requests.get("{0}{1}/json".format(pypi_server, module), proxies=proxy, timeout=15)
        if response.status_code == 200:
            if hasattr(response.content, "decode"):
                data = json2package(response.content.decode())
            else:
                data = json2package(response.content)
        elif response.status_code >= 300:
            raise HTTPError(status_code=response.status_code, reason=response.reason)
    except HTTPError:
        return None
    except requests.RequestException as e:
        log.debug("network error for {}: {}", module, e)
        return None
    return str(module) + "==" + str(data.latest_release_id)


def get_imports_info_cached(module: str, proxy: Any = None):
    cached = read_cache(module)
    if cached is not _MISSING:
        return cached
    result = get_imports_info(module, proxy=proxy)
    write_cache(module, result)
    return result


def extract_imports_from_source(source: str, include_optional: bool = False):

    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    found = []
    stack: list[tuple[ast.AST, bool]] = [(tree, False)]
    while stack:
        node, optional = stack.pop()
        in_optional = optional
        if isinstance(node, ast.Try):
            for h in node.handlers:
                t = h.type
                if t is None:
                    in_optional = True
                elif isinstance(t, ast.Name) and t.id in OPTIONAL_EXC:
                    in_optional = True
                elif isinstance(t, ast.Tuple):
                    for e in t.elts:
                        if isinstance(e, ast.Name) and e.id in OPTIONAL_EXC:
                            in_optional = True
        if isinstance(node, ast.Import):
            for alias in node.names:
                n = alias.name.split(".")[0]
                if include_optional or not in_optional:
                    found.append(n)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            n = node.module.split(".")[0]
            if include_optional or not in_optional:
                found.append(n)
        for child in ast.iter_child_nodes(node):
            stack.append((child, in_optional))
    return found


def extract_imports_from_notebook(path: Path, include_optional: bool = False):

    try:
        nb = json.loads(Path(path).read_text(encoding="utf-8", errors="ignore"))
    except Exception:
        return []
    found = []
    for cell in nb.get("cells", []):
        src = cell.get("source", [])
        if isinstance(src, list):
            src = "".join(src)
        if not src:
            continue
        found.extend(extract_imports_from_source(src, include_optional))
    return found


def get_project_imports(directory: Path, ignore_dirs: Iterable[Any], include_optional: bool = False):

    results = []
    ignore = set(ignore_dirs)
    for path, subdirs, files in os.walk(directory):
        subdirs[:] = [d for d in subdirs if d not in ignore and not d.startswith(".")]
        for name in files:
            full = os.path.join(path, name)
            if name.endswith(".py"):
                try:
                    source = Path(full).read_text(encoding="utf-8", errors="ignore")
                except Exception:
                    continue
                for m in extract_imports_from_source(source, include_optional):
                    results.append((m, full))
            elif name.endswith(".ipynb"):
                for m in extract_imports_from_notebook(Path(full), include_optional):
                    results.append((m, full))
    return results


def is_local_module(name: str, source_file: Path) -> bool:

    d = os.path.dirname(os.path.abspath(source_file))
    if Path(d, name + ".py").exists():
        return True
    if Path(d, name, "__init__.py").exists():
        return True
    cur = d
    while True:
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        if Path(parent, name, "__init__.py").exists():
            return True
        cur = parent
    return False


def apply_pin(name: str, version: str, style: str) -> str:
    if style == "none" or not version:
        return name
    if style == "exact":
        return name + "==" + version
    if style == "compatible":
        return name + "~=" + version
    if style == "minimal":
        return name + ">=" + version
    return name


def resolve_online(pkg: Any, index: dict[str, Any], proxy: Any):
    if index and normalize(pkg) not in index:
        return None
    return get_imports_info_cached(pkg, proxy=proxy)


def read_ignores(path: Path):
    out = set()
    try:
        for line in Path(path).read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                out.add(line)
    except Exception as e:
        log.warning("could not read ignore file {}: {}", path, e)
    return out


def init(args: dict[str, Any]) -> int:

    level = "WARNING" if args["quiet"] else ("DEBUG" if args["verbose"] else "INFO")
    logger.remove()
    logger.add(sys.stderr, level=level, format="{message}")
    root = args["path"] or os.curdir
    if not Path(root).is_dir():
        log.error("path does not exist: {}", root)
        return 2
    ignore_dirs = SKIP_DIRS | set(args["ignore_dir"] or [])
    exclude = {normalize(e) for e in (args["exclude"] or [])}
    if args["ignore_file"]:
        exclude |= {normalize(x) for x in read_ignores(args["ignore_file"])}
    include_only = {normalize(i) for i in (args["include"] or [])}
    raw = get_project_imports(Path(root), ignore_dirs, include_optional=args["include_optional"])
    seen = {}
    for name, src in raw:
        if name in STDLIB_SET:
            continue
        if is_local_module(name, src):
            continue
        seen.setdefault(name, src)
    pkgs = []
    for name in sorted(seen):
        pkg = IMPORT_TO_PKG.get(name, name)
        if pkg not in pkgs:
            pkgs.append(pkg)
    if exclude:
        pkgs = [p for p in pkgs if normalize(p) not in exclude]
    if include_only:
        pkgs = [p for p in pkgs if normalize(p) in include_only]
    index = load_pypi_index()
    installed = get_installed_packages(args["python"])
    results = {}
    online = []
    for pkg in pkgs:
        norm = normalize(pkg)
        if norm in installed:
            results[pkg] = installed[norm]
        else:
            online.append(pkg)
    if online:
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
            futures = {ex.submit(resolve_online, p, index, args["proxy"]): p for p in online}
            for fut in concurrent.futures.as_completed(futures):
                pkg = futures[fut]
                try:
                    info = fut.result()
                except Exception as e:
                    log.debug("lookup error {}: {}", pkg, e)
                    info = None
                if info and "==" in info:
                    n, v = info.split("==", 1)
                    results[pkg] = (n, v)
                elif index and normalize(pkg) not in index:
                    log.warning("{} not on PyPI, skipping", pkg)
                else:
                    log.warning("could not resolve version for {}", pkg)
                    results[pkg] = (pkg, None)
    lines = []
    for pkg in results:
        if args["strip_installed"] and normalize(pkg) in installed:
            continue
        name, version = results[pkg]
        if name is None or version is None:
            continue
        lines.append(apply_pin(name, version, args["pin"]))
    lines = sorted(set(lines), key=str.lower)
    if args["stdout"] or args["dry_run"]:
        sys.stdout.write("\n".join(lines) + ("\n" if lines else ""))
        return 0
    target = os.path.join(args["path"], "requirements.txt") if args["path"] else "requirements.txt"
    if Path(target).exists() and not args["overwrite"]:
        try:
            existing = [l.strip() for l in Path(target).read_text().splitlines() if l.strip() and not l.startswith("#")]
        except Exception:
            existing = []
        merged = set(lines) | set(existing)
        lines = sorted(merged, key=str.lower)
    atomic_write(Path(target), "\n".join(lines) + ("\n" if lines else ""))
    log.info("wrote {} entries to {}", len(lines), target)
    return 0


def main() -> None:

    ap = argparse.ArgumentParser()
    ap.add_argument("-p", "--path", type=str, help="Path to target directory")
    ap.add_argument("-P", "--python", type=str, help="Python interpreter to query pip from")
    ap.add_argument("-r", "--proxy", type=str, help="HTTP(S) proxy for PyPI")
    ap.add_argument("-i", "--pin", choices=["exact", "compatible", "minimal", "none"], default="exact")
    ap.add_argument("-e", "--exclude", nargs="*", default=[])
    ap.add_argument("-I", "--include", nargs="*", default=[])
    ap.add_argument("-g", "--ignore-dir", nargs="*", default=[])
    ap.add_argument("-G", "--ignore-file", type=str)
    ap.add_argument("-n", "--include-optional", action="store_true")
    ap.add_argument("-k", "--keep-installed", action="store_true")
    ap.add_argument("-o", "--overwrite", action="store_true")
    ap.add_argument("-d", "--dry-run", action="store_true")
    ap.add_argument("-s", "--stdout", action="store_true")
    ap.add_argument("-v", "--verbose", action="store_true")
    ap.add_argument("-q", "--quiet", action="store_true")
    args = vars(ap.parse_args())
    args["strip_installed"] = not args["keep_installed"]
    try:
        sys.exit(init(args))
    except KeyboardInterrupt:
        sys.exit(0)


if __name__ == "__main__":
    raise SystemExit(main())
