#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a line-ending normalizer CLI with a convert subcommand that rewrites CRLF (or lone CR) text files to LF, or LF to CRLF, in parallel, with dry-run, quiet and verbose reporting.

## Interface
- rglob(root, pattern="*", skip_dirs=None) -> list of Path: scandir walk matching fnmatchcase; never follows symlinks; skips _RGLIB_SKIP_DIRS (default skip set: .git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle); slash patterns delegate to Path.rglob.
- DEFAULT_WORKERS = 8; SNIFF_BYTES = 8192; SKIP_DIRS = frozenset of .git, __pycache__, .pytest_cache, .mypy_cache, venv, .venv (used to filter candidate paths by path parts).
- is_binary(path: Path) -> bool: a NUL byte within the first 8192 bytes means binary; OSError -> treated as binary.
- convert_bytes(data: bytes, to: str) -> bytes: CRLF and lone CR are normalized to LF; "unix" returns that; "dos" then converts every LF to CRLF.
- convert_file(job: tuple of (Path, str, bool)) -> tuple of (Path, bool, str): read and convert; unchanged -> (path, False, "already ok"); otherwise, when not dry-run, dh.atomic_write(path, converted) (bytes, no encoding) and (path, True, "converted"); OSError -> (path, False, "error: {exc}").
- collect_files(inputs: Sequence of Path) -> list of Path: roots default to the cwd when the sequence is empty; directories expand via rglob "*", plain files are used as-is; keep files that are not under any SKIP_DIRS part and not binary; return a sorted unique list.
- cmd_convert(args) -> int; build_parser() -> argparse.ArgumentParser; main(argv: Sequence of str or None = None) -> int.

## CLI contract
description "Normalize text file line endings."; subparsers dest command REQUIRED; convert ("Convert CRLF <-> LF in text files"): positional paths nargs "*" type=Path ("Files or dirs (default: current dir)"); -t/--to choices ("unix", "dos") default "unix" ("Target endings (default: unix)"); -n/--dry-run store_true ("Report only"); -q/--quiet store_true ("Only print the summary"); -v/--verbose store_true ("Also list unchanged files"); -j/--workers int default 8 ("Workers (default: 8)"); handler cmd_convert; main returns int(handler(args)).

## Behavior & Invariants
- No text files -> "No text files found." and exit 0.
- ProcessPoolExecutor(max(1, workers)) with pool.map over (path, to, dry_run) jobs; changed and error counts accumulated (an error is a detail starting with "error").
- Per-file lines are suppressed by --quiet; changed files always print and, with -v, unchanged files too: in dry-run a changeable file prints "Would convert: {path}", otherwise "{detail}: {path}" (already ok, converted, or error text).
- Summary: "Would convert" in dry-run else "Converted", then " {changed}/{total} file(s) to {to} endings; {errors} error(s)."; exit 1 when any error occurred, else 0.
- Dry-run never writes; conversions operate on raw bytes so encodings and non-text bytes are preserved untouched.

## Constraints
Stdlib: argparse, collections.abc.Sequence, fnmatch.fnmatchcase, os, pathlib, typing; concurrent.futures imported inside cmd_convert. Third-party: dh.atomic_write (bytes payload, no encoding). Shebang + from __future__ import annotations.
"""

from __future__ import annotations
import argparse
from collections.abc import Sequence
from fnmatch import fnmatchcase
import os
from pathlib import Path
from typing import TYPE_CHECKING

from dh import atomic_write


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


DEFAULT_WORKERS: int = 8
SNIFF_BYTES: int = 8192
SKIP_DIRS: frozenset[str] = frozenset({".git", "__pycache__", ".pytest_cache", ".mypy_cache", "venv", ".venv"})


def is_binary(path: Path) -> bool:
    """Heuristic: a NUL byte in the first chunk means binary."""
    try:
        with path.open("rb") as handle:
            return b"\x00" in handle.read(SNIFF_BYTES)
    except OSError:
        return True


def convert_bytes(data: bytes, to: str) -> bytes:
    """Convert line endings: ``to="unix"`` gives LF, ``to="dos"`` CRLF."""
    normalized: bytes = data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    return normalized if to == "unix" else normalized.replace(b"\n", b"\r\n")


def convert_file(job: tuple[Path, str, bool]) -> tuple[Path, bool, str]:
    """Convert one file; return (path, changed, detail)."""

    path, to, dry_run = job
    try:
        original: bytes = path.read_bytes()
        converted: bytes = convert_bytes(original, to)
        if converted == original:
            return path, False, "already ok"
        if not dry_run:
            atomic_write(path, converted)
        return path, True, "converted"
    except OSError as exc:
        return path, False, f"error: {exc}"


def collect_files(inputs: Sequence[Path]) -> list[Path]:
    """Collect non-binary files from file/dir arguments."""

    roots: list[Path] = list(inputs) or [Path.cwd()]
    found: set[Path] = set()
    for root in roots:
        candidates = rglob(root, "*") if root.is_dir() else iter((root,))
        for path in candidates:
            if path.is_file() and not SKIP_DIRS.intersection(path.parts) and not is_binary(path):
                found.add(path)
    return sorted(found)


def cmd_convert(args: argparse.Namespace) -> int:
    """Run the ``convert`` subcommand."""

    from concurrent.futures import ProcessPoolExecutor

    files: list[Path] = collect_files(args.paths)
    if not files:
        print("No text files found.")
        return 0
    jobs: list[tuple[Path, str, bool]] = [(p, args.to, args.dry_run) for p in files]
    changed: int = 0
    errors: int = 0
    with ProcessPoolExecutor(max_workers=max(1, args.workers)) as pool:
        for path, did_change, detail in pool.map(convert_file, jobs):
            changed += 1 if did_change else 0
            errors += 1 if detail.startswith("error") else 0
            if not args.quiet and (did_change or args.verbose):
                prefix: str = "Would convert" if args.dry_run and did_change else detail
                print(f"{prefix}: {path}")
    verb: str = "Would convert" if args.dry_run else "Converted"
    print(f"{verb} {changed}/{len(files)} file(s) to {args.to} endings; {errors} error(s).")
    return 1 if errors else 0


def build_parser() -> argparse.ArgumentParser:
    """Create the command-line parser."""

    parser = argparse.ArgumentParser(description="Normalize text file line endings.")
    sub = parser.add_subparsers(dest="command", required=True)
    conv = sub.add_parser("convert", help="Convert CRLF <-> LF in text files")
    conv.add_argument("paths", nargs="*", type=Path, help="Files or dirs (default: current dir)")
    conv.add_argument("-t", "--to", choices=("unix", "dos"), default="unix", help="Target endings (default: unix)")
    conv.add_argument("-n", "--dry-run", action="store_true", help="Report only")
    conv.add_argument("-q", "--quiet", action="store_true", help="Only print the summary")
    conv.add_argument("-v", "--verbose", action="store_true", help="Also list unchanged files")
    conv.add_argument("-j", "--workers", type=int, default=DEFAULT_WORKERS, help="Workers (default: 8)")
    conv.set_defaults(handler=cmd_convert)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point."""

    args: argparse.Namespace = build_parser().parse_args(argv)
    return int(args.handler(args))


if __name__ == "__main__":
    raise SystemExit(main())
