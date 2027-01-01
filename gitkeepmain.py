#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement an interactive, destructive git repository cleaner that backs up the worktree, deletes every branch except main, and squashes history to a single commit.

## Goal
Run inside a git repository: warn, require explicit confirmation, create a backup copy of the worktree, switch to the main branch, force-delete all other branches, then squash history so only the last commit remains. Termux/Android CLI; every git call runs through the shell.

## Interface
- run_git_command(cmd: str, check=True, capture_output=True) -> CompletedProcess[str] | None: subprocess.run(cmd, shell=True, text=True); a CalledProcessError prints "Error running command: {cmd}", "Error: {e}" and, when present, "Stderr: {stderr}", then returns None.
- is_git_repository() -> bool: "git rev-parse --git-dir" with check=False succeeds.
- get_current_branch() -> str | None: stripped stdout of "git branch --show-current", or None.
- get_main_branch_name() -> str: prefer the "HEAD branch:" value from "git remote show origin" (check=False); else the first of main/master appearing in "git branch -l" (marker stripped); else "main".
- get_all_branches() -> list[str]: "git branch -l" lines stripped with the current-branch marker removed, empty lines dropped.
- delete_branches_except_main() -> list[str]: prints "Main branch: {main}" and "Found branches: {joined}"; force-deletes each branch not equal to main via "git branch -D {branch}" (check=False), printing "Deleting branch: {b}" then "✓ Deleted branch: {b}" or "✗ Failed to delete branch: {b}"; returns the deleted names.
- reset_to_last_commit() -> bool: prints "Resetting to last commit..." and the current commit from "git rev-parse HEAD" (failure returns False); then runs in order: git checkout --orphan temp_branch, git add -A, git commit -m "Squashed history - only keeping last commit", git branch -D {main}, git branch -m {main}; each step prints "Running: {cmd}" and any failure prints "Failed to run: {cmd}" and returns False; success prints "✓ Successfully reset to last commit" and returns True.
- alternative_reset_method(): prints "Using alternative reset method...", then runs git branch backup-before-cleanup, git reset --hard HEAD, git reflog expire --expire=now --all, git gc --prune=now --aggressive; failed steps print "Warning: Command failed: {cmd}"; ends "✓ Alternative reset completed". Returns True on completion (see Known Issues).
- create_backup() -> bool: copies "." into "git_backup_{timestamp}" where the timestamp comes from the shell date command (format YYYYmmdd_HHMMSS) using shutil.copytree with .git ignored; success prints "✓ Backup created: {dir}" and returns True; failure prints "✗ Failed to create backup: {e}" and returns False.
- main() -> None: prints a 40-dash banner with "GIT REPOSITORY CLEANER" and a destructive-operation warning; not a repository prints "Error: Not a git repository!" and exits 1; the prompt "Are you sure you want to continue? (yes/NO): " accepts only yes/y case-insensitively, else prints "Operation cancelled." and exits 0; backup failure asks "Backup failed. Continue anyway? (yes/NO): " with the same rule; prints current, main and all branches; checks out main when needed (failure prints "Failed to switch to {main}" and exits 1); deletes the other branches; runs the alternative reset and, only when it reports failure, reset_to_last_commit(); prints final status — the "git log --oneline" history indented four spaces and remaining branches — then "✓ Cleanup completed!" and the reminder "git push --force origin {main_branch}".
- Entry: try SystemExit(main()); KeyboardInterrupt prints "Operation cancelled by user." and exits 1; any other exception prints "An error : {e}" and exits 1.

## Known Issues
- The source's alternative_reset_method returns None, so the step-5 fallback check is always taken and reset_to_last_commit also runs every time. Fixed contract: alternative_reset_method returns True on success, and reset_to_last_commit runs only when it fails.

