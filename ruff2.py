#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a ruff command wrapper that extends ruff to extensionless Python files by funneling them through --stdin-filename or temp files while forwarding every other invocation untouched.

## Goal
A drop-in replacement for the ruff CLI (same argv, same exit codes) for cases where ruff only processes known extensions. The wrapper finds extensionless files that look like Python and makes sure check and format also cover them; everything else goes to ruff verbatim.

## Interface
Constants: KNOWN_EXTENSIONS = {".py", ".pyi", ".pyw", ".ipynb"}; SKIP_DIRS = {.git, .hg, .svn, .tox, .venv, venv, node_modules, __pycache__, .mypy_cache, .ruff_cache, .pytest_cache, build, dist, .eggs}.

- looks_like_python(path: Path) -> bool: false when the path has a suffix or is not a regular file; reads the first 4096 bytes; true when the first line is a shebang containing "python" (case-insensitive); otherwise true when the text (utf-8 with replacement) compiles as Python; false on OSError, SyntaxError or decode errors.
- find_extensionless_python_files(root: Path) -> Iterator[Path]: a file root is checked directly; directories are walked with os.walk pruning SKIP_DIRS in place.
- split_targets(args: list[Any]) -> tuple[list[Any], list[Any]] -> (ruff_args, ext_files): option tokens (starting with "-") forward as-is; an existing directory forwards AND is scanned for extensionless python files; an existing file with a known extension forwards; an existing extensionless python-like file is collected for manual handling; anything else (nonexistent paths, globs, subcommand names) forwards.
- determine_subcommand(args: list[Any]): the first non-option token, else None.
- run_ruff(args: list[Any]) -> int: subprocess returncode of ["ruff", *args].
- handle_extensionless(subcommand: str, ext_files: Sequence[Path], extra_args: list[Any]) -> int: per file, read text utf-8 with surrogateescape. For format: run ["ruff", "format", "--stdin-filename", str(f), *forwarded], capture output; forward stderr; record nonzero returncodes; write stdout back over the file when it differs from the original content. For any other subcommand: write the content to a NamedTemporaryFile with a .py suffix (delete=False), run ["ruff", subcommand, *post, tmp] where post is the part of extra_args after the subcommand token (all of extra_args when the token is absent), forward stderr, record returncodes other than 0 and 1, and when --fix or --unsafe-fixes is present write the temp file back over the original if it changed; the temp file is always removed.
- main() -> None. Guard: raise SystemExit(main()).

## Behavior & Invariants
No arguments executes ruff alone via execvp (the process is replaced). A subcommand other than check or format executes ruff with all arguments verbatim. Otherwise ruff runs normally on the forwarded targets, but only when at least one non-option target other than the subcommand exists; extensionless files are then handled; the final exit code is the logical OR of both return codes.

## Known Issues
The original format branch re-forwarded the subcommand token, producing a duplicate "format" argument (plus stray positional targets) in the child command; the fixed behavior strips the subcommand token from the forwarded arguments exactly as the check branch does.

