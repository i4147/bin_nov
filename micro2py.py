#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a MicroPython-to-standard-Python refactoring CLI that strips the u prefix from stdlib-module identifiers and filenames across a file tree.

## Interface
- _U_PREFIX_RE: compiled pattern matching a word-boundary "u" followed by a captured identifier (letter or underscore first, then word characters).
- is_stdlib(name: str) -> bool: on Python 3.10+ membership in sys.stdlib_module_names; on older interpreters a fallback via importlib.util.find_spec(name) being non-None, with ImportError, ValueError, and AttributeError treated as False.
- refactor_content(text: str) -> str: every u-prefixed identifier whose captured remainder names a stdlib module is replaced by the bare remainder; all other matches are untouched.
- _rename_target(path: Path) -> Path | None: when the stem is longer than one character, starts with "u", and the rest is a stdlib module name, the sibling path with the stripped stem and identical suffix; otherwise None.
- refactor_file(path: Path, dry_run: bool = False) -> tuple[bool, bool]: returns (content_changed, name_changed).
- _iter_py_files(root): a root that is a file yields it only when its suffix is .py; a directory yields rglob(root, "*.py").
- main(argv: list[str] | None = None) -> int.
- rglob(root, pattern="*", skip_dirs=None): corpus-standard scandir glob (never follows symlinks, skips heavy directories such as .git, __pycache__, virtualenvs, node_modules, caches; swallows OSError per subtree; patterns containing a slash delegate to pathlib).

CLI: positionals paths (nargs "*", type Path, default [Path(".")]; files or directories to refactor recursively); -n/--dry-run (store_true; only report what would change, touch nothing). Description "Refactor MicroPython .py files to standard Python."

## Behavior & Invariants
- Content: read as UTF-8; when the refactored text differs and it is not a dry run, write it back in place.
- Rename: when a rename target is identified and it is not a dry run, the file is renamed unless the target already exists, in which case it prints "  ! not renaming <old>: <new> already exists" and skips. name_changed is True whenever a rename target was identified, including dry runs and skipped renames.
- Roots default to ["."] when no paths are given; each root may be a file or a directory.
- Reporting: each affected file prints "<path>: <tags>" where tags are "content" and/or "rename", comma-space joined, in that order. Summary: "Nothing to do." when nothing changed, otherwise "Refactored <N> file(s)." or, in dry-run mode, "Would refactor <N> file(s).". Always returns 0.

## Constraints
- Shebang: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations.
- Stdlib: argparse, fnmatch, os, pathlib, re, sys; importlib.util is needed only for the pre-3.10 stdlib-detection fallback. No third-party dependencies.
"""

from __future__ import annotations
import argparse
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


if sys.version_info >= (3, 10):
    _STDLIB: set[str] | None = set(sys.stdlib_module_names)
else:  # pragma: no cover - fallback for older interpreters
    import importlib.util

    _STDLIB = None


def is_stdlib(name: str) -> bool:
    if _STDLIB is not None:
        return name in _STDLIB
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError, AttributeError):
        return False


_U_PREFIX_RE = re.compile(r"\bu([A-Za-z_][A-Za-z0-9_]*)\b")


def refactor_content(text: str) -> str:

    def repl(match: re.Match[str]) -> str:
        candidate = match.group(1)
        if is_stdlib(candidate):
            return candidate
        return match.group(0)

    return _U_PREFIX_RE.sub(repl, text)


def _rename_target(path: Path) -> Path | None:
    stem = path.stem
    if len(stem) > 1 and stem.startswith("u") and is_stdlib(stem[1:]):
        return path.with_name(stem[1:] + path.suffix)
    return None


def refactor_file(path: Path, dry_run: bool = False) -> tuple[bool, bool]:
    content_changed = False
    name_changed = False

    original = path.read_text(encoding="utf-8")
    updated = refactor_content(original)
    if updated != original:
        content_changed = True
        if not dry_run:
            path.write_text(updated, encoding="utf-8")

    new_path = _rename_target(path)
    if new_path is not None:
        name_changed = True
        if not dry_run:
            if new_path.exists():
                print(f"  ! not renaming {path.name}: {new_path.name} already exists")
            else:
                path.rename(new_path)

    return content_changed, name_changed


def _iter_py_files(root: Path):
    if root.is_file():
        if root.suffix == ".py":
            yield root
    elif root.is_dir():
        yield from rglob(root, "*.py")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Refactor MicroPython .py files to standard Python.")
    ap.add_argument(
        "paths",
        nargs="*",
        type=Path,
        default=[Path(".")],
        help="Files or directories to refactor (recursively). Defaults to '.' if omitted.",
    )
    ap.add_argument("-n", "--dry-run", action="store_true", help="Only report what would be changed; touch nothing.")
    args = ap.parse_args(argv)

    roots = args.paths or [Path(".")]

    total = 0
    for root in roots:
        for f in _iter_py_files(root):
            content_changed, name_changed = refactor_file(f, dry_run=args.dry_run)
            if content_changed or name_changed:
                total += 1
                tags = []
                if content_changed:
                    tags.append("content")
                if name_changed:
                    tags.append("rename")
                print(f"{f}: {', '.join(tags)}")

    if total == 0:
        print("Nothing to do.")
    else:
        verb = "Would refactor" if args.dry_run else "Refactored"
        print(f"{verb} {total} file(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
