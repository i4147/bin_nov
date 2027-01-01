#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a Termux CLI git reporting tool with three subcommands - diff (JSON report between two refs, optional patch), status (one line per repository under a root, searched in parallel), and added-files (JSON of files added per commit) - all driven through the git CLI.

## Goal
Wrap git for quick reports on Android/Termux: a JSON diff report between two commits (with per-file status, numstat insertions/deletions, commit metadata, and optionally the full patch) written next to the repo; a fleet overview of every repository under a directory; and a JSON mapping of commit hash to files added in it. The tool shells out to git (subprocess) and never touches git state. Exit codes: 0 on success, 1 on git failures in diff/added-files.

## Interface
- rglob(root, pattern="*", skip_dirs=None) -> list[Path] - os.scandir-based recursive matcher replacing Path.rglob.
- run_git(repo: Path, *git_args: str) -> str - run git with cwd=repo, capture output, raise RuntimeError "git <args> failed: <stderr>" on nonzero exit, return stdout.
- try_git(repo: Path, *git_args: str) -> str | None - run_git, returning None instead of raising.
- last_two_commits(repo: Path) -> tuple[str, str] - (older, newer) = the two most recent full hashes, oldest first.
- commit_meta(repo: Path, ref: str) -> dict[str, str] - keys hash, author, email, date, subject (hash from rev-parse, the rest from one NUL-separated git show).
- file_stats(repo: Path, older: str, newer: str) -> list[dict[str, object]] - entries with keys status, path, old_path, insertions, deletions.
- cmd_diff(args) -> int; find_repos(root: Path) -> list[Path]; repo_status(repo: Path) -> dict[str, object]; cmd_status(args) -> int; cmd_added_files(args) -> int; build_parser() -> argparse.ArgumentParser; main(argv: Sequence[str] | None = None) -> int.
CLI (description "Git diff/status reporting."; subparsers dest="command", required=True):
- diff: positional repo (nargs="?", type=Path, default cwd), older (nargs="?", default None, "Older ref (default: HEAD~1)"), newer (nargs="?", default None, "Newer ref (default: HEAD)"), -o/--output (type=Path, default None, "Default: <repo>/diff_report.json"), -p/--patch (store_true, default True, "Include full patch (default)"), -n/--no-patch (dest patch, store_false, "Skip the patch text").
- status: positional root (nargs="?", type=Path, default cwd), -d/--dirty-only (store_true).
- added-files: positional repo (nargs="?", type=Path, default cwd), -o/--output (type=Path, default Path("added_files.json")).
Each subcommand registers its handler; main returns int(handler(args)).

## Behavior & Invariants
- diff: when both refs are given use them, otherwise both fall back to the defaults derived from last_two_commits (HEAD~1 and HEAD) - giving only one ref selects the defaults for both. The report dict has repo (resolved absolute path string), from_commit and to_commit (commit_meta dicts), and files (file_stats list). The patch key holds the raw git diff text and is present unless --no-patch. All git failures (RuntimeError) print "Error: <message>" to stderr and return 1. The report is written with dh.atomic_write(out, json.dumps(report, indent=2) + trailing newline, encoding="utf-8") where out is --output or <repo>/diff_report.json; then "Wrote diff report (<n> file(s)): <out>" is printed.
- file_stats: parse git diff --numstat into a path-keyed map where "-" counts become None; parse git diff --name-status into entries where status is the first tab field, path the last, and old_path is set only for rename/copy statuses (first letter R or C with three tab fields); insertions/deletions come from the numstat map (missing entries are (None, None)). Blank name-status lines are skipped.
- status: find_repos collects every directory containing a .git entry found by rglob (symlinks never followed, heavy dirs like node_modules and caches pruned), deduplicated and sorted. No repos: print "No git repositories under <root>" and return 0. repo_status uses try_git for every query so a broken repo degrades gracefully: branch from rev-parse --abbrev-ref HEAD (or "?"), porcelain status lines (dirty = any nonblank line, changed = their count), upstream ahead/behind string from rev-list --left-right --count HEAD...@{upstream}, last_commit from log -1 --format=%h %s (empty when unavailable). Repos are queried in parallel with a ProcessPoolExecutor of max(1, MAX_WORKERS) workers via pool.map. Output is sorted by repo path; --dirty-only hides clean repos; each line reads "<repo> [<branch>] dirty (<n> changed)|clean[ upstream:<ahead-behind>] last: <short-hash subject>"; a trailing "# <shown>/<total> repo(s) shown" goes to stderr. Always returns 0.
- added-files: run git log --diff-filter=A --name-only --pretty=format:COMMIT %h; a None result prints "Error: not a git repository (or empty)." to stderr and returns 1. Parse into an ordered dict keyed by the first 8 characters of each commit hash with sorted basenames of added files (only the file name component is kept, not directories); a sentinel line flushes the last commit. Write json.dumps(result, indent=2) plus a trailing newline via dh.atomic_write to --output (default added_files.json in the CWD), print "Wrote <n> commit(s) to <output>", return 0.
- All JSON output ends with exactly one trailing newline. MAX_WORKERS comes from dh; ProcessPoolExecutor is imported lazily inside cmd_status.

