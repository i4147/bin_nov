#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement git_differ.py, a Termux CLI tool that writes a JSON report comparing the two most recent commits of the repository in the current directory.

## Goal
Running it in a git repository produces diff_report.json in that directory describing the diff between HEAD and HEAD~1: metadata for both commits, per-file change stats, and the full patch text. On any git failure it prints "Error: {message}" to stderr and exits with code 1; on success it prints a confirmation line and exits 0.

## Interface
All functions take repo as a pathlib.Path used as the subprocess cwd.
- run_git(*args: str, cwd: Path) -> str: runs git with the given arguments, captures stdout and stderr as text without checking the return code; on nonzero exit raises RuntimeError whose message is "git {args joined by spaces} failed: {stripped stderr}".
- get_last_two_commits(repo: Path) -> tuple[str, str]: git log -2 --format=%H; returns (older, newer); raises RuntimeError "Repository needs at least 2 commits to diff." if fewer than two lines.
- get_commit_meta(repo: Path, commit_hash: str) -> dict: one git show -s line with a NUL-separated format (author name, email, date, subject); returns {"hash", "author", "email", "date", "subject"}.
- get_file_stats(repo: Path, older: str, newer: str) -> list[dict].
- get_patch(repo: Path, older: str, newer: str) -> str: the raw git diff between the two commits.
- build_report(repo: Path) -> dict with keys repo (resolved path string), from_commit, to_commit, files, patch.
- main() -> None. Entry under the main guard: raise SystemExit(main()).

## Behavior and Invariants
get_file_stats combines git diff --name-status and --numstat for the same pair. numstat rows have three tab-separated fields; a "-" add or delete count (binary files) becomes None, otherwise int. name-status rows: for statuses starting with R or C (renames, copies) with three fields, fields are status, old_path, path; otherwise fields are status, path with old_path None. Each file dict has keys status, path, old_path, insertions, deletions; files missing from numstat get None counts. JSON is written indented with encoding utf-8.

## Constraints
; from __future__ import annotations. Stdlib only: json, pathlib, subprocess, sys.
"""

from __future__ import annotations
import json
from pathlib import Path
import subprocess
import sys


def run_git(*args: str, cwd: Path) -> str:
    result = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {result.stderr.strip()}")
    return result.stdout


def get_last_two_commits(repo: Path) -> tuple[str, str]:
    log_output = run_git("log", "-2", "--format=%H", cwd=repo).strip().splitlines()
    if len(log_output) < 2:
        raise RuntimeError("Repository needs at least 2 commits to diff.")
    newer, older = log_output
    return older, newer


def get_commit_meta(repo: Path, commit_hash: str) -> dict:
    fmt = "%an%x00%ae%x00%ad%x00%s"
    line = run_git("show", "-s", f"--format={fmt}", commit_hash, cwd=repo).strip()
    author, email, date, subject = line.split("\x00")
    return {"hash": commit_hash, "author": author, "email": email, "date": date, "subject": subject}


def get_file_stats(repo: Path, older: str, newer: str) -> list[dict]:
    name_status = run_git("diff", "--name-status", older, newer, cwd=repo).strip().splitlines()
    numstat = run_git("diff", "--numstat", older, newer, cwd=repo).strip().splitlines()
    numstat_map = {}
    for line in numstat:
        parts = line.split("\t")
        if len(parts) == 3:
            added, deleted, path = parts
            numstat_map[path] = {
                "insertions": None if added == "-" else int(added),
                "deletions": None if deleted == "-" else int(deleted),
            }
    files = []
    for line in name_status:
        parts = line.split("\t")
        status = parts[0]
        if status.startswith(("R", "C")) and len(parts) == 3:
            old_path, path = parts[1], parts[2]
        else:
            old_path, path = None, parts[1]
        stats = numstat_map.get(path, {"insertions": None, "deletions": None})
        files.append({
            "status": status,
            "path": path,
            "old_path": old_path,
            "insertions": stats["insertions"],
            "deletions": stats["deletions"],
        })
    return files


def get_patch(repo: Path, older: str, newer: str) -> str:
    return run_git("diff", older, newer, cwd=repo)


def build_report(repo: Path) -> dict:
    older, newer = get_last_two_commits(repo)
    return {
        "repo": str(repo.resolve()),
        "from_commit": get_commit_meta(repo, older),
        "to_commit": get_commit_meta(repo, newer),
        "files": get_file_stats(repo, older, newer),
        "patch": get_patch(repo, older, newer),
    }


def main() -> None:
    repo = Path.cwd()
    output_path = repo / "diff_report.json"
    try:
        report = build_report(repo)
    except RuntimeError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
    output_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"✓ Wrote diff report: {output_path}")


if __name__ == "__main__":
    raise SystemExit(main())
