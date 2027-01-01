#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI script that recursively runs a fast-forward-only git pull in every repository under the working directory.

## Goal
Starting at the current directory, find each git repository in the tree and update it, tolerating failures, then report completion.

## Interface
- def is_git_repo(path: Path) -> bool: True when path/.git is a directory.
- def git_pull(repo_path: Path) -> None: prints a blank line then "==> Pulling in repo: <path>", runs git -C <path> pull --ff-only with check=True, and on subprocess.CalledProcessError prints "⚠️  git pull failed in: <path>".
- def walk_and_pull(path: Path) -> None: if the directory is a repo, pull and return without descending; otherwise recurse into every child directory except one named ".git"; a PermissionError while listing is swallowed.
- def main() -> None: walk from Path.cwd(), then print a blank line and "Done.".

## Behavior & Invariants
- Pulls are strictly --ff-only; a failed pull never aborts the walk.
- Repositories are pulled but their subdirectories are never searched for nested repos.
- No CLI arguments; main returns None so the exit status is 0.
- A missing git executable propagates its error uncaught.

## Constraints
Stdlib only: pathlib, subprocess.  and from __future__ import annotations required; entry guarded by if __name__ == "__main__".
"""

from __future__ import annotations
from pathlib import Path
import subprocess


def is_git_repo(path: Path) -> bool:
    return (path / ".git").is_dir()


def git_pull(repo_path: Path) -> None:
    print(f"\n==> Pulling in repo: {repo_path}")
    try:
        subprocess.run(["git", "-C", str(repo_path), "pull", "--ff-only"], check=True)
    except subprocess.CalledProcessError:
        print(f"⚠️  git pull failed in: {repo_path}")


def walk_and_pull(path: Path) -> None:
    if is_git_repo(path):
        git_pull(path)
        return
    try:
        for item in path.iterdir():
            if item.is_dir() and item.name != ".git":
                walk_and_pull(item)
    except PermissionError:
        pass


def main() -> None:
    root = Path.cwd()
    walk_and_pull(root)
    print("\nDone.")


if __name__ == "__main__":
    raise SystemExit(main())
