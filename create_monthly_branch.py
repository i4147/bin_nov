#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement create_monthly_branch.py, a script that makes sure a named monthly branch (like january_2027) exists on the remote of a fixed repository, creating and pushing it if needed.

## Goal
Operate on the git repository at Path.home() / "bin": compute the current month's branch name, reuse an existing local or remote branch, or create it from the up-to-date main branch and push it to origin.

## Interface
- REPO_PATH = Path.home() / "bin" and MAIN_BRANCH = "main" (module constants).
- get_branch_name() -> str: lowercase English month name, an underscore, the four-digit year (e.g. january_2027).
- branch_exists(branch_name: str) -> bool: true when the branch exists locally or on origin.
- create_monthly_branch() -> bool: the whole workflow; true on success.
Script entry: abort with exit 1 printing Error: <REPO_PATH> is not a Git repository when REPO_PATH / .git is absent; otherwise exit 0 when create_monthly_branch() succeeds and 1 when it fails.

## Behavior and Invariants
- branch_exists runs git branch --list <name> in REPO_PATH (name in stdout means local) and, failing that, git ls-remote --heads origin <name> (a refs/heads/<name> match means remote). Any exception returns False.
- Creation sequence, each step via subprocess with check in REPO_PATH and captured output: git fetch --all; git checkout main; git pull; git checkout -b <branch>; git push -u origin <branch>; git checkout main. All output is suppressed; only the script's own lines print.
- Already exists: print a check-mark line naming the branch and return True without touching anything.
- CalledProcessError: print a cross-mark error line containing the decoded stderr when available, else the exception; return False.
- Start by printing Creating branch for <name>...; success ends with a check-mark Created and pushed branch: <name>.

## Constraints
Shebang: Termux env python; from __future__ import annotations first. Stdlib only: datetime, pathlib, subprocess, sys. Keep the three-function split and both constants.

## Spec Gaps
None.
"""

from __future__ import annotations
from datetime import datetime
from pathlib import Path
import subprocess
import sys


REPO_PATH = Path.home() / "bin"
MAIN_BRANCH = "main"


def get_branch_name() -> str:
    now = datetime.now()
    return f"{now.strftime('%B').lower()}_{now.year}"


def branch_exists(branch_name: str) -> bool:
    try:
        result = subprocess.run(["git", "branch", "--list", branch_name], cwd=REPO_PATH, capture_output=True, text=True)
        if branch_name in result.stdout:
            return True
        result = subprocess.run(
            ["git", "ls-remote", "--heads", "origin", branch_name], cwd=REPO_PATH, capture_output=True, text=True
        )
        return f"refs/heads/{branch_name}" in result.stdout
    except Exception:
        return False


def create_monthly_branch() -> bool:
    branch_name = get_branch_name()
    print(f"Creating branch for {branch_name}...")
    if branch_exists(branch_name):
        print(f"✓ Branch '{branch_name}' already exists")
        return True
    try:
        subprocess.run(["git", "fetch", "--all"], cwd=REPO_PATH, check=True, capture_output=True)
        subprocess.run(["git", "checkout", MAIN_BRANCH], cwd=REPO_PATH, check=True, capture_output=True)
        subprocess.run(["git", "pull"], cwd=REPO_PATH, check=True, capture_output=True)
        subprocess.run(["git", "checkout", "-b", branch_name], cwd=REPO_PATH, check=True, capture_output=True)
        subprocess.run(["git", "push", "-u", "origin", branch_name], cwd=REPO_PATH, check=True, capture_output=True)
        subprocess.run(["git", "checkout", MAIN_BRANCH], cwd=REPO_PATH, check=True, capture_output=True)
        print(f"✓ Created and pushed branch: {branch_name}")
        return True
    except subprocess.CalledProcessError as e:
        print(f"✗ Error: {e.stderr.decode() if e.stderr else str(e)}")
        return False


if __name__ == "__main__":
    if not (REPO_PATH / ".git").exists():
        print(f"Error: {REPO_PATH} is not a Git repository")
        sys.exit(1)
    success = create_monthly_branch()
    sys.exit(0 if success else 1)
