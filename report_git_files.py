#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a CLI that lists, for every reachable commit in a git repository, the paths added and removed, as text or JSON.

## Goal
Walk all refs (plus HEAD when present) of a repository (default: the current directory), compute per-commit added and removed paths — modifications ignored, renames appearing as remove plus add, merges compared against their first parent — and print a text report or emit JSON with -j.

## Interface
- class GitError(RuntimeError). @dataclass(slots=True) CommitInfo: commit_hash: str, parents: list[str], date: str, subject: str. @dataclass(slots=True) CommitReport: hash: str, date: str, subject: str, added: list[str], removed: list[str].
- run_git(cwd: Path, *args: str) -> bytes: runs git with both pipes and check=False; OSError raises GitError("Could not run Git: {exc}"); a nonzero exit raises GitError("{command} failed: {stderr detail or 'unknown Git error'}"); returns stdout.
- find_repository(path: Path) -> Path: expanduser plus resolve; not a directory raises GitError("Not a directory: {p}"); bare repositories (rev-parse --is-bare-repository prints "true") return as-is; otherwise the resolved rev-parse --show-toplevel.
- read_commits(repo: Path) -> list[CommitInfo]: git log --all (plus HEAD when rev-parse verifies it) --reverse --topo-order --format with hash, parents, short commit date and subject separated by NUL bytes; a malformed record raises GitError("Could not parse Git commit metadata."); parents split on whitespace.
- read_added_and_removed(repo: Path, commit: CommitInfo) -> tuple[list[str], list[str]]: commits with parents use git diff --no-renames --name-status --diff-filter=AD -z first-parent..commit; root commits use git diff-tree --root --no-commit-id --name-status -r --no-renames --diff-filter=AD -z commit; NUL-separated fields pair as (status, path); an odd count raises GitError("Could not parse changed paths for {hash}."); paths normalize as POSIX strings; only A and D statuses are kept; both output lists sorted.
- build_report(repo: Path) -> list[CommitReport]: commits in topological order mapped to reports.
- print_text(repo: Path, reports: list[CommitReport]) -> None: prints "Repository: {repo}"; empty input prints "No commits found."; per report a blank line then "{hash[:12]}  {date}  {subject or '(no subject)'}" followed by "  Added:" and "  Removed:" blocks listing each path indented four spaces or "(none)".
- main(argv: Sequence[str] | None = None) -> int: argparse description "List only added and removed paths for each reachable commit.", epilog noting all refs plus HEAD, rename handling and first-parent merges; positional repo, nargs="?", type=Path, default Path() ("repository directory (defaults to the current directory)"); -j / --json, store_true, dest "json_output" ("write a JSON report, including commits with no added or removed paths"). Any GitError prints "error: {exc}" to stderr and returns 2. JSON mode dumps {"repository": str(repo), "commits": [asdict(report) ...]} to stdout with indent 2 and ensure_ascii, plus a trailing newline; otherwise print_text runs. Return 0. Entry: raise SystemExit(main()).

## Behavior & Invariants
- The repository and working tree are never modified; every git call is read-only.
- Every commit appears in both output modes, including commits with no added or removed paths.

