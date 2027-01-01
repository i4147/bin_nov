#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Check the working-tree status of every git repository directly under the current directory.

## Goal
Find sibling directories of the cwd that are non-hidden and contain a .git directory, run git status --porcelain in each (5 second timeout, parallel pool capped by CPU count and 8), and report how many repositories have changes or that all are clean.

## Interface
- get_repo_status(repo_path: Path) -> tuple[Path, bool, str | None]: a missing or non-directory .git → (path, False, "Not a git repository"); git status --porcelain (captured, text, timeout 5): non-zero rc → (path, False, "Git error: {stderr stripped}"); output parsed per line into "{two-char status} {file}" entries, the summary being the first five joined with ", " plus " (+{n} more)" when truncated → (path, True, summary); clean → (path, False, "Clean"); TimeoutExpired → (path, False, "Timeout checking git status"); other exceptions → (path, False, "Error: {e}").
- find_git_repos(directory: Path) -> list[Path]: direct children that are directories, not dot-prefixed, and contain a .git subdirectory.
- print_result(result: tuple[Path, bool, str | None]) -> None: clean repos print "✓ {name}: No changes" plus "  └─ {info}" when info is neither None nor "Clean"; changed repos print "✗ {name}: CHANGES DETECTED" plus "  └─ {info}".
- main().
Entry: SystemExit(main()) inside a try that turns KeyboardInterrupt into a blank-line-preceded message "Scan interrupted by user." with exit 1, and any other exception into "Error: {e}" with exit 1.

## Behavior
Prints "Scanning for git repositories in: {cwd}", "Found {n} git repository(ies)", "Checking repositories using {n} process(es)..."; multiprocessing Pool and cpu_count imported lazily, processes = min(cpu_count, len(repos), 8), pool.map. No repos → "No git repositories found in current directory." Summary framed by "=" * 40 lines: "⚠️  Found {n} repository(ies) with changes" or "✅ All repositories are clean".

## Constraints
 with the annotations future import; stdlib only: pathlib, subprocess, sys, multiprocessing.

## Known Issues
print_result is part of the API but main never calls it, so per-repository detail lines are not emitted.
"""

from __future__ import annotations
from pathlib import Path
import subprocess
import sys


def get_repo_status(repo_path: Path) -> tuple[Path, bool, str | None]:
    try:
        git_dir = repo_path / ".git"
        if not git_dir.exists() or not git_dir.is_dir():
            return (repo_path, False, "Not a git repository")
        result = subprocess.run(
            ["git", "status", "--porcelain"], cwd=repo_path, capture_output=True, text=True, timeout=5
        )
        if result.returncode != 0:
            return (repo_path, False, f"Git error: {result.stderr.strip()}")
        has_changes = bool(result.stdout.strip())
        if has_changes:
            lines = result.stdout.strip().split("\n")
            changes = []
            for line in lines:
                status = line[:2]
                file = line[3:]
                if status.strip():
                    changes.append(f"{status} {file}")
            change_summary = ", ".join(changes[:5])
            if len(changes) > 5:
                change_summary += f" (+{len(changes) - 5} more)"
            return (repo_path, True, change_summary)
        else:
            return (repo_path, False, "Clean")
    except subprocess.TimeoutExpired:
        return (repo_path, False, "Timeout checking git status")
    except Exception as e:
        return (repo_path, False, f"Error: {e!s}")


def find_git_repos(directory: Path) -> list[Path]:
    repos = []
    for item in directory.iterdir():
        if item.is_dir() and not item.name.startswith(".") and (item / ".git").is_dir():
            repos.append(item)
    return repos


def print_result(result: tuple[Path, bool, str | None]) -> None:
    path, has_changes, info = result
    if not has_changes:
        print(f"✓ {path.name}: No changes")
        if info and info != "Clean":
            print(f"  └─ {info}")
    else:
        print(f"✗ {path.name}: CHANGES DETECTED")
        if info:
            print(f"  └─ {info}")


def main():
    from multiprocessing import Pool, cpu_count

    root_dir = Path.cwd()
    print(f"Scanning for git repositories in: {root_dir}\n")
    repos = find_git_repos(root_dir)
    if not repos:
        print("No git repositories found in current directory.")
        return
    print(f"Found {len(repos)} git repository(ies)\n")
    num_processes = min(cpu_count(), len(repos), 8)
    print(f"Checking repositories using {num_processes} process(es)...\n")
    with Pool(processes=num_processes) as pool:
        results = pool.map(get_repo_status, repos)
    changed_count = sum(1 for _, has_changes, _ in results if has_changes)
    if changed_count > 0:
        print("=" * 40)
        print(f"⚠️  Found {changed_count} repository(ies) with changes")
        print("=" * 40)
    else:
        print("=" * 40)
        print("✅ All repositories are clean")
        print("=" * 40)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\n\nScan interrupted by user.")
        sys.exit(1)
    except Exception as e:
        print(f"\nError: {e}")
        sys.exit(1)
