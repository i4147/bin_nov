#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Walk the tree below the current directory and run git restore in every Git repository found.

## Goal
Termux/Android CLI tool. Run from any directory with no arguments: it visits every directory under the current working directory, and for each one that is a Git repository it resets all tracked files to their pristine checked-out state with git restore. Importable as a module; all work happens in main().

## Interface
- is_git_repo(path: Path) -> bool: True when path contains a .git subdirectory.
- git_pull(repo_path: Path) -> None: runs the git command in one repo and prints status. The name is historical; the command actually run is restore, not pull.
- main() -> None: does the walk and orchestration.
Entry: the standard if __name__ == "__main__" guard calls raise SystemExit(main()); main returns None so the exit status is 0.

## Behavior
- The walk starts at Path.cwd() and covers the root directory itself plus all descendants (os.walk).
- For every visited directory where is_git_repo is true, git_pull prints an empty line, then "==> Pulling in repo: {repo_path}", then runs subprocess.run(["git", "-C", str(repo_path), "restore", "."], check=True).
- CalledProcessError is caught and reported as a line consisting of a warning-sign character (U+26A0 with variation selector) followed by two spaces and "git pull failed in: {repo_path}"; the walk then continues with other repos. A missing git binary is not caught and aborts the run.
- After the walk main prints an empty line and then "Done.".
- Nested repositories are all processed; a repo inside another repo gets its own restore pass.

## Constraints
- stdlib only: os, pathlib, subprocess.
- shebang "#!/data/data/com.termux/files/usr/bin/env python"; "from __future__ import annotations".
"""

from __future__ import annotations
import os
from pathlib import Path
import subprocess


def is_git_repo(path: Path) -> bool:
    return (path / ".git").is_dir()


def git_pull(repo_path: Path) -> None:
    print(f"\n==> Pulling in repo: {repo_path}")
    try:
        subprocess.run(["git", "-C", str(repo_path), "restore", "."], check=True)
    except subprocess.CalledProcessError:
        print(f"⚠️  git pull failed in: {repo_path}")


def main() -> None:
    root = Path.cwd()
    for dirpath, _dirnames, _filenames in os.walk(root):
        current = Path(dirpath)
        if is_git_repo(current):
            git_pull(current)
    print("\nDone.")


if __name__ == "__main__":
    raise SystemExit(main())
