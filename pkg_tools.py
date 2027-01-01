#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement pkg_tools.py (argparse prog pkgtool.py) as a Termux package-management toolkit offering ten subcommands covering apt wildcard installs, apt reinstalls from a list file, wheel triage/install/prune, and pip uninstall/reinstall flows.

## Goal
An on-device Android/Termux helper merging eleven older scripts into one CLI. It wraps the pkg/apt commands, drives pip both as a subprocess and through pip's internal API, triages local wheel files (pure versus platform-specific), deletes wheels already installed, and performs fuzzy or list-driven uninstall/reinstall sweeps. Typical paths: /sdcard/whl, /sdcard/installed, /sdcard/invalid, /sdcard/data/pip.list, ~/missing.txt, pure.txt. Human output on stdout with ANSI coloring only when stdout is a terminal; errors on stderr.

## Interface
Constants: _RGLIB_SKIP_DIRS (heavy directory names skipped while walking: VCS dirs, caches, venvs, node_modules, site-packages, dist, build, target, IDE dirs); _ANSI (red, green, yellow, cyan, white, grey plus reset); _COLOR_ON (true when sys.stdout.isatty()); _PLATFORM_EXTS (.so, .pyd, .dll, .dylib); _WHEEL_META_SUFFIXES (.dist-info/WHEEL, .dist-info/METADATA); DEFAULT_WHEEL_EXCLUDES (pybind11, dh, pip, setuptools, wheel, packaging, importlib_metadata, importlib_resources, pkginfo, scikit_build_core, setuptools_scm, setuptools_rust); _FLAKE8_GROUPS (flake8.extension, flake8.report); _FLAKE8_NAME_RX (names starting with flake8-, case-insensitive).

Public functions:
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]
- cprint(msg: str, color: str = "white", end: str = newline) -> None
- human_size(n: float) -> str
- path_size(p: Path | str) -> int
- find_files(root: Path | str, extensions: Sequence[str]) -> list[Path]
- run_cmd(cmd: Sequence[str], show_output: bool = False, timeout: int | None = None, **kw) -> tuple[int, str, str]
- read_package_list(path: Path | str) -> list[str]
- default_workers() -> int (min(max(1, cpu_count or 2 divided by 2), 8))
- parallel_map(func: Callable, items: Sequence, workers: int) -> list
- fuzzy_partial_ratio(query: str, candidate: str) -> float
- confirm(prompt: str) -> bool
- pip_run_subprocess(args: Sequence[str], timeout: int | None = None) -> tuple[int, str, str]
- pip_run_api(args: Sequence[str]) -> tuple[int, str, str]
- pip_run(args: Sequence[str], backend: str, timeout: int | None = None) -> tuple[int, str, str]
- build_parser() -> argparse.ArgumentParser
- main(argv: Sequence[str] | None = None) -> int
Underscore helpers (same behavior contract): _apt_list_all, _wildcard_to_regex, _apt_reinstall_one, is_pure_wheel, describe_wheel, _install_one_wheel, _installed_versions, _list_installed_packages, _cached_installed_list, _find_flake8_plugins, _reinstall_one_subprocess, _pypi_exists, _reinstall_pypi_one, _dist_entry_point_groups, _packages_with_entry_points, _reinstall_one_api, _prompt_reinstall, and the cmd_* handlers.

CLI (prog pkgtool.py, epilog is the module docstring, RawDescriptionHelpFormatter; subparsers required with metavar COMMAND; each subparser stores its handler as func in the namespace):
- apt-install pattern -y/--no-confirm
- apt-reinstall [file] (default ~/missing.txt)
- wheel-install --dir (dest directory, default .) -j/--workers (int, default 8)
- wheel-install-local wheels (nargs +) --no-user --with-deps --no-compile (store_true, default True) --keep-file
- wheel-move-installed --src (default /sdcard/whl) --dst (/sdcard/installed) --invalid (/sdcard/invalid) --exclude (nargs +, default the DEFAULT_WHEEL_EXCLUDES list) --allow-system
- pip-uninstall pattern -b/--backend (choices subprocess, api; default subprocess) --no-confirm --cache-file (default /sdcard/data/pip.list) --cache-max-age (float, default 57600) --fuzzy-threshold (int, default 95)
- pip-uninstall-flake8 --dry-run --no-confirm --keep-flake8 (store_true, default True)
- pip-reinstall-list [file] (default ~/missing.txt) -j/--workers (int, default default_workers()) --dry-run --with-deps --timeout (int, 300) --pip-cmd (default pip3)
- pip-reinstall-pypi [file] (default pure.txt) -j/--workers (int, 8) --batch-size (int, 8) --with-deps --skip-pypi-check
- pip-reinstall-entry-points -e/--exclude (nargs +, default pip setuptools wheel) -o/--only (nargs +) --dry-run --include-deps -y/--yes -j/--workers (int, 8) -v/--verbose
Exit codes: 0 success or benign no-op; 1 operation failures (and any unexpected exception caught by main); 130 on KeyboardInterrupt (message Interrupted. on stderr); argparse usage errors exit 2.