## Constraints
- ; from __future__ import annotations; stdlib only (shutil, subprocess, sys). No argparse; input() drives the flow; relies on coreutils date.
"""

from __future__ import annotations
import shutil
import subprocess
from subprocess import CompletedProcess
import sys


def run_git_command(cmd: str, check=True, capture_output=True) -> CompletedProcess[str] | None:
    try:
        return subprocess.run(cmd, shell=True, check=check, capture_output=capture_output, text=True)
    except subprocess.CalledProcessError as e:
        print(f"Error running command: {cmd}")
        print(f"Error: {e}")
        if e.stderr:
            print(f"Stderr: {e.stderr}")
        return None


def is_git_repository() -> bool:
    return run_git_command("git rev-parse --git-dir", check=False) is not None


def get_current_branch() -> str | None:
    result = run_git_command("git branch --show-current")
    if result and result.stdout:
        return result.stdout.strip()
    return None


def get_main_branch_name() -> str:
    result = run_git_command("git remote show origin", check=False)
    if result and "HEAD branch" in result.stdout:
        for line in result.stdout.split("\n"):
            if "HEAD branch" in line:
                return line.split(":")[1].strip()
    result = run_git_command("git branch -l")
    if result:
        branches = [b.strip().replace("* ", "") for b in result.stdout.split("\n") if b.strip()]
        for branch in branches:
            if branch in {"main", "master"}:
                return branch
    return "main"


def get_all_branches():
    result = run_git_command("git branch -l")
    if not result:
        return []
    branches = []
    for line in result.stdout.split("\n"):
        if line.strip():
            branch = line.strip().replace("* ", "")
            branches.append(branch)
    return branches


def delete_branches_except_main():
    main_branch = get_main_branch_name()
    branches = get_all_branches()
    print(f"Main branch: {main_branch}")
    print(f"Found branches: {', '.join(branches)}")
    deleted_branches = []
    for branch in branches:
        if branch != main_branch:
            print(f"Deleting branch: {branch}")
            result = run_git_command(f"git branch -D {branch}", check=False)
            if result and result.returncode == 0:
                deleted_branches.append(branch)
                print(f"✓ Deleted branch: {branch}")
            else:
                print(f"✗ Failed to delete branch: {branch}")
    return deleted_branches


def reset_to_last_commit() -> bool:
    print("Resetting to last commit...")
    result = run_git_command("git rev-parse HEAD")
    if not result:
        return False
    current_commit = result.stdout.strip()
    print(f"Current commit: {current_commit}")
    main_branch = get_main_branch_name()
    commands = [
        "git checkout --orphan temp_branch",
        "git add -A",
        'git commit -m "Squashed history - only keeping last commit"',
        f"git branch -D {main_branch}",
        f"git branch -m {main_branch}",
    ]
    for cmd in commands:
        print(f"Running: {cmd}")
        result = run_git_command(cmd, check=False)
        if not result or result.returncode != 0:
            print(f"Failed to run: {cmd}")
            return False
    print("✓ Successfully reset to last commit")
    return True


def alternative_reset_method() -> None:
    print("Using alternative reset method...")
    commands = [
        "git branch backup-before-cleanup",
        "git reset --hard HEAD",
        "git reflog expire --expire=now --all",
        "git gc --prune=now --aggressive",
    ]
    for cmd in commands:
        print(f"Running: {cmd}")
        result = run_git_command(cmd, check=False)
        if not result or result.returncode != 0:
            print(f"Warning: Command failed: {cmd}")
    print("✓ Alternative reset completed")


def create_backup() -> bool | None:
    backup_dir = f"git_backup_{subprocess.getoutput('date +%Y%m%d_%H%M%S')}"
    print(f"Creating backup in: {backup_dir}")
    try:
        shutil.copytree(".", backup_dir, ignore=shutil.ignore_patterns(".git"))
        print(f"✓ Backup created: {backup_dir}")
        return True
    except Exception as e:
        print(f"✗ Failed to create backup: {e}")
        return False


def main() -> None:
    print("-" * 40)
    print("GIT REPOSITORY CLEANER")
    print("WARNING: This is a DESTRUCTIVE operation!")
    print("It will delete all commits except the last one")
    print("and delete all branches except main/master.")
    print("-" * 40)
    if not is_git_repository():
        print("Error: Not a git repository!")
        sys.exit(1)
    response = input("\nAre you sure you want to continue? (yes/NO): ")
    if response.lower() not in {"yes", "y"}:
        print("Operation cancelled.")
        sys.exit(0)
    print("\n1. Creating backup...")
    if not create_backup():
        response = input("Backup failed. Continue anyway? (yes/NO): ")
        if response.lower() not in {"yes", "y"}:
            print("Operation cancelled.")
            sys.exit(0)
    print("\n2. Checking repository status...")
    main_branch = get_main_branch_name()
    current_branch = get_current_branch()
    branches = get_all_branches()
    print(f"   Current branch: {current_branch}")
    print(f"   Main branch: {main_branch}")
    print(f"   All branches: {', '.join(branches)}")
    if current_branch != main_branch:
        print(f"\n3. Switching to main branch: {main_branch}")
        result = run_git_command(f"git checkout {main_branch}", check=False)
        if not result or result.returncode != 0:
            print(f"Failed to switch to {main_branch}")
            sys.exit(1)
    print(f"\n4. Deleting branches except {main_branch}...")
    deleted_branches = delete_branches_except_main()
    if deleted_branches:
        print(f"   Deleted {len(deleted_branches)} branches")
    else:
        print("   No branches to delete")
    print("\n5. Resetting ...")
    if not alternative_reset_method():
        reset_to_last_commit()
    print("\n6. Final status:")
    result = run_git_command("git log --oneline")
    if result:
        print("   Commit history:")
        for line in result.stdout.strip().split("\n"):
            print(f"     {line}")
    branches = get_all_branches()
    print(f"   Remaining branches: {', '.join(branches)}")
    print("\n✓ Cleanup completed!")
    print("⚠️  Remember: You may need to force push to remote:")
    print(f"   git push --force origin {main_branch}")


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\nOperation cancelled by user.")
        sys.exit(1)
    except Exception as e:
        print(f"\nAn error : {e}")
        sys.exit(1)