## Constraints
- ; from __future__ import annotations; stdlib only (argparse, dataclasses, json, os, pathlib, subprocess, sys, typing).
"""

from __future__ import annotations
import argparse
from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path, PurePosixPath
import subprocess
import sys
from typing import TYPE_CHECKING, Sequence


class GitError(RuntimeError):
    pass


@dataclass(slots=True)
class CommitInfo:
    commit_hash: str
    parents: list[str]
    date: str
    subject: str


@dataclass(slots=True)
class CommitReport:
    hash: str
    date: str
    subject: str
    added: list[str]
    removed: list[str]


def run_git(cwd: Path, *args: str) -> bytes:

    try:
        result = subprocess.run(["git", *args], cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    except OSError as exc:
        msg = f"Could not run Git: {exc}"
        raise GitError(msg) from exc
    if result.returncode != 0:
        detail = result.stderr.decode("utf-8", errors="replace").strip()
        command = " ".join(["git", *args])
        msg = f"{command} failed: {detail or 'unknown Git error'}"
        raise GitError(msg)
    return result.stdout


def find_repository(path: Path) -> Path:

    candidate = path.expanduser().resolve()
    if not candidate.is_dir():
        msg = f"Not a directory: {candidate}"
        raise GitError(msg)
    is_bare = run_git(candidate, "rev-parse", "--is-bare-repository").strip() == b"true"
    if is_bare:
        return candidate
    root = os.fsdecode(run_git(candidate, "rev-parse", "--show-toplevel").rstrip(b"\n"))
    return Path(root).expanduser().resolve()


def read_commits(repo: Path) -> list[CommitInfo]:
    revisions = ["--all"]
    try:
        run_git(repo, "rev-parse", "--verify", "--quiet", "HEAD")
    except GitError:
        pass
    else:
        revisions.append("HEAD")
    output = run_git(repo, "log", *revisions, "--reverse", "--topo-order", "--format=tformat:%H%x00%P%x00%cs%x00%s")
    commits: list[CommitInfo] = []
    for record in output.split(b"\n"):
        if not record:
            continue
        fields = record.split(b"\x00", 3)
        if len(fields) != 4:
            msg = "Could not parse Git commit metadata."
            raise GitError(msg)
        commits.append(
            CommitInfo(
                commit_hash=fields[0].decode("ascii"),
                parents=fields[1].decode("ascii").split(),
                date=fields[2].decode("ascii"),
                subject=fields[3].decode("utf-8", errors="replace"),
            )
        )
    return commits


def read_added_and_removed(repo: Path, commit: CommitInfo) -> tuple[list[str], list[str]]:

    if commit.parents:
        output = run_git(
            repo,
            "diff",
            "--no-renames",
            "--name-status",
            "--diff-filter=AD",
            "-z",
            commit.parents[0],
            commit.commit_hash,
        )
    else:
        output = run_git(
            repo,
            "diff-tree",
            "--root",
            "--no-commit-id",
            "--name-status",
            "-r",
            "--no-renames",
            "--diff-filter=AD",
            "-z",
            commit.commit_hash,
        )
    fields = output.split(b"\x00")
    if fields and fields[-1] == b"":
        fields.pop()
    if len(fields) % 2:
        msg = f"Could not parse changed paths for {commit.commit_hash}."
        raise GitError(msg)
    added: list[str] = []
    removed: list[str] = []
    for index in range(0, len(fields), 2):
        status, raw_path = fields[index], fields[index + 1]
        path = PurePosixPath(os.fsdecode(raw_path)).as_posix()
        if status == b"A":
            added.append(path)
        elif status == b"D":
            removed.append(path)
    return sorted(added), sorted(removed)


def build_report(repo: Path) -> list[CommitReport]:
    reports: list[CommitReport] = []
    for commit in read_commits(repo):
        added, removed = read_added_and_removed(repo, commit)
        reports.append(
            CommitReport(
                hash=commit.commit_hash, date=commit.date, subject=commit.subject, added=added, removed=removed
            )
        )
    return reports


def print_text(repo: Path, reports: list[CommitReport]) -> None:
    print(f"Repository: {repo}")
    if not reports:
        print("No commits found.")
        return
    for report in reports:
        print(f"\n{report.hash[:12]}  {report.date}  {report.subject or '(no subject)'}")
        for label, paths in (("Added", report.added), ("Removed", report.removed)):
            print(f"  {label}:")
            if paths:
                for path in paths:
                    print(f"    {path}")
            else:
                print("    (none)")


def main(argv: Sequence[str] | None = None) -> int:

    parser = argparse.ArgumentParser(
        description="List only added and removed paths for each reachable commit.",
        epilog=(
            "All refs and HEAD are included. Renames are shown as a removed old path and an added new path; "
            "merge commits are compared with their first parent."
        ),
    )
    parser.add_argument(
        "repo", nargs="?", type=Path, default=Path(), help="repository directory (defaults to the current directory)"
    )
    parser.add_argument(
        "-j",
        "--json",
        action="store_true",
        dest="json_output",
        help="write a JSON report, including commits with no added or removed paths",
    )
    args = parser.parse_args(argv)
    try:
        repo = find_repository(args.repo)
        reports = build_report(repo)
    except GitError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.json_output:
        payload = {"repository": str(repo), "commits": [asdict(report) for report in reports]}
        json.dump(payload, sys.stdout, indent=2, ensure_ascii=True)
        sys.stdout.write("\n")
    else:
        print_text(repo, reports)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