## Behavior & Invariants
- rglob: os.scandir recursion; symlinked entries are always skipped (never follows symlinks); recursion descends only into directory names not in skip_dirs (default _RGLIB_SKIP_DIRS); a directory entry is also appended to the results when its own name matches the pattern (fnmatchcase, case-sensitive); a scandir OSError silently yields a partial or empty list; patterns containing a slash delegate to Path.rglob.
- run_cmd: subprocess.run with captured text output; show_output echoes stdout to stdout and stderr to stderr after completion; FileNotFoundError returns (127, empty, message); TimeoutExpired returns (124, empty, timeout message).
- read_package_list: expanduser; missing file prints Error: file 'path' not found. to stderr and returns empty; other OSError prints Error reading file: and returns empty; strips lines and drops blanks and lines starting with the hash comment character.
- parallel_map: empty items give an empty list; workers of 1 or fewer, or a single item, run sequentially in-process; otherwise a ProcessPoolExecutor of max_workers workers with map, preserving input order; worker callables are module-level functions taking one tuple argument (must be picklable).
- fuzzy_partial_ratio: rapidfuzz.fuzz.partial_ratio when rapidfuzz imports, else difflib.SequenceMatcher ratio times 100.
- confirm: reads a line; EOF or KeyboardInterrupt prints a blank line and returns False; true only for y or yes.
- pip backends: subprocess runs sys.executable -m pip with the given args and optional timeout; api imports pip._internal.cli.main, redirects sys.stdout and sys.stderr into StringIO buffers, calls its main, converts a raised SystemExit (code None or 0 becomes 0) and returns (rc, out, err); pip_run dispatches api without a timeout, everything else via subprocess.
- apt layer: _apt_list_all parses pkg list-all (skips lines starting with Listing or Packages, takes the first whitespace token of the text before the first slash), falls back to apt list --installed names before the slash, else empty. _wildcard_to_regex translates star to dot-star and question mark to dot and compiles IGNORECASE; every other character stays regex-live. apt-install matches package names with re.search, lists them, and unless -y confirms (prompt preceded by a blank line: Do you want to install these packages? (y/N): ; cancelled prints Installation cancelled. and exits 0), then installs all matches via pkg install with streamed output; green success or red failure with the stderr tail. apt-reinstall warns when the effective uid is not root (when geteuid exists), reinstalls each entry sequentially via apt install --reinstall -y with streamed output, then prints ok/failed counts.
- wheel triage: is_pure_wheel returns True when the stem contains -none-any; else reads .dist-info WHEEL/METADATA members and honors Root-Is-Purelib true or false (whitespace-insensitive compare); otherwise scans member names for platform suffixes (any found means not pure); a corrupt or unreadable zip counts as not pure. describe_wheel reports pure-any, Android-specific, Linux-specific, generic platform-specific with the tag, or Unknown for short stems.
- wheel-install: non-recursive sorted glob of whl files in the resolved directory; none prints and exits 0; prints the Python version and platform; analyzes each wheel (purity, description, USER versus SYSTEM target), then installs in parallel; pure wheels get --user; summary counts plus per-failure lines; exit 1 when any failed.
- wheel-install-local: one pip command (install; --user unless --no-user; --no-deps unless --with-deps; --no-compile always) run with streamed output; nonzero rc prints the failure and exits 1; on success and unless --keep-file each wheel is unlinked with a removed line.
- wheel-move-installed: requires packaging (parse_wheel_filename, Version) else a stderr error and exit 1; refuses to run outside a virtualenv unless --allow-system (sys.prefix compared with sys.base_prefix); creates dst and invalid; missing src prints and exits 0; for each wheel under src via rglob: an unparseable name prints an ERROR line and moves the file into invalid; excluded distributions print EXCLUDED and stay; wheels whose distribution matches an installed one are deleted regardless of version equality (MATCH or DIFF VERSION line, both unlink); prints the removed count and exits 0.
- pip-uninstall: resolves the installed list through the cache (fresh while the cache file's age is under --cache-max-age, else pip freeze reparsed to bare names and rewritten to the cache file, creating parent dirs); empty enumeration exits 1; matches are names containing the lowercased pattern as a substring or with a fuzzy score strictly greater than the threshold; no match prints no match found and exits 0; per match, prompt remove {pkg} --> ? (y/n) unless --no-confirm, declining skips; uninstall -y through the chosen backend; rc 0 prints Uninstalled, else Skipped with the error tail; always exits 0.
- pip-uninstall-flake8: collects distributions exposing an entry point in either flake8 group or named flake8-prefixed; flake8 itself is always excluded (keep-flake8 permanently true); none prints and exits 0; --dry-run prints the list and exits before confirmation; otherwise prompt (preceded by a blank line) Do you want to proceed with uninstallation? (yes/no): unless --no-confirm; each uninstall via the subprocess backend; exit 1 only on failures.
- pip-reinstall-list: resolves pip_cmd (error and exit 1 when neither pip_cmd nor pip is on PATH; falls back to pip when only pip_cmd is missing); reads the list (empty exits 0); one plan tuple per package (name, pip command, timeout, with-deps, dry-run) through parallel_map; each worker runs pip_cmd install --force-reinstall --upgrade plus --no-deps unless --with-deps; dry-run returns a DRY RUN success without executing; a timeout yields failure Timeout; per-package result lines are suppressed in dry-run; summary plus failed-name list; exit 1 on failures.
- pip-reinstall-pypi: reads the list raw (stripped non-empty lines only, no comment filtering); missing file exits 1; empty exits 0; processes batches of --batch-size through parallel_map; a package is skipped (SKIP line, marked failed) when the PyPI existence pre-check fails (GET pypi.org/pypi/{name}/json with User-Agent pkgtool/1.0, 5 second timeout) unless --skip-pypi-check; install is pip install --force-reinstall plus --no-deps unless --with-deps; after every batch the list file is rewritten with the sorted remaining names (trailing newline only when non-empty), making the run crash-resumable; prints the remaining count and always exits 0.
- pip-reinstall-entry-points: discovers distributions with any entry-point group (robust to both entry-point API shapes), skipping missing names and exact-name excludes; reports counts and a numbered sorted listing (name, version, groups); --dry-run exits 0 after the plan; without -y an interactive loop walks sorted targets prompting Reinstall this package? (y/n/a/?): where y accepts, n skips, a accepts all remaining, and a question mark prints help; EOF or Ctrl-C means no; an empty selection prints and exits 0; with -y everything is selected; reinstall runs install --force-reinstall --no-cache-dir plus --no-deps unless --include-deps through the api backend in parallel; summary with per-failure lines; exit 1 on failures.
- main: parses, calls int(handler(args)); catches KeyboardInterrupt (exit 130) and any other Exception (prints Error: {exc} to stderr, exit 1).

## Constraints

- Stdlib: argparse, difflib, fnmatch, io (StringIO), os, pathlib, re, shutil, subprocess, sys, time, typing, urllib.request, urllib.error; concurrent.futures inside parallel_map; zipfile inside the wheel helpers.
- Third-party as used: rapidfuzz optional with the difflib fallback; importlib.metadata with the importlib_metadata backport as fallback; packaging optional and required only by wheel-move-installed (clean error and exit 1 when absent); pip required only by the api backend. The original also imports dataclasses, functools.partial, and json without using them; these need not be reproduced.
- Keep the scandir-based rglob, ProcessPoolExecutor batching with tuple arguments, the pip-freeze cache file, and the batch-then-rewrite resume strategy; no atomic-write staging anywhere (cache and list rewrites are plain write_text).

## Known Issues
- --no-compile and --keep-flake8 are store_true with default True and can never disable their behavior. Specified semantics: --no-compile always passes --no-compile to pip, and flake8 itself is always excluded from uninstall; both flags are accepted as no-ops.
- pip_run_api imports pip._internal before its ImportError guard, so a missing pip raises instead of returning the documented failure result. Specified behavior: when pip._internal is unavailable return (1, empty, pip._internal not available message); main converts this to exit 1.
- -v/--verbose on pip-reinstall-entry-points is accepted but has no effect; keep it accepted and inert.
- wheel-move-installed creates --dst but never writes into it: matching wheels are deleted, not moved, despite the help text saying where matching wheels go. Keep the implemented delete semantics as authoritative.
- pip-reinstall-pypi reads its list without comment filtering (unlike read_package_list), so a hash-comment line would be treated as a package name; preserve as-is.
"""

from __future__ import annotations
import argparse
from dataclasses import dataclass, field
import difflib
from fnmatch import fnmatchcase
from functools import partial
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from typing import Any, Callable, Iterable, Optional, Sequence
import urllib.error
import urllib.request


_RGLIB_SKIP_DIRS = {
    ".git",
    ".hg",
    ".svn",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".tox",
    ".nox",
    ".venv",
    "venv",
    "env",
    ".env",
    "node_modules",
    "site-packages",
    "dist",
    "build",
    "target",
    ".idea",
    ".vscode",
    ".cache",
    "__pypackages__",
    ".gradle",
}


def rglob(root, pattern="*", skip_dirs=None):
    """Path.rglob replacement built on os.scandir.

    Recursively matches `pattern` (fnmatch syntax) below `root`, skipping
    symlinked files and directories and common heavy directories (.git,
    __pycache__, node_modules, venvs, caches, ...). Never follows symlinks.
    """
    if skip_dirs is None:
        skip_dirs = _RGLIB_SKIP_DIRS
    root = Path(root)
    if "/" in pattern:
        # slashed patterns: delegate to pathlib (rare; equivalent semantics)
        return root.rglob(pattern)
    out = []

    def _walk(base):
        try:
            with os.scandir(base) as it:
                entries = list(it)
        except OSError:
            return
        for entry in entries:
            if entry.is_symlink():
                continue
            if entry.is_dir(follow_symlinks=False) and entry.name not in skip_dirs:
                _walk(entry.path)
            if fnmatchcase(entry.name, pattern):
                out.append(Path(entry.path))

    _walk(str(root))
    return out


try:
    from rapidfuzz import fuzz as _rapidfuzz  # type: ignore
except ImportError:  # pragma: no cover
    _rapidfuzz = None

try:
    import importlib.metadata as _im  # type: ignore
except ImportError:  # pragma: no cover
    import importlib_metadata as _im  # type: ignore  # noqa: F401

try:
    from packaging.utils import parse_wheel_filename  # type: ignore
    from packaging.version import Version  # type: ignore
except ImportError:  # pragma: no cover
    parse_wheel_filename = None  # type: ignore
    Version = None  # type: ignore

_ANSI = {
    "red": "\033[31m",
    "green": "\033[32m",
    "yellow": "\033[33m",
    "cyan": "\033[36m",
    "white": "\033[37m",
    "grey": "\033[90m",
    "reset": "\033[0m",
}
_COLOR_ON = sys.stdout.isatty()


def cprint(msg: str, color: str = "white", end: str = "\n") -> None:
    if _COLOR_ON and color in _ANSI:
        print(f"{_ANSI[color]}{msg}{_ANSI['reset']}", end=end)
    else:
        print(msg, end=end)


def human_size(n: float) -> str:
    sign = "-" if n < 0 else ""
    n = abs(float(n))
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{sign}{n:.2f}{unit}"
        n /= 1024
    return f"{sign}{n:.2f}TB"


def path_size(p: Path | str) -> int:
    p = Path(p)
    if p.is_file():
        return p.stat().st_size
    if not p.is_dir():
        return 0
    return sum(f.stat().st_size for f in rglob(p, "*") if f.is_file())


def find_files(root: Path | str, extensions: Sequence[str]) -> list[Path]:
    root = Path(root)
    exts = tuple(e.lower() for e in extensions)
    if root.is_file():
        return [root] if any(root.name.lower().endswith(e) for e in exts) else []
    if not root.is_dir():
        return []
    return sorted(f for f in rglob(root, "*") if f.is_file() and any(f.name.lower().endswith(e) for e in exts))


def run_cmd(
    cmd: Sequence[str], show_output: bool = False, timeout: Optional[int] = None, **kw: Any
) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(list(cmd), capture_output=True, text=True, timeout=timeout, **kw)
        if show_output and proc.stdout:
            print(proc.stdout, end="")
        if show_output and proc.stderr:
            print(proc.stderr, end="", file=sys.stderr)
        return proc.returncode, proc.stdout, proc.stderr
    except FileNotFoundError as exc:
        return 127, "", str(exc)
    except subprocess.TimeoutExpired as exc:
        return 124, "", f"timeout: {exc}"


def read_package_list(path: Path | str) -> list[str]:
    path = Path(path).expanduser()
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        print(f"Error: file '{path}' not found.", file=sys.stderr)
        return []
    except OSError as exc:
        print(f"Error reading file: {exc}", file=sys.stderr)
        return []
    out: list[str] = []
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            out.append(line)
    return out


def default_workers() -> int:
    return min(max(1, (os.cpu_count() or 2) // 2), 8)


def parallel_map(func: Callable[[Any], Any], items: Sequence[Any], workers: int) -> list[Any]:
    from concurrent.futures import ProcessPoolExecutor

    if not items:
        return []
    if workers <= 1 or len(items) == 1:
        return [func(i) for i in items]
    with ProcessPoolExecutor(max_workers=workers) as ex:
        return list(ex.map(func, items))


def fuzzy_partial_ratio(query: str, candidate: str) -> float:
    if _rapidfuzz is not None:
        return float(_rapidfuzz.partial_ratio(query, candidate))

    return difflib.SequenceMatcher(None, query, candidate).ratio() * 100.0


def confirm(prompt: str) -> bool:
    try:
        answer = input(prompt).strip().lower()
    except (EOFError, KeyboardInterrupt):
        print()
        return False
    return answer in {"y", "yes"}


def pip_run_subprocess(args: Sequence[str], timeout: Optional[int] = None) -> tuple[int, str, str]:
    return run_cmd([sys.executable, "-m", "pip", *args], timeout=timeout)


def pip_run_api(args: Sequence[str]) -> tuple[int, str, str]:
    from pip._internal.cli.main import main as pip_main

    try:
        pass
    except ImportError as exc:
        return 1, "", f"pip._internal not available: {exc}"

    old_out, old_err = sys.stdout, sys.stderr
    out_buf, err_buf = io.StringIO(), io.StringIO()
    try:
        sys.stdout, sys.stderr = out_buf, err_buf
        try:
            rc = pip_main(list(args))
        except SystemExit as exc:
            rc = int(exc.code) if exc.code not in (None, 0) else 0
    finally:
        sys.stdout, sys.stderr = old_out, old_err
    return int(rc), out_buf.getvalue(), err_buf.getvalue()


def pip_run(args: Sequence[str], backend: str, timeout: Optional[int] = None) -> tuple[int, str, str]:
    if backend == "api":
        return pip_run_api(args)
    return pip_run_subprocess(args, timeout=timeout)


def _apt_list_all() -> list[str]:
    rc, out, _ = run_cmd(["pkg", "list-all"])
    if rc == 0:
        names: list[str] = []
        for line in out.split("\n"):
            if not line or line.startswith("Listing") or line.startswith("Packages"):
                continue
            head = line.split("/")[0].split()
            if head:
                names.append(head[0])
        return names

    rc, out, _ = run_cmd(["apt", "list", "--installed"])
    if rc == 0:
        return [line.split("/")[0] for line in out.split("\n") if "/" in line]
    return []


def _wildcard_to_regex(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern.replace("*", ".*").replace("?", "."), re.IGNORECASE)


def cmd_apt_install(args: argparse.Namespace) -> int:
    print(f"Searching for packages matching '{args.pattern}'...")
    rx = _wildcard_to_regex(args.pattern)
    matches = [p for p in _apt_list_all() if rx.search(p)]
    if not matches:
        print(f"No packages found matching pattern '{args.pattern}'")
        return 0
    print(f"\nFound {len(matches)} package(s) to install:")
    for p in matches:
        print(f"- {p}")
    if not args.no_confirm and not confirm("\nDo you want to install these packages? (y/N): "):
        print("Installation cancelled.")
        return 0
    rc, _, err = run_cmd(["pkg", "install", *matches], show_output=True)
    if rc == 0:
        cprint("\n✓ Installation completed successfully!", "green")
        return 0
    cprint(f"\n✗ Installation failed: {err}", "red")
    return 1


def _apt_reinstall_one(pkg: str) -> bool:
    print(f"Reinstalling: {pkg}")
    rc, _, err = run_cmd(["apt", "install", "--reinstall", "-y", pkg], show_output=True)
    if rc == 0:
        cprint(f"✓ Successfully reinstalled: {pkg}", "green")
        return True
    cprint(f"✗ Failed to reinstall {pkg}", "red")
    if err:
        print(f"  Error: {err.strip()}")
    return False


def cmd_apt_reinstall(args: argparse.Namespace) -> int:
    path = Path(args.file).expanduser()
    print(f"Reading packages from: {path}")
    if hasattr(os, "geteuid") and os.geteuid() != 0:
        print("Warning: this usually requires root for apt.")
    pkgs = read_package_list(path)
    if not pkgs:
        print("No packages found in file.")
        return 0
    print(f"Found {len(pkgs)} package(s) to reinstall.")
    print("-" * 40)
    ok = fail = 0
    for p in pkgs:
        if _apt_reinstall_one(p):
            ok += 1
        else:
            fail += 1
        print()
    print("-" * 40)
    print(f"Summary: {ok} successful, {fail} failed")
    return 0 if fail == 0 else 1


_PLATFORM_EXTS = (".so", ".pyd", ".dll", ".dylib")
_WHEEL_META_SUFFIXES = (".dist-info/WHEEL", ".dist-info/METADATA")


def is_pure_wheel(path: Path) -> bool:
    import zipfile

    if "-none-any" in path.stem:
        return True
    try:
        with zipfile.ZipFile(path, "r") as zf:
            for name in zf.namelist():
                if name.endswith(_WHEEL_META_SUFFIXES):
                    try:
                        text = zf.open(name).read().decode("utf-8", errors="replace")
                    except OSError:
                        continue
                    if "Root-Is-Purelib:true" in text.replace(" ", ""):
                        return True
                    if "Root-Is-Purelib:false" in text.replace(" ", ""):
                        return False
    except (zipfile.BadZipFile, OSError):
        return False
    try:
        with zipfile.ZipFile(path, "r") as zf:
            for name in zf.namelist():
                if name.endswith(_PLATFORM_EXTS):
                    return False
        return True
    except (zipfile.BadZipFile, OSError):
        return False


def describe_wheel(path: Path) -> str:
    stem = path.stem
    parts = stem.split("-")
    if "none-any" in stem:
        return "Pure Python (any platform)"
    if len(parts) >= 4:
        tag = parts[-1]
        low = tag.lower()
        if "android" in low:
            return f"Android-specific ({tag})"
        if "linux" in low:
            return f"Linux-specific ({tag})"
        return f"Platform-specific ({tag})"
    return "Unknown"


def _install_one_wheel(arg: tuple[str, bool]) -> tuple[str, bool, str]:
    path_str, is_pure = arg
    cmd = [sys.executable, "-m", "pip", "install"]
    if is_pure:
        cmd.insert(3, "--user")
    cmd.append(path_str)
    rc, _, err = run_cmd(cmd)
    target = "user site-packages" if is_pure else "system site-packages"
    if rc == 0:
        return path_str, True, f"✓ {Path(path_str).name} -> {target}"
    return path_str, False, f"✗ {Path(path_str).name}: {err.strip() or 'pip failed'}"


def cmd_wheel_install(args: argparse.Namespace) -> int:
    root = Path(args.directory).resolve()
    wheels = sorted(root.glob("*.whl"))
    if not wheels:
        print(f"No .whl files found in {root}.")
        return 0
    print(f"Found {len(wheels)} wheel(s) in {root}")
    print(f"Python version: {sys.version.split()[0]}")
    print(f"Platform: {sys.platform}")
    print("-" * 40)
    plan: list[tuple[str, bool]] = []
    for w in wheels:
        pure = is_pure_wheel(w)
        print(f"Analyzing: {w.name}")
        print(f"  Type:   {describe_wheel(w)}")
        print(f"  Target: {'USER site-packages' if pure else 'SYSTEM site-packages'}")
        plan.append((str(w), pure))
    print("=" * 40)
    print("Starting parallel installation...")
    results = parallel_map(_install_one_wheel, plan, workers=args.workers)
    successes, failures = [], []
    for _, ok, msg in results:
        print(msg)
        (successes if ok else failures).append(msg)
    print("=" * 40)
    print("INSTALLATION SUMMARY")
    print("-" * 40)
    print(f"Total wheels: {len(wheels)}")
    cprint(f"✓ Successfully installed: {len(successes)}", "green")
    if failures:
        cprint(f"✗ Failed: {len(failures)}", "red")
        for m in failures:
            print(f"  {m}")
    print("Done!")
    return 0 if not failures else 1


def cmd_wheel_install_local(args: argparse.Namespace) -> int:
    pip_args: list[str] = ["install"]
    if not args.no_user:
        pip_args.append("--user")
    if not args.with_deps:
        pip_args.append("--no-deps")
    if args.no_compile:
        pip_args.append("--no-compile")
    pip_args.extend(str(Path(p)) for p in args.wheels)

    rc, _, err = run_cmd([sys.executable, "-m", "pip", *pip_args], show_output=True)
    if rc != 0:
        cprint(f"✗ pip install failed: {err.strip()}", "red")
        return 1

    if not args.keep_file:
        for p in args.wheels:
            fp = Path(p)
            if fp.exists():
                fp.unlink()
                print(f"{fp.name} removed")
    return 0


DEFAULT_WHEEL_EXCLUDES: tuple[str, ...] = (
    "pybind11",
    "dh",
    "pip",
    "setuptools",
    "wheel",
    "packaging",
    "importlib_metadata",
    "importlib_resources",
    "pkginfo",
    "scikit_build_core",
    "setuptools_scm",
    "setuptools_rust",
)


def _installed_versions() -> dict[str, Any]:
    out: dict[str, Any] = {}
    for dist in _im.distributions():
        try:
            name = dist.metadata["Name"]
            ver = dist.version
        except (KeyError, AttributeError):
            continue
        if name and Version is not None:
            out[name.lower().replace("-", "_")] = Version(ver)
    return out


def cmd_wheel_move_installed(args: argparse.Namespace) -> int:
    if parse_wheel_filename is None or Version is None:
        print("Error: 'packaging' is required for this subcommand.", file=sys.stderr)
        return 1
    if not args.allow_system and sys.prefix == sys.base_prefix:
        print("⚠ Not running inside a virtual environment.", file=sys.stderr)
        return 1

    src, dst, invalid = Path(args.src), Path(args.dst), Path(args.invalid)
    dst.mkdir(parents=True, exist_ok=True)
    invalid.mkdir(parents=True, exist_ok=True)

    if not src.exists():
        print(f"Directory not found: {src}")
        return 0

    installed = _installed_versions()
    excludes = set(args.exclude)
    removed = 0
    for whl in rglob(src, "*.whl"):
        try:
            dist, ver, *_ = parse_wheel_filename(whl.name)
        except Exception as exc:
            print(f"[ERROR] {whl.name}: {exc}")
            shutil.move(str(whl), invalid / whl.name)
            continue
        key = dist.lower().replace("-", "_")
        if key in excludes:
            print(f"[EXCLUDED] {dist}=={ver} → skipped")
            continue
        if key in installed:
            current = installed[key]
            if current == Version(str(ver)):
                cprint(f"[MATCH] {dist}=={ver} → removing", color="cyan")
                whl.unlink()
                removed += 1
            else:
                whl.unlink()
                removed += 1
                print(f"[DIFF VERSION] {dist} (installed {current}, wheel {ver}) -> removed")
    print(f"\nDone. Removed {removed} wheel(s).")
    return 0


def _list_installed_packages() -> list[str]:
    rc, out, _ = run_cmd([sys.executable, "-m", "pip", "freeze"])
    if rc != 0:
        return []
    pkgs: list[str] = []
    for line in out.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        pkgs.append(re.split(r"[=<>!]", line, 1)[0].strip())
    return pkgs


def _cached_installed_list(cache_file: Path, max_age: float) -> list[str]:
    if cache_file.exists() and (time.time() - cache_file.stat().st_mtime) < max_age:
        return [l.strip() for l in cache_file.read_text(encoding="utf-8").splitlines() if l.strip()]
    fresh = _list_installed_packages()
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    cache_file.write_text("\n".join(fresh), encoding="utf-8")
    return fresh


def cmd_pip_uninstall(args: argparse.Namespace) -> int:
    pattern = args.pattern.lower()
    cache = Path(args.cache_file)
    installed = _cached_installed_list(cache, max_age=float(args.cache_max_age))
    if not installed:
        print("No installed packages could be enumerated.")
        return 1

    matches = [
        name
        for name in installed
        if pattern in name.lower() or fuzzy_partial_ratio(pattern, name.lower()) > args.fuzzy_threshold
    ]
    if not matches:
        print("no match found")
        return 0

    backend = args.backend
    for pkg in matches:
        if not args.no_confirm and not confirm(f"remove {pkg} --> ? (y/n) "):
            continue
        if backend == "api":
            rc, _, err = pip_run_api(["uninstall", "-y", pkg])
        else:
            rc, _, err = pip_run_subprocess(["uninstall", "-y", pkg])
        if rc == 0:
            print(f"Uninstalled {pkg}")
        else:
            print(f"Skipped {pkg} (not installed or error): {err.strip()}")
    return 0


_FLAKE8_GROUPS = ("flake8.extension", "flake8.report")
_FLAKE8_NAME_RX = re.compile(r"^flake8-", re.IGNORECASE)


def _find_flake8_plugins() -> list[str]:
    found: set[str] = set()
    for dist in _im.distributions():
        try:
            name = dist.metadata["Name"] or ""
        except (KeyError, AttributeError):
            continue
        try:
            eps = list(dist.entry_points)
        except Exception:
            eps = []
        if any(getattr(ep, "group", "") in _FLAKE8_GROUPS for ep in eps):
            found.add(name)
            continue
        if _FLAKE8_NAME_RX.match(name):
            found.add(name)
    return sorted(found)


def cmd_pip_uninstall_flake8(args: argparse.Namespace) -> int:
    print("Scanning for flake8 plugins...")
    plugins = _find_flake8_plugins()
    if args.keep_flake8:
        plugins = [p for p in plugins if p.lower() != "flake8"]
    if not plugins:
        print("No flake8 plugins found to uninstall.")
        return 0
    print(f"\nFound {len(plugins)} flake8 plugin(s) to uninstall:")
    for p in plugins:
        print(f"- {p}")
    if args.dry_run:
        print("\nDry run mode — no packages will be uninstalled.")
        return 0
    if not args.no_confirm and not confirm("\nDo you want to proceed with uninstallation? (yes/no): "):
        print("Uninstallation cancelled.")
        return 0
    fail = 0
    for p in plugins:
        print(f"\nUninstalling {p}...")
        rc, _, err = pip_run_subprocess(["uninstall", "-y", p])
        if rc == 0:
            cprint(f"✓ Successfully uninstalled {p}", "green")
        else:
            cprint(f"✗ Failed to uninstall {p}: {err}", "red")
            fail += 1
    return 0 if fail == 0 else 1


def _reinstall_one_subprocess(arg: tuple[str, str, int, bool, bool]) -> tuple[str, bool, str]:
    pkg, pip_cmd, timeout, with_deps, dry = arg
    cmd = [pip_cmd, "install", "--force-reinstall", "--upgrade"]
    if not with_deps:
        cmd.append("--no-deps")
    cmd.append(pkg)
    if dry:
        return pkg, True, f"[DRY RUN] Would run: {' '.join(cmd)}"
    print(f"Reinstalling: {pkg}")
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return pkg, False, "Timeout"
    except Exception as exc:  # noqa: BLE001
        return pkg, False, str(exc)
    if proc.returncode == 0:
        return pkg, True, "OK"
    err = (proc.stderr or proc.stdout).strip()
    return pkg, False, err[:200]


def cmd_pip_reinstall_list(args: argparse.Namespace) -> int:
    path = Path(args.file).expanduser()
    print(f"Reading packages from: {path}")
    print(f"Using {args.workers} parallel workers")
    if args.dry_run:
        print("DRY RUN MODE — no packages will be installed")
    print("-" * 40)

    pip_cmd = args.pip_cmd
    if shutil.which(pip_cmd) is None and shutil.which("pip") is None:
        print("Error: pip is not installed or not found in PATH")
        return 1
    if shutil.which(pip_cmd) is None:
        pip_cmd = "pip"

    pkgs = read_package_list(path)
    if not pkgs:
        print("No packages found in file.")
        return 0
    print(f"Found {len(pkgs)} package(s) to reinstall.")
    print("-" * 40)

    plan = [(p, pip_cmd, args.timeout, args.with_deps, args.dry_run) for p in pkgs]
    results = parallel_map(_reinstall_one_subprocess, plan, workers=args.workers)
    ok = fail = 0
    failed_names: list[str] = []
    for pkg, success, msg in results:
        if success:
            ok += 1
        else:
            fail += 1
            failed_names.append(pkg)
        if not args.dry_run:
            print(f"{'✓' if success else '✗'} {pkg}: {msg[:120]}")
    print("\n" + "=" * 40)
    print(f"Summary: {ok} successful, {fail} failed")
    if failed_names:
        print("\nFailed packages:")
        for p in failed_names:
            print(f"- {p}")
    return 0 if fail == 0 else 1


def _pypi_exists(name: str, timeout: int = 5) -> bool:
    url = f"https://pypi.org/pypi/{name}/json"
    req = urllib.request.Request(url, headers={"User-Agent": "pkgtool/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status == 200
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError):
        return False


def _reinstall_pypi_one(arg: tuple[str, bool, bool]) -> tuple[str, bool]:
    pkg, with_deps, skip_check = arg
    if not skip_check and not _pypi_exists(pkg):
        print(f"[SKIP] '{pkg}' not found on PyPI.")
        return pkg, False
    print(f"[INSTALLING] {pkg}...")
    cmd = [sys.executable, "-m", "pip", "install", "--force-reinstall"]
    if not with_deps:
        cmd.append("--no-deps")
    cmd.append(pkg)
    rc, _, _ = run_cmd(cmd)
    if rc == 0:
        print(f"[SUCCESS] Re-installed {pkg}")
        return pkg, True
    print(f"[FAIL] Could not reinstall {pkg}")
    return pkg, False


def cmd_pip_reinstall_pypi(args: argparse.Namespace) -> int:
    path = Path(args.file).expanduser()
    if not path.exists():
        print(f"{path} not found.")
        return 1
    names = [l.strip() for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
    if not names:
        print(f"{path} is empty.")
        return 0

    remaining = set(names)
    pending: list[str] = list(names)
    while pending:
        batch = pending[: args.batch_size]
        pending = pending[args.batch_size :]
        plan = [(n, args.with_deps, args.skip_pypi_check) for n in batch]
        results = parallel_map(_reinstall_pypi_one, plan, workers=args.workers)
        for pkg, ok in results:
            if ok:
                remaining.discard(pkg)

        text = "\n".join(sorted(remaining))
        path.write_text(text + ("\n" if text else ""), encoding="utf-8")

    print(f"Done! Remaining in {path.name}: {len(remaining)}")
    return 0


def _dist_entry_point_groups(dist: Any) -> set[str]:
    try:
        eps = dist.entry_points
    except Exception:
        return set()
    if not eps:
        return set()
    groups: set[str] = set()
    if hasattr(eps, "select"):
        try:
            groups.update(eps.groups)
        except Exception:
            groups.update(getattr(ep, "group", "") for ep in eps)
    else:
        groups.update(getattr(ep, "group", "") for ep in eps)
    return {g for g in groups if g}


def _packages_with_entry_points(excludes: set[str]) -> dict[str, dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {}
    for dist in _im.distributions():
        try:
            name = dist.metadata["Name"]
        except (KeyError, AttributeError):
            continue
        if not name or name in excludes:
            continue
        groups = _dist_entry_point_groups(dist)
        if not groups:
            continue
        found[name] = {
            "version": dist.version or "Unknown",
            "summary": (dist.metadata.get("Summary") or "No summary"),
            "groups": sorted(groups),
        }
    return found


def _reinstall_one_api(arg: tuple[str, bool]) -> tuple[str, bool, str]:
    pkg, with_deps = arg
    cmd = ["install", "--force-reinstall", "--no-cache-dir"]
    if not with_deps:
        cmd.append("--no-deps")
    cmd.append(pkg)
    rc, _, err = pip_run_api(cmd)
    if rc == 0:
        return pkg, True, "Successfully reinstalled"
    return pkg, False, (err or "pip error").strip()[:200]


def _prompt_reinstall(pkg: str, info: dict[str, Any], with_deps: bool) -> str:
    print("\n" + "=" * 40)
    print(f"📦 Package: {pkg}")
    print(f"   Version: {info['version']}")
    print(f"   Entry points: {','.join(info['groups'])}")
    if info["summary"] != "No summary":
        print(f"   Summary: {info['summary']}")
    if with_deps:
        print("   ⚠️  Will reinstall dependencies (may cause conflicts)")
    print("-" * 40)
    while True:
        try:
            ans = input("Reinstall this package? (y/n/a/?) [y/n/a/?]: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print()
            return "no"
        if ans in ("y", "yes"):
            return "yes"
        if ans in ("n", "no"):
            return "no"
        if ans in ("a", "all"):
            return "all"
        if ans in ("?", "help"):
            print("  y — reinstall this one")
            print("  n — skip")
            print("  a — yes to all remaining")
            print("  ? — this help")
            continue
        print("Invalid response.")


def cmd_pip_reinstall_entry_points(args: argparse.Namespace) -> int:
    excludes = set(args.exclude)
    all_pkgs = _packages_with_entry_points(excludes)
    if not all_pkgs:
        print("No packages with entry points found!")
        return 0

    targets = set(all_pkgs)
    if args.only:
        targets &= set(args.only)
    targets = {n for n in targets if n not in excludes}

    print(f"Found {len(all_pkgs)} packages with entry points")
    print(f"Will reinstall {len(targets)} packages after filtering")
    if targets:
        print("\nPackages with entry points:")
        for i, name in enumerate(sorted(targets), 1):
            info = all_pkgs[name]
            print(f"  {i:3d}. {name} (v{info['version']}) — entry points: {','.join(info['groups'])}")

    if args.dry_run:
        print("\nDRY RUN — no packages will be reinstalled")
        return 0
    if not targets:
        print("No packages to reinstall after filtering!")
        return 0

    selected = set(targets)
    if not args.yes:
        chosen: set[str] = set()
        auto_all = False
        for name in sorted(targets):
            if auto_all:
                chosen.add(name)
                continue
            ans = _prompt_reinstall(name, all_pkgs[name], args.include_deps)
            if ans == "all":
                auto_all = True
                chosen.add(name)
            elif ans == "yes":
                chosen.add(name)
        selected = chosen
        if not selected:
            print("No packages selected for reinstallation!")
            return 0
    else:
        print("Skipping confirmation — will reinstall all packages")

    print(f"\nStarting reinstallation of {len(selected)} selected packages...")
    plan = [(n, args.include_deps) for n in sorted(selected)]
    results = parallel_map(_reinstall_one_api, plan, workers=args.workers)

    successes = [n for n, ok, _ in results if ok]
    failures = [(n, msg) for n, ok, msg in results if not ok]

    print("\n" + "=" * 40)
    print("REINSTALLATION SUMMARY")
    print("=" * 40)
    cprint(f"✓ Successfully reinstalled: {len(successes)}", "green")
    if failures:
        cprint(f"✗ Failed to reinstall: {len(failures)}", "red")
        for name, msg in failures:
            print(f"  ✗ {name}: {msg[:100]}")
    return 0 if not failures else 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="pkgtool.py",
        description="Unified package-management toolkit (apt + pip + wheels).",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    sub = p.add_subparsers(dest="command", required=True, metavar="COMMAND")

    a = sub.add_parser("apt-install", help="Wildcard-install apt/pkg packages (aptin.py).")
    a.add_argument("pattern", help="Wildcard pattern (* and ? supported).")
    a.add_argument("-y", "--no-confirm", action="store_true", help="Skip the confirmation prompt.")
    a.set_defaults(func=cmd_apt_install)

    b = sub.add_parser("apt-reinstall", help="Reinstall apt packages from a list file.")
    b.add_argument(
        "file",
        nargs="?",
        default=str(Path.home() / "missing.txt"),
        help="Path to the package list (default: ~/missing.txt).",
    )
    b.set_defaults(func=cmd_apt_reinstall)

    c = sub.add_parser("wheel-install", help="Install every *.whl in a directory.")
    c.add_argument("--dir", dest="directory", default=".", help="Directory containing wheels (default: .).")
    c.add_argument("-j", "--workers", type=int, default=8, help="Parallel workers (default: 8).")
    c.set_defaults(func=cmd_wheel_install)

    d = sub.add_parser("wheel-install-local", help="Install local wheel files (piu.py).")
    d.add_argument("wheels", nargs="+", help="One or more .whl paths.")
    d.add_argument("--no-user", action="store_true", help="Do NOT pass --user to pip.")
    d.add_argument("--with-deps", action="store_true", help="Allow pip to install dependencies.")
    d.add_argument("--no-compile", action="store_true", default=True, help="Pass --no-compile (default: True).")
    d.add_argument("--keep-file", action="store_true", help="Keep the wheel file after installing (default: delete).")
    d.set_defaults(func=cmd_wheel_install_local)

    e = sub.add_parser("wheel-move-installed", help="Sort wheels matching installed dists.")
    e.add_argument("--src", default="/sdcard/whl", help="Source directory (default: /sdcard/whl).")
    e.add_argument("--dst", default="/sdcard/installed", help="Where matching wheels go (default: /sdcard/installed).")
    e.add_argument("--invalid", default="/sdcard/invalid", help="Where invalid wheels go (default: /sdcard/invalid).")
    e.add_argument("--exclude", nargs="+", default=list(DEFAULT_WHEEL_EXCLUDES), help="Distributions to leave alone.")
    e.add_argument("--allow-system", action="store_true", help="Allow running outside a virtualenv.")
    e.set_defaults(func=cmd_wheel_move_installed)

    f = sub.add_parser("pip-uninstall", help="Fuzzy-uninstall installed packages by prefix.")
    f.add_argument("pattern", help="Prefix / substring to match.")
    f.add_argument(
        "-b",
        "--backend",
        choices=("subprocess", "api"),
        default="subprocess",
        help="pip backend (default: subprocess).",
    )
    f.add_argument("--no-confirm", action="store_true", help="Do not prompt per package.")
    f.add_argument("--cache-file", default="/sdcard/data/pip.list", help="Path to the cached pip-freeze list.")
    f.add_argument(
        "--cache-max-age", type=float, default=57600.0, help="Seconds before refreshing the cache (default: 57600)."
    )
    f.add_argument("--fuzzy-threshold", type=int, default=95, help="Minimum partial_ratio score (default: 95).")
    f.set_defaults(func=cmd_pip_uninstall)

    g = sub.add_parser("pip-uninstall-flake8", help="Uninstall every flake8 plugin.")
    g.add_argument("--dry-run", action="store_true", help="Show what would be removed without removing it.")
    g.add_argument("--no-confirm", action="store_true", help="Skip the confirmation prompt.")
    g.add_argument(
        "--keep-flake8", action="store_true", default=True, help="Exclude the flake8 package itself (default: True)."
    )
    g.set_defaults(func=cmd_pip_uninstall_flake8)

    h = sub.add_parser("pip-reinstall-list", help="Reinstall packages from a list file (parallel).")
    h.add_argument(
        "file",
        nargs="?",
        default=str(Path.home() / "missing.txt"),
        help="Path to the package list (default: ~/missing.txt).",
    )
    h.add_argument(
        "-j", "--workers", type=int, default=default_workers(), help="Parallel workers (default: cpu//2, capped at 8)."
    )
    h.add_argument("--dry-run", action="store_true", help="Print commands but do not run them.")
    h.add_argument("--with-deps", action="store_true", help="Allow pip to resolve dependencies.")
    h.add_argument("--timeout", type=int, default=300, help="Per-package pip timeout in seconds (default: 300).")
    h.add_argument("--pip-cmd", default="pip3", help="pip executable to use (default: pip3).")
    h.set_defaults(func=cmd_pip_reinstall_list)

    i = sub.add_parser("pip-reinstall-pypi", help="Reinstall PyPI packages and prune successes.")
    i.add_argument("file", nargs="?", default="pure.txt", help="List file (default: pure.txt).")
    i.add_argument("-j", "--workers", type=int, default=8, help="Parallel workers (default: 8).")
    i.add_argument("--batch-size", type=int, default=8, help="Batch size between list-file rewrites (default: 8).")
    i.add_argument("--with-deps", action="store_true", help="Allow pip to resolve dependencies.")
    i.add_argument("--skip-pypi-check", action="store_true", help="Do not pre-check PyPI for existence.")
    i.set_defaults(func=cmd_pip_reinstall_pypi)

    j = sub.add_parser("pip-reinstall-entry-points", help="Reinstall every dist with entry points.")
    j.add_argument(
        "-e",
        "--exclude",
        nargs="+",
        default=["pip", "setuptools", "wheel"],
        help="Packages to skip (default: pip setuptools wheel).",
    )
    j.add_argument("-o", "--only", nargs="+", help="Only reinstall the listed packages.")
    j.add_argument("--dry-run", action="store_true", help="Print the plan and exit.")
    j.add_argument("--include-deps", action="store_true", help="Also reinstall dependencies (risky).")
    j.add_argument("-y", "--yes", action="store_true", help="Skip interactive confirmation.")
    j.add_argument("-j", "--workers", type=int, default=8, help="Parallel workers (default: 8).")
    j.add_argument("-v", "--verbose", action="store_true", help="More verbose output.")
    j.set_defaults(func=cmd_pip_reinstall_entry_points)

    return p


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except KeyboardInterrupt:
        print("\nInterrupted.", file=sys.stderr)
        return 130
    except Exception as exc:  # noqa: BLE001
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
