#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a regex-based in-place refactorer that converts trailing positional color arguments of cprint calls into color= keyword arguments, with check, write and diff modes.

## Interface
- rglob(root, pattern="*", skip_dirs=None) -> list of Path: scandir walk matching fnmatchcase; never follows symlinks; skips _RGLIB_SKIP_DIRS (default skip set: .git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle); slash patterns delegate to Path.rglob.
- COLORS = (cyan, white, dim, blue, yellow, green, red, magenta); _COLOR_ALT = the pipe-joined COLORS tuple.
- PATTERN (VERBOSE plus DOTALL): capture group 1 = "cprint(" plus greedily everything before the color argument; group 2 = the comma and surrounding whitespace; group 3 = the quote character; the color name matched case-insensitively from COLORS (it must be captured - see Known Issues); a final group for optional whitespace and the closing parenthesis. Only a call whose last argument is a bare quoted legacy color matches; calls with further arguments are untouched.
- refactor_source(src: str) -> (new_src, count): pure function; each match becomes prefix, comma, "color=", quote, the color name exactly as written, quote, closing parenthesis - original quote character and color casing preserved.
- process_file(path: Path, write: bool) -> (path, count, error, old, new): utf-8 read; UnicodeDecodeError or PermissionError -> (path, 0, str(e), None, None); nonzero count and write -> rewrite utf-8; old and new returned only when count is nonzero.
- Colors class with ANSI constants: RESET ESC[0m, RED ESC[31m, GREEN ESC[32m, CYAN ESC[36m, BOLD ESC[1m.
- _color_enabled(stream) -> bool: stream has isatty and it returns True.
- colored_diff(path, old, new, use_color) -> str: difflib.unified_diff over keepends lines labeled a/{path} and b/{path}; when colored: header lines starting +++ or --- get BOLD plus CYAN, @@ gets CYAN, additions GREEN, deletions RED, each colored line rstripped then closed with RESET and a newline; context lines pass through uncolored.
- main().

## CLI contract
description "Refactor cprint(text, 'color') -> cprint(text, color='color')."; mutually exclusive --check, -w/--write, --diff (all store_true); with none given, check mode is assumed. Scan root is always the cwd: rglob "*.py" further filtered against .venv, venv and __pycache__ path parts. Progress "Scanning {n} files..." to stderr. multiprocessing.Pool.starmap of process_file over (file, write) pairs. Per result: error -> "SKIP  {path}: {err}" to stderr; nonzero count increments the changed-file counter and prints per mode: --diff -> colored diff on stdout; -w -> "FIXED {path}: {n} call(s)"; --check -> "WOULD FIX {path}: {n} call(s)". Summaries: --check -> "{n} file(s) would change." to stderr plus exit 1 when any, else "No changes needed." to stderr; -w -> "Done. {n} file(s) modified."; --diff -> "Done. {n} file(s) with changes.".

## Known Issues
- The original PATTERN captured only four groups while the replacement referenced a fifth, and the color text sat inside non-capturing groups, so any actual match raised IndexError. The corrected pattern must capture the color name (with the closing parenthesis as the last group) so the replacement can re-emit it verbatim.

## Constraints
Stdlib: argparse, difflib, fnmatch.fnmatchcase, os, pathlib, re, sys; multiprocessing.Pool imported in main. No third-party modules. Shebang only; no __future__ import in source.
"""

import argparse
import difflib
from fnmatch import fnmatchcase
import os
from pathlib import Path
import re
import sys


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


# Allowed color names (lowercase); matching is case-insensitive and the
# original casing is preserved in the output.
COLORS = ("cyan", "white", "dim", "blue", "yellow", "green", "red", "magenta")
_COLOR_ALT = "|".join(COLORS)

# matches: cprint( <args...>, 'color' )  with the last arg being a bare string color
PATTERN = re.compile(
    rf"""(cprint\(.*)                          # cprint( ... up to color arg
        ([,]\s*)                              # comma before color
        (['"])(?i:(?:{_COLOR_ALT}))\3         # 'green' / "RED" / etc. (case-insensitive)
        (\s*\))                               # closing paren
    """,
    re.VERBOSE | re.DOTALL,
)


def refactor_source(src: str):
    """Return (new_src, count). Does not touch disk."""
    count = 0

    def repl(m):
        nonlocal count
        count += 1
        return f"{m.group(1)}{m.group(2)}color={m.group(3)}{m.group(4)}{m.group(3)}{m.group(5)}"

    new = PATTERN.sub(repl, src)
    return new, count


def process_file(path: Path, write: bool):
    try:
        src = path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, PermissionError) as e:
        return (path, 0, str(e), None, None)

    new, count = refactor_source(src)
    if count and write:
        path.write_text(new, encoding="utf-8")
    return (path, count, None, src if count else None, new if count else None)


# ---- colored diff ----------------------------------------------------------


class Colors:
    RESET = "\033[0m"
    RED = "\033[31m"
    GREEN = "\033[32m"
    CYAN = "\033[36m"
    BOLD = "\033[1m"


def _color_enabled(stream) -> bool:
    if not hasattr(stream, "isatty") or not stream.isatty():
        return False
    return True


def colored_diff(path: Path, old: str, new: str, use_color: bool) -> str:
    diff = difflib.unified_diff(
        old.splitlines(keepends=True), new.splitlines(keepends=True), fromfile=f"a/{path}", tofile=f"b/{path}"
    )
    lines = []
    for line in diff:
        if not use_color:
            lines.append(line)
            continue
        if line.startswith("+++") or line.startswith("---"):
            lines.append(f"{Colors.BOLD}{Colors.CYAN}{line.rstrip()}{Colors.RESET}\n")
        elif line.startswith("@@"):
            lines.append(f"{Colors.CYAN}{line.rstrip()}{Colors.RESET}\n")
        elif line.startswith("+"):
            lines.append(f"{Colors.GREEN}{line.rstrip()}{Colors.RESET}\n")
        elif line.startswith("-"):
            lines.append(f"{Colors.RED}{line.rstrip()}{Colors.RESET}\n")
        else:
            lines.append(line)
    return "".join(lines)


# ---- main ------------------------------------------------------------------


def main():
    from multiprocessing import Pool

    parser = argparse.ArgumentParser(description="Refactor cprint(text, 'color') -> cprint(text, color='color').")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--check", action="store_true", help="Report files that would change; exit non-zero if any would change."
    )
    mode.add_argument("-w", "--write", action="store_true", help="Apply the refactor in-place.")
    mode.add_argument(
        "--diff", action="store_true", help="Show a unified diff of the changes (colored when stdout is a TTY)."
    )
    args = parser.parse_args()

    if not (args.check or args.write or args.diff):
        args.check = True

    files = [
        p
        for p in rglob(Path("."), "*.py")
        if ".venv" not in p.parts and "venv" not in p.parts and "__pycache__" not in p.parts
    ]
    print(f"Scanning {len(files)} files...", file=sys.stderr)

    write = args.write
    with Pool() as pool:
        results = pool.starmap(process_file, [(f, write) for f in files])

    changed = 0
    use_color = _color_enabled(sys.stdout)

    for path, n, err, old, new in results:
        if err:
            print(f"SKIP  {path}: {err}", file=sys.stderr)
            continue
        if not n:
            continue
        changed += 1
        if args.diff:
            sys.stdout.write(colored_diff(path, old, new, use_color))
        elif args.write:
            print(f"FIXED {path}: {n} call(s)")
        else:
            print(f"WOULD FIX {path}: {n} call(s)")

    if args.check:
        if changed:
            print(f"{changed} file(s) would change.", file=sys.stderr)
            sys.exit(1)
        else:
            print("No changes needed.", file=sys.stderr)
    elif args.write:
        print(f"Done. {changed} file(s) modified.")
    elif args.diff:
        print(f"Done. {changed} file(s) with changes.")


if __name__ == "__main__":
    raise SystemExit(main())
