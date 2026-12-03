#!/data/data/com.termux/files/usr/bin/env python
"""Confirm that edited scripts still parse before calling them fixed.

    tools/parse_check.py [--staged | --modified | FILES...]

ty is happy with code that a later Python release would reject (or that a
broken merge could corrupt), so every batch fix was followed by a cheap
``ast.parse`` pass over just the files that had changed. That is what this
does:

    --staged     every file staged in git (``git diff --cached --name-only``)
    --modified   every changed/untracked file (``git status --porcelain``)
    FILES...     exactly the files given

Only ``.py`` files are checked; others are skipped silently. Exits non-zero if
anything fails to parse.
"""

from __future__ import annotations

import argparse
import ast
import pathlib
import subprocess
import sys


def git_names(*args: str) -> list[str]:
    result = subprocess.run(["git", *args], capture_output=True, text=True, check=False)
    if result.returncode != 0:
        print(f"git {' '.join(args)} failed: {result.stderr.strip()}", file=sys.stderr)
        raise SystemExit(2)
    return [line for line in result.stdout.splitlines() if line.strip()]


def staged_files() -> list[str]:
    return git_names("diff", "--cached", "--name-only")


def modified_files() -> list[str]:
    # `git status --porcelain` collapses a whole untracked directory into a
    # single "?? tools/" entry, so list untracked files explicitly instead.
    entries = git_names("status", "--porcelain")
    names: list[str] = []
    for entry in entries:
        # "M  path", " M path", "?? path", "R  old -> new"
        path = entry[3:]
        if " -> " in path:
            path = path.split(" -> ", 1)[1]
        if entry.startswith("??") and path.endswith("/"):
            continue
        names.append(path)
    names.extend(git_names("ls-files", "--others", "--exclude-standard"))
    return names


def check(paths: list[str], root: pathlib.Path) -> int:
    failures = 0
    checked = 0
    for name in paths:
        path = pathlib.Path(name)
        if not path.is_absolute():
            path = root / path
        if path.suffix != ".py" or not path.is_file():
            continue
        checked += 1
        try:
            ast.parse(path.read_text(encoding="utf-8", errors="ignore"))
        except SyntaxError as exc:
            failures += 1
            print(f"PARSE FAIL: {name}: {exc}")
    print(f"checked {checked} file(s), {failures} failure(s)")
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--staged", action="store_true", help="check files staged in git")
    group.add_argument("--modified", action="store_true", help="check all changed/untracked files")
    parser.add_argument("files", nargs="*", help="explicit files to check")
    args = parser.parse_args(argv)

    root = pathlib.Path(__file__).resolve().parent.parent

    if args.staged:
        paths = staged_files()
    elif args.modified:
        paths = modified_files()
    elif args.files:
        paths = args.files
    else:
        parser.error("give --staged, --modified, or an explicit file list")

    return check(paths, root)


if __name__ == "__main__":
    raise SystemExit(main())
