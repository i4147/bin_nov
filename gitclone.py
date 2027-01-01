#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement gitclone.py, a CLI helper (command name g2) that clones a repository as a bare, single-branch mirror of its default branch, including submodules.

## Goal
Given a repo URL and optional target directory, detect the remote default branch, bare-clone just that branch with submodules recursively, and print follow-up update hints.

## Interface
- _default_branch(url: str) -> str | None: default branch name or None.
- _has_submodules(repo_dir: Path) -> bool: true when HEAD contains a .gitmodules blob.
- git_clone2(*args): the whole command; argv words are passed straight through, returns the exit code.
Script entry: exit with git_clone2(*sys.argv[1:]).

## Behavior and Invariants
- No arguments: print Usage: g2 <repo-url> [target-dir] and return 1.
- _default_branch runs git ls-remote --symref <url> HEAD with captured text output; a nonzero exit or no matching line returns None. The match is a line beginning with ref:, then refs/heads/<branch>, then HEAD.
- Missing branch: print a cross-mark message Could not determine default branch for <url> to stderr and return 1.
- Target default: the URL's final path segment with any trailing slash removed and a trailing .git stripped, then suffixed with .git. Print the detected branch and a progress line naming branch, URL, and target.
- Clone command: git clone --single-branch --branch <branch> --bare --recurse-submodules <url> <target>; a nonzero exit returns that code immediately.
- After a successful clone, probe for submodules via git -C <target> cat-file -e HEAD:.gitmodules; print a check-mark Done! line and the update hint cd <target> && git fetch origin <branch>, plus a submodule update hint (git submodule update --init --recursive --remote) when submodules exist. Return 0.

## Constraints
Shebang: Termux env python. No __future__ import. Stdlib only: pathlib, re, subprocess, sys. Keep the two underscore helpers plus git_clone2; all git work is subprocess-based.

## Spec Gaps
None.
"""

from pathlib import Path
import re
import subprocess
import sys


def _default_branch(url: str) -> str | None:
    result = subprocess.run(["git", "ls-remote", "--symref", url, "HEAD"], capture_output=True, text=True)
    if result.returncode != 0:
        return None

    for line in result.stdout.splitlines():
        m = re.match(r"^ref:\s+refs/heads/(\S+)\s+HEAD", line)
        if m:
            return m.group(1)
    return None


def _has_submodules(repo_dir: Path) -> bool:
    rc = subprocess.run(
        ["git", "-C", str(repo_dir), "cat-file", "-e", "HEAD:.gitmodules"], capture_output=True
    ).returncode
    return rc == 0


def git_clone2(*args):
    if not args:
        print("Usage: g2 <repo-url> [target-dir]")
        return 1

    url = args[0]
    target = args[1] if len(args) > 1 else ""

    branch = _default_branch(url)
    if not branch:
        print(f"❌ Could not determine default branch for {url}", file=sys.stderr)
        return 1

    repo = Path(url.rstrip("/")).name
    if repo.endswith(".git"):
        repo = repo[:-4]

    if not target:
        target = f"{repo}.git"

    print(f"🔍 Default branch: {branch}")
    print(f"📦 Cloning only '{branch}' (with submodules) from {url} into {target} ...")

    rc = subprocess.run([
        "git",
        "clone",
        "--single-branch",
        "--branch",
        branch,
        "--bare",
        "--recurse-submodules",
        url,
        target,
    ]).returncode
    if rc != 0:
        return rc

    target_path = Path(target)
    has_subs = _has_submodules(target_path)

    print("✅ Done!")
    print(f"   To update later: cd {target} && git fetch origin {branch}")
    if has_subs:
        print(f"   Update submodules: git submodule update --init --recursive --remote")

    return 0


if __name__ == "__main__":
    sys.exit(git_clone2(*sys.argv[1:]))
