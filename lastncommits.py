#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: List paths of files added in the last N git commits of the current repository.

## Goal
Query git for files with Added status in the most recent N commits and print each path. Symlinks among them are excluded.

## Interface
- get_created_files(n_commits: int) -> list: runs git log -n {n_commits} --pretty=format: --name-status --diff-filter=A with subprocess.run(capture_output=True, text=True, check=True). Parses stdout lines as tab-separated status and path rows; blank lines are skipped; parts[1] is the path, wrapped as Path; paths that are symlinks are skipped; returns the list of Path objects. On subprocess.CalledProcessError prints "✗ Git command failed: {stderr}" to stderr and exits 1; on any other exception prints "✗ Error: {e}" to stderr and exits 1.
- main(): argv handling and printing. Entry: if __name__ == "__main__": raise SystemExit(main()) with exit code 0 on success paths.

## Behavior & Invariants
- CLI (plain sys.argv): first positional argument is N, the number of commits. Missing argument prints a usage block with examples and exits 1. Non-integer N prints "✗ Error: '{arg}' is not a valid integer" to stderr, exit 1. N of zero or less prints "✗ Error: Number of commits must be positive" to stderr, exit 1.
- Files found: print each Path one per line to stdout. None found: print "No files created in the last {N} commit(s)" to stderr but still exit 0.

## Constraints
Stdlib only: __future__ annotations, pathlib, subprocess, sys. Requires the git binary on PATH and cwd inside a git work tree. Termux shebang.
"""

from __future__ import annotations
from pathlib import Path
import subprocess
import sys


def get_created_files(n_commits: int) -> list:
    try:
        cmd = ["git", "log", "-n", str(n_commits), "--pretty=format:", "--name-status", "--diff-filter=A"]
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)
        created_files = []
        for line in result.stdout.strip().split("\n"):
            if line.strip():
                parts = line.split("\t")
                if len(parts) >= 2:
                    path = parts[1]
                    path = Path(path)
                    if path.is_symlink():
                        continue
                    created_files.append(path)
        return created_files
    except subprocess.CalledProcessError as e:
        print(f"✗ Git command failed: {e.stderr}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"✗ Error: {e}", file=sys.stderr)
        sys.exit(1)


def main():
    if len(sys.argv) < 2:
        print("Usage: python3 list_commits.py <N>")
        print("       where N is the number of commits to analyze")
        print("\nExamples:")
        print("  python3 list_commits.py 5")
        print("  python3 list_commits.py 10")
        sys.exit(1)
    try:
        n_commits = int(sys.argv[1])
        if n_commits <= 0:
            print("✗ Error: Number of commits must be positive", file=sys.stderr)
            sys.exit(1)
        created_files = get_created_files(n_commits)
        if created_files:
            for path in created_files:
                print(path)
        else:
            print(f"No files created in the last {n_commits} commit(s)", file=sys.stderr)
    except ValueError:
        print(f"✗ Error: '{sys.argv[1]}' is not a valid integer", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    raise SystemExit(main())