## Constraints
- ; `from __future__ import annotations` required.
- Stdlib as used: argparse, collections.abc.Sequence, fnmatch.fnmatchcase, json, os, pathlib.Path, subprocess, sys, typing. Third-party as used: dh (MAX_WORKERS int, atomic_write(path, text, encoding="utf-8") atomic temp-plus-rename text writer). git must exist on PATH; the tool never uses any git library. Keep the scandir walker, the try_git soft-failure pattern, and the parallel status sweep.

## Spec Gaps
- The module docstring in the original is garbled (truncated sentences); only the argparse description "Git diff/status reporting." is contract-relevant.
"""

from __future__ import annotations
import argparse
from collections.abc import Sequence
from fnmatch import fnmatchcase
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import TYPE_CHECKING

from dh import MAX_WORKERS, atomic_write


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


def run_git(repo: Path, *git_args: str) -> str:

    proc = subprocess.run(["git", *git_args], cwd=repo, capture_output=True, text=True)
    if proc.returncode != 0:
        msg = f"git {' '.join(git_args)} failed: {proc.stderr.strip()}"
        raise RuntimeError(msg)
    return proc.stdout


def try_git(repo: Path, *git_args: str) -> str | None:
    try:
        return run_git(repo, *git_args)
    except RuntimeError:
        return None


def last_two_commits(repo: Path) -> tuple[str, str]:
    out: list[str] = run_git(repo, "log", "-2", "--format=%H").strip().splitlines()
    if len(out) < 2:
        msg = "Repository needs at least 2 commits to diff."
        raise RuntimeError(msg)
    return out[1], out[0]


def commit_meta(repo: Path, ref: str) -> dict[str, str]:
    fmt: str = "%an%x00%ae%x00%ad%x00%s"
    line: str = run_git(repo, "show", "-s", f"--format={fmt}", ref).strip()
    author, email, date, subject = line.split("\x00")
    full: str = run_git(repo, "rev-parse", ref).strip()
    return {"hash": full, "author": author, "email": email, "date": date, "subject": subject}


def file_stats(repo: Path, older: str, newer: str) -> list[dict[str, object]]:
    numstat: dict[str, tuple[int | None, int | None]] = {}
    for line in run_git(repo, "diff", "--numstat", older, newer).splitlines():
        parts: list[str] = line.split("\t")
        if len(parts) == 3:
            added, deleted, path = parts
            numstat[path] = (None if added == "-" else int(added), None if deleted == "-" else int(deleted))
    files: list[dict[str, object]] = []
    for line in run_git(repo, "diff", "--name-status", older, newer).splitlines():
        if not line.strip():
            continue
        parts = line.split("\t")
        status: str = parts[0]
        path: str = parts[-1]
        old_path: str | None = parts[1] if status.startswith(("R", "C")) and len(parts) == 3 else None
        ins, dele = numstat.get(path, (None, None))
        files.append({"status": status, "path": path, "old_path": old_path, "insertions": ins, "deletions": dele})
    return files


def cmd_diff(args: argparse.Namespace) -> int:

    repo: Path = args.repo
    try:
        older, newer = (args.older, args.newer) if args.older and args.newer else last_two_commits(repo)
        report: dict[str, object] = {
            "repo": str(repo.resolve()),
            "from_commit": commit_meta(repo, older),
            "to_commit": commit_meta(repo, newer),
            "files": file_stats(repo, older, newer),
        }
        if args.patch:
            report["patch"] = run_git(repo, "diff", older, newer)
    except RuntimeError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    out: Path = args.output or repo / "diff_report.json"
    atomic_write(out, json.dumps(report, indent=2) + "\n", encoding="utf-8")
    files: object = report["files"]
    count: int = len(files) if isinstance(files, list) else 0
    print(f"Wrote diff report ({count} file(s)): {out}")
    return 0


def find_repos(root: Path) -> list[Path]:

    repos: list[Path] = []
    for git_dir in rglob(root, ".git"):
        repos.append(git_dir.parent)
    return sorted(set(repos))


def repo_status(repo: Path) -> dict[str, object]:
    branch: str = (try_git(repo, "rev-parse", "--abbrev-ref", "HEAD") or "?").strip()
    porcelain: str = try_git(repo, "status", "--porcelain") or ""
    changed: list[str] = [line for line in porcelain.splitlines() if line.strip()]
    ahead_behind: str = (try_git(repo, "rev-list", "--left-right", "--count", "HEAD...@{upstream}") or "").strip()
    last: str = (try_git(repo, "log", "-1", "--format=%h %s") or "").strip()
    return {
        "repo": str(repo),
        "branch": branch,
        "dirty": bool(changed),
        "changed": len(changed),
        "upstream": ahead_behind,
        "last_commit": last,
    }


def cmd_status(args: argparse.Namespace) -> int:

    from concurrent.futures import ProcessPoolExecutor

    repos: list[Path] = find_repos(args.root)
    if not repos:
        print(f"No git repositories under {args.root}")
        return 0
    with ProcessPoolExecutor(max_workers=max(1, MAX_WORKERS)) as pool:
        results: list[dict[str, object]] = list(pool.map(repo_status, repos))
    shown: int = 0
    for info in sorted(results, key=lambda item: str(item["repo"])):
        if args.dirty_only and not info["dirty"]:
            continue
        shown += 1
        state: str = f"dirty ({info['changed']} changed)" if info["dirty"] else "clean"
        up: str = f" upstream:{info['upstream']}" if info["upstream"] else ""
        print(f"{info['repo']} [{info['branch']}] {state}{up} last: {info['last_commit']}")
    print(f"# {shown}/{len(results)} repo(s) shown", file=sys.stderr)
    return 0


def cmd_added_files(args: argparse.Namespace) -> int:

    out: str | None = try_git(args.repo, "log", "--diff-filter=A", "--name-only", "--pretty=format:COMMIT %h")
    if out is None:
        print("Error: not a git repository (or empty).", file=sys.stderr)
        return 1
    result: dict[str, list[str]] = {}
    current: str | None = None
    names: set[str] = set()
    for line in out.splitlines() + ["COMMIT END"]:
        if line.startswith("COMMIT "):
            if current is not None:
                result[current] = sorted(names)
            current = line.removeprefix("COMMIT ").strip()[:8]
            names = set()
        elif line.strip():
            names.add(Path(line.strip()).name)
    atomic_write(args.output, json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {len(result)} commit(s) to {args.output}")
    return 0


def build_parser() -> argparse.ArgumentParser:

    parser = argparse.ArgumentParser(description="Git diff/status reporting.")
    sub = parser.add_subparsers(dest="command", required=True)
    df = sub.add_parser("diff", help="JSON report between two commits")
    df.add_argument("repo", nargs="?", type=Path, default=Path.cwd())
    df.add_argument("older", nargs="?", default=None, help="Older ref (default: HEAD~1)")
    df.add_argument("newer", nargs="?", default=None, help="Newer ref (default: HEAD)")
    df.add_argument("-o", "--output", type=Path, default=None, help="Default: <repo>/diff_report.json")
    df.add_argument("-p", "--patch", action="store_true", default=True, help="Include full patch (default)")
    df.add_argument("-n", "--no-patch", dest="patch", action="store_false", help="Skip the patch text")
    df.set_defaults(handler=cmd_diff)
    st = sub.add_parser("status", help="Status of every repo under a root")
    st.add_argument("root", nargs="?", type=Path, default=Path.cwd())
    st.add_argument("-d", "--dirty-only", action="store_true")
    st.set_defaults(handler=cmd_status)
    af = sub.add_parser("added-files", help="Files added per commit (JSON)")
    af.add_argument("repo", nargs="?", type=Path, default=Path.cwd())
    af.add_argument("-o", "--output", type=Path, default=Path("added_files.json"))
    af.set_defaults(handler=cmd_added_files)
    return parser


def main(argv: Sequence[str] | None = None) -> int:

    args: argparse.Namespace = build_parser().parse_args(argv)
    return int(args.handler(args))


if __name__ == "__main__":
    raise SystemExit(main())
