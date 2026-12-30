#!/data/data/com.termux/files/usr/bin/env python
"""
Refactor cprint(text, 'color') -> cprint(text, color='color')
in-place.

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