## Constraints
. No __future__ import. Stdlib only: os, pathlib, subprocess, sys, tempfile, typing.
"""

import os
from pathlib import Path
import subprocess
import sys
import tempfile
from typing import Any, Iterator, Sequence


# Extensions that ruff already understands (non-exhaustive but covers defaults).
KNOWN_EXTENSIONS: set[str] = {".py", ".pyi", ".pyw", ".ipynb"}

# Files/dirs to skip while walking.
SKIP_DIRS: set[str] = {
    ".git",
    ".hg",
    ".svn",
    ".tox",
    ".venv",
    "venv",
    "node_modules",
    "__pycache__",
    ".mypy_cache",
    ".ruff_cache",
    ".pytest_cache",
    "build",
    "dist",
    ".eggs",
}


def looks_like_python(path: Path) -> bool:
    """Heuristic: file has no extension and looks like Python source."""
    if path.suffix:
        return False
    try:
        if not path.is_file():
            return False
        with open(path, "rb") as f:
            head = f.read(4096)
    except OSError:
        return False

    # Shebang pointing to python
    if head.startswith(b"#!"):
        first_line = head.split(b"\n", 1)[0].lower()
        if b"python" in first_line:
            return True

    # Fallback: if it parses as python, treat it as python.
    try:
        compile(head.decode("utf-8", errors="replace"), str(path), "exec")
        return True
    except SyntaxError:
        return False
    except (UnicodeDecodeError, ValueError):
        return False


def find_extensionless_python_files(root: Path) -> Iterator[Path]:
    """Yield extensionless python-like files under root (recursively)."""

    if root.is_file():
        if looks_like_python(root):
            yield root
        return

    for dirpath, dirnames, filenames in os.walk(root):
        # prune skip dirs in-place
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            p = Path(dirpath) / name
            if looks_like_python(p):
                yield p


def split_targets(args: list[Any]) -> tuple[list[Any], list[Any]]:
    """
    Split args into:
      - ruff_args: args to pass straight to ruff (minus our extensionless targets)
      - ext_files: extensionless python files we need to handle manually
    """
    ruff_args = []
    ext_files = []
    # ruff subcommands that accept paths as positionals
    path_taking_subcommands = {"check", "format", "rule", "clean", "config"}

    i = 0
    while i < len(args):
        a = args[i]
        if a.startswith("-"):
            # Option that may take a value; forward as-is. We can't easily know
            # arity, so just forward the flag and let ruff handle it. If the next
            # token is a path it will be considered separately.
            ruff_args.append(a)
            i += 1
            continue

        p = Path(a)
        if p.exists():
            if p.is_dir():
                # Keep dir in ruff args AND collect extless files under it
                ruff_args.append(a)
                for f in find_extensionless_python_files(p):
                    ext_files.append(f)
                i += 1
                continue
            elif p.suffix in KNOWN_EXTENSIONS:
                ruff_args.append(a)
                i += 1
                continue
            elif not p.suffix and looks_like_python(p):
                # extensionless python file: handle via stdin
                ext_files.append(p)
                i += 1
                continue
            else:
                # Unknown file type; pass through (ruff will decide)
                ruff_args.append(a)
                i += 1
                continue
        else:
            # Could be a glob, subcommand, or non-existing path. Pass through.
            ruff_args.append(a)
            i += 1

    return ruff_args, ext_files


def determine_subcommand(args: list[Any]):
    for a in args:
        if not a.startswith("-"):
            return a
    return None


def run_ruff(args: list[Any]) -> int:

    return subprocess.run(["ruff", *args]).returncode


def handle_extensionless(subcommand: str, ext_files: Sequence[Path], extra_args: list[Any]) -> int:
    """
    For each extensionless file, invoke ruff with --stdin-filename so ruff
    applies all normal behavior (format / check --fix / etc.). If the
    subcommand is `format`, we capture stdout and rewrite the file.
    If the subcommand is `check` (possibly with --fix), we run the same way,
    letting ruff's own fix behavior apply via --fix and write-back.
    """

    rc = 0
    for f in ext_files:
        content = f.read_text(encoding="utf-8", errors="surrogateescape")

        if subcommand == "format":
            # ruff format reads stdin, writes formatted to stdout
            proc = subprocess.run(
                ["ruff", "format", "--stdin-filename", str(f), *extra_args],
                input=content,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="surrogateescape",
            )
            if proc.returncode != 0:
                sys.stderr.write(proc.stderr)
                rc = proc.returncode
                continue
            if proc.stdout != content:
                f.write_text(proc.stdout, encoding="utf-8", errors="surrogateescape")
        else:
            with tempfile.NamedTemporaryFile(
                "w", suffix=".py", delete=False, encoding="utf-8", errors="surrogateescape"
            ) as tmp:
                tmp.write(content)
                tmp_path = tmp.name
            try:
                # find the subcommand args after the subcommand itself
                idx = extra_args.index(subcommand) if subcommand in extra_args else -1
                post = extra_args[idx + 1 :] if idx >= 0 else extra_args
                proc = subprocess.run(
                    ["ruff", subcommand, *post, tmp_path],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="surrogateescape",
                )
                sys.stderr.write(proc.stderr)
                if proc.returncode != 0 and proc.returncode != 1:
                    rc = proc.returncode
                # If --fix was requested, copy the (possibly fixed) tmp back.
                if "--fix" in extra_args or "--unsafe-fixes" in extra_args:
                    new_content = Path(tmp_path).read_text(encoding="utf-8", errors="surrogateescape")
                    if new_content != content:
                        f.write_text(new_content, encoding="utf-8", errors="surrogateescape")
            finally:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
    return rc


def main() -> None:

    args = sys.argv[1:]
    if not args:
        os.execvp("ruff", ["ruff"])

    subcommand = determine_subcommand(args)
    if subcommand not in {"check", "format"}:
        # Not a subcommand that touches python source; forward verbatim.
        os.execvp("ruff", ["ruff", *args])

    ruff_args, ext_files = split_targets(args)

    rc = 0
    # Run ruff normally on non-extensionless targets
    if len(ruff_args) > 1 or (ruff_args and ruff_args[0] == subcommand and len(ruff_args) > 1):
        # Only run if we still have actual targets beyond the subcommand.
        has_targets = any(not a.startswith("-") and a != subcommand for a in ruff_args)
        if has_targets:
            rc = run_ruff(ruff_args)

    if ext_files:
        rc2 = handle_extensionless(subcommand, ext_files, ruff_args)
        rc = rc or rc2

    sys.exit(rc)


if __name__ == "__main__":
    raise SystemExit(main())
