#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a one-shot GitHub commit-and-push tool: run it inside any directory and it commits everything and pushes, initializing or forking the repository as needed.

## Interface
- run_command(command: list[str]) -> subprocess.CompletedProcess: prints "Running: <space-joined command>" then runs subprocess.run with capture_output=True, text=True, check=True (so a nonzero exit raises CalledProcessError).
- auto_git_workflow() -> None: uses GitPython's Repo, imported locally.

## Behavior & Invariants
repo_path is the cwd and repo_name its basename. An existing repository (Repo() succeeds) is announced with a header print; otherwise print "Not a git repository. Initializing...", Repo.init, stage everything (git add -A) and commit "Initial commit: <YYYY-MM-DD HH:MM:SS>". If the repo has submodules run git submodule update --init --recursive. Stage everything and commit "Auto-commit: <YYYY-MM-DD HH:MM:SS>", echoing the message. Remotes: none, run gh repo create <repo_name> --public --source=. --push; on CalledProcessError prompt "Repository exists. Enter a unique name for the new repo: " via input() and retry with that name. With a remote: get the GitHub login via gh api user --jq .login; when the login is not a substring of the origin URL print "Not the owner. Forking repository...", run gh repo fork --remote true and push the active branch to the remote named fork; otherwise push to origin. Finish with "Workflow completed successfully.". As a script, any exception prints "Error: <e>" to stderr and exits 1.

## Constraints
; from __future__ import annotations; stdlib datetime/os/pathlib/subprocess/sys/typing; third-party GitPython (git.Repo, Repo.init, index.commit, the repo.git submodule and push API); the gh CLI must be on PATH.
"""

from __future__ import annotations
from datetime import datetime
import os
from pathlib import Path
import subprocess
import sys
from typing import TYPE_CHECKING


def run_command(command: list[str]) -> subprocess.CompletedProcess:

    print(f"Running: {' '.join(command)}")
    return subprocess.run(command, capture_output=True, text=True, check=True)


def auto_git_workflow() -> None:

    from git import Repo

    repo_path = os.getcwd()
    repo_name = Path(repo_path).name

    try:
        repo = Repo(repo_path)
        print(f"--- Detected repository: {repo_name} ---")
    except Exception:
        print("Not a git repository. Initializing...")
        repo = Repo.init(repo_path)
        repo.git.add(A=True)
        repo.index.commit(f"Initial commit: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

    if repo.submodules:
        print("Updating submodules...")
        repo.git.submodule("update", "--init", "--recursive")

    repo.git.add(A=True)
    commit_msg = f"Auto-commit: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
    repo.index.commit(commit_msg)
    print(f"Committed changes with message: '{commit_msg}'")

    remotes = repo.remotes
    if not remotes:
        print("No remote configured. Creating new repository on GitHub...")
        try:
            run_command(["gh", "repo", "create", repo_name, "--public", "--source=.", "--push"])
        except subprocess.CalledProcessError:
            new_name = input("Repository exists. Enter a unique name for the new repo: ")
            run_command(["gh", "repo", "create", new_name, "--public", "--source=.", "--push"])
    else:
        origin = remotes[0].url
        user = subprocess.check_output(["gh", "api", "user", "--jq", ".login"]).decode().strip()

        if user not in origin:
            print("Not the owner. Forking repository...")
            run_command(["gh", "repo", "fork", "--remote", "true"])
            repo.git.push("fork", repo.active_branch)
        else:
            print("Pushing to existing remote...")
            repo.remotes.origin.push()

    print("Workflow completed successfully.")


if __name__ == "__main__":
    try:
        auto_git_workflow()
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
