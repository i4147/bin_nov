#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement restore_all_historical_deletions.py, a Termux CLI tool that finds every file ever deleted in a git repository's history, checks out the ones missing from the workspace, and commits them.

## Goal
Analyze the full git log for deletions, map each historically deleted path to the commit that deleted it, restore paths that no longer exist in the working tree (preferring the parent of the deleting commit), and commit the restorations with the message "removed files". No arguments.

## Interface
- run_git_command(args: list[str]) -> str: runs git with the given arguments (check enabled, output captured as text) and returns the stripped stdout; a CalledProcessError prints a cross-marked "Git error executing {command}: {stripped stderr}" message to stdout and returns an empty string.
- main(): the whole flow. Entry: raise SystemExit(main()) under the main guard.

## Behavior and Invariants
Repository check: the current directory must contain a .git entry or git rev-parse --is-inside-work-tree must print "true"; otherwise print a cross-marked "Error: Current directory is not a Git repository root." and return. Announce the analysis, then run git log with --diff-filter=D, --pretty=format:%H, and --name-only. Empty output means no deletions ever: print a celebration line and return. Parse the log: a 40-character space-free line is a commit hash and becomes the current commit; any other non-blank line is a deleted path, recorded in a map only on first appearance (so the earliest deletion commit wins). Restore candidates are mapped paths that do not exist in the workspace now; none means an informational "already active or restored" line and return. Otherwise print a warning with the candidate count, then per file: print a restore line naming the path and the first 8 characters of the deleting commit; run git checkout of the deleting commit's parent for that path plus git add; on failure fall back to checking out the deleting commit itself plus git add; if both fail print an error line and continue. When any file was restored print a banner, run git commit -m "removed files", and print a summary header followed by the commit output; otherwise print that no files were restored. All console output goes to stdout, including errors.

## Constraints
; from __future__ import annotations. Stdlib only: pathlib, subprocess.

## Known Issues
The original helper used a bare return in its failure path, yielding None instead of a string; the corrected contract returns an empty string so callers can rely on str semantics.
"""

from __future__ import annotations
from pathlib import Path
import subprocess


def run_git_command(args: list[str]) -> str:
    try:
        result = subprocess.run(["git"] + args, capture_output=True, text=True, check=True)
        return result.stdout.strip()
    except subprocess.CalledProcessError as e:
        print(f"❌ Git error executing {' '.join(e.cmd)}:\n{e.stderr.strip()}")
        return


def main():
    repo_root = Path(".")
    if not (repo_root / ".git").exists() and not run_git_command(["rev-parse", "--is-inside-work-tree"]) == "true":
        print("❌ Error: Current directory is not a Git repository root.")
        return
    print("🔍 Analyzing repository history for all historical file deletions...")
    log_output = run_git_command(["log", "--diff-filter=D", "--pretty=format:%H", "--name-only"])
    if not log_output:
        print("🎉 No deleted files were found in this repository's entire history.")
        return
    deleted_files_map = {}
    current_commit_hash = None
    for line in log_output.splitlines():
        line = line.strip()
        if not line:
            continue
        if len(line) == 40 and " " not in line:
            current_commit_hash = line
        else:
            path = line
            if path not in deleted_files_map:
                deleted_files_map[path] = current_commit_hash
    files_to_restore = []
    for path_str, deletion_commit in deleted_files_map.items():
        if not Path(path_str).exists():
            files_to_restore.append((path_str, deletion_commit))
    if not files_to_restore:
        print("ℹ️  All historically deleted files are already active or restored in your workspace.")
        return
    print(f"⚠️  Found {len(files_to_restore)} historically deleted file(s) missing from your workspace.\n")
    restored_count = 0
    for path_str, deletion_commit in files_to_restore:
        print(f"🔄 Restoring: {path_str} (From commit prior to {deletion_commit[:8]})")
        try:
            run_git_command(["checkout", f"{deletion_commit}^", "--", path_str])
            run_git_command(["add", path_str])
            restored_count += 1
        except Exception:
            try:
                run_git_command(["checkout", deletion_commit, "--", path_str])
                run_git_command(["add", path_str])
                restored_count += 1
            except Exception as fallback_err:
                print(f"   ❌ Could not restore {path_str}: {fallback_err}")
    if restored_count > 0:
        print("\n💾 Committing restored files into the repository repository...")
        commit_output = run_git_command(["commit", "-m", "removed files"])
        print("\n📊 Git Commit Summary:")
        print(commit_output)
    else:
        print("\n❌ No files were successfully restored.")


if __name__ == "__main__":
    raise SystemExit(main())
