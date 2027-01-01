#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a git utility that squash-rebases the last N commits into one commit and then amends its author date, defaulting to today.

## Goal
Inside a git repository, combine the newest N commits (default 3) into a single commit through an automated interactive rebase, set the commit date, and print a force-push hint. CLI over the git binary only; Termux-friendly.

## Interface
- run_git(args: list[str], check: bool = True) -> subprocess.CompletedProcess: runs ["git", *args] capturing text output; CalledProcessError propagates when check is true.
- get_commit_count() -> int: rev-list --count HEAD.
- get_commit_message(commit: str) -> str: log -1 --format=%B.
- squash_commits(count: int, commit_date: str | None = None) -> bool: True on success.
- main() -> int: 0 success, 1 failure.
CLI: description "Squash the last N commits into one and set the date."; -c/--count (int, default 3); -d/--date (default None): "today" (case-insensitive) or an ISO string like "2026-09-27 14:30:00"; default is the current date/time.

## Behavior & Invariants
- Validation, each printing to stderr and returning False: count below 2 ("Error: Need at least 2 commits to squash, got {count}"); not inside a repo (rev-parse --git-dir fails, message "Error: Not inside a git repository"); count above the total commit count.
- Rebase plan: the oldest commit in the range gets "pick", the rest "squash", lines "ACTION SHA subject" ordered oldest-to-newest. The plan is injected through a temporary .sh editor script (sh shebang, heredoc writing the todo file git passes as its argument) that is chmod 0o755, passed as GIT_SEQUENCE_EDITOR merged into os.environ, and deleted in a finally block. git rebase -i HEAD~count runs with captured output.
- Rebase failure: print "Rebase failed: {stderr}", run git rebase --abort with errors ignored, return False.
- Date handling: None or "today" resolves to the current UTC time; otherwise parse ISO after normalizing a trailing Z offset marker, then re-format; unparseable strings pass through untouched. Format "%a, %d %b %Y %H:%M:%S %z", applied with git commit --amend --no-edit --date; amend failure prints the stderr and returns False.
- Success prints "Successfully squashed {count} commits into one.", "Commit date set to: {date}", then push advice: "To push to remote, run:" and "  git push --force-with-lease".

## Known Issues
- The oldest commit's message was fetched but never used, and only GIT_SEQUENCE_EDITOR was set, so git's squash step could still open a commit-message editor and the final message was uncontrolled. Fixed behavior: the rebase completes with no interactive prompting and the squashed commit keeps the oldest commit's message (fixup-style actions or a neutralized message editor).
- os was reached through a dynamic import inside the rebase call; import os at module top instead.

## Constraints
- ; no __future__ import. stdlib: argparse, datetime, pathlib, subprocess, sys, tempfile. No third-party deps.
- Entry: raise SystemExit(main()).
"""

import argparse
from datetime import datetime, timezone
from pathlib import Path
import subprocess
import sys
import tempfile


def run_git(args: list[str], check: bool = True) -> subprocess.CompletedProcess:
    result = subprocess.run(["git", *args], capture_output=True, text=True, check=check)
    return result


def get_commit_count() -> int:
    result = run_git(["rev-list", "--count", "HEAD"])
    return int(result.stdout.strip())


def get_commit_message(commit: str) -> str:
    result = run_git(["log", "-1", "--format=%B", commit])
    return result.stdout


def squash_commits(count: int, commit_date: str | None = None) -> bool:
    if count < 2:
        print(f"Error: Need at least 2 commits to squash, got {count}", file=sys.stderr)
        return False

    try:
        run_git(["rev-parse", "--git-dir"])
    except subprocess.CalledProcessError:
        print("Error: Not inside a git repository", file=sys.stderr)
        return False

    total_commits = get_commit_count()
    if count > total_commits:
        print(f"Error: Only {total_commits} commit(s) available, cannot squash {count}", file=sys.stderr)
        return False

    first_commit = run_git(["rev-parse", f"HEAD~{count - 1}"]).stdout.strip()
    commit_message = get_commit_message(first_commit)

    todo_lines = []
    for i in range(count):
        commit_sha = run_git(["rev-parse", f"HEAD~{count - 1 - i}"]).stdout.strip()
        subject = run_git(["log", "-1", "--format=%s", commit_sha]).stdout.strip()
        action = "pick" if i == 0 else "squash"
        todo_lines.append(f"{action} {commit_sha} {subject}")

    todo_text = "\n".join(todo_lines) + "\n"

    with tempfile.NamedTemporaryFile(mode="w", suffix=".sh", delete=False) as f:
        editor_script = rf"""
#!/bin/sh
cat > "\$1" << 'EOF'
{todo_text}
EOF
"""
        f.write(editor_script)
        editor_path = f.name

    try:
        Path(editor_path).chmod(0o755)

        env = {"GIT_SEQUENCE_EDITOR": editor_path}
        result = subprocess.run(
            ["git", "rebase", "-i", f"HEAD~{count}"],
            capture_output=True,
            text=True,
            env={**__import__("os").environ, **env},
        )

        if result.returncode != 0:
            print(f"Rebase failed: {result.stderr}", file=sys.stderr)

            run_git(["rebase", "--abort"], check=False)
            return False

    finally:
        Path(editor_path).unlink(missing_ok=True)

    if commit_date is None:
        date_str = datetime.now(timezone.utc).strftime("%a, %d %b %Y %H:%M:%S %z")
    else:
        try:
            parsed = datetime.fromisoformat(commit_date.replace("Z", "+00:00"))
            date_str = parsed.strftime("%a, %d %b %Y %H:%M:%S %z")
        except ValueError:
            date_str = commit_date

    amend_result = run_git(["commit", "--amend", "--no-edit", "--date", date_str], check=False)
    if amend_result.returncode != 0:
        print(f"Failed to amend commit date: {amend_result.stderr}", file=sys.stderr)
        return False

    print(f"Successfully squashed {count} commits into one.")
    print(f"Commit date set to: {date_str}")
    print("\nTo push to remote, run:")
    print("  git push --force-with-lease")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="Squash the last N commits into one and set the date.")
    parser.add_argument("-c", "--count", type=int, default=3, help="Number of commits to squash (default: 3)")
    parser.add_argument(
        "-d",
        "--date",
        default=None,
        help=(
            'Commit date. Use "today" for current date, or an ISO format '
            'string like "2026-09-27 14:30:00". Default: current date/time.'
        ),
    )
    args = parser.parse_args()

    if args.date and args.date.lower() == "today":
        args.date = None

    success = squash_commits(args.count, args.date)
    return 0 if success else 1


if __name__ == "__main__":
    raise SystemExit(main())
