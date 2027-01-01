#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement gitpuller.py, a Termux CLI tool that finds every git repository under the current directory and pulls the first remote of each.

## Goal
Scan the working directory tree for git repositories, run a pull on each one's first-configured remote, print per-repository progress with emoji-marked status lines, and finish with a summary of pulled and failed repositories. Never raises to the console: the entry point catches KeyboardInterrupt (prints an operation-cancelled line) and any other Exception (prints an unexpected-error line). No arguments, no exit codes.

## Interface
- find_git_repos(root_path: Path) -> list[Path]: recursively search for directories containing a .git entry. Only directories are considered; a directory that itself has .git is returned and not descended into; deeper repositories are found by recursing into other directories. Search order follows iterdir order.
- git_pull_all() -> None. Entry under the main guard calls git_pull_all() wrapped in the exception handlers. GitPython classes (Repo, GitCommandError) are imported lazily inside git_pull_all.

## Behavior and Invariants
Announce the scan with the cwd. If no repositories are found, print "No git repositories found" and stop; otherwise print the count found. For each repository (path shown relative to cwd): open it with Repo, print the active branch name. With no remotes: record failure "No remote configured" and print a failure line. Otherwise pull from the first remote (remotes[0]); for each pull result item: an item with an ERROR flag records the failure with its note text and prints it; any other item counts the pull as successful and prints the pulled commit if available, else an already-up-to-date line. GitCommandError and unexpected exceptions record the repository with the error string and print a failure line; processing continues with the next repository. Final summary after a 40-character separator: list successfully pulled repositories, then failed ones with their error text, both as cwd-relative paths.

## Constraints
; from __future__ import annotations. Stdlib: pathlib. Third-party: GitPython (git) - Repo(path) opens a repository, .active_branch.name, .remotes collection and .remotes[0].pull() returning items with .flags, .ERROR, .note, .commit attributes; GitCommandError is the pull failure exception.
"""

from __future__ import annotations
from pathlib import Path


def find_git_repos(root_path: Path) -> list[Path]:
    git_repos = []
    for item in root_path.iterdir():
        if not item.is_dir():
            continue
        if (item / ".git").exists():
            git_repos.append(item)
        else:
            git_repos.extend(find_git_repos(item))
    return git_repos


def git_pull_all() -> None:
    from git import GitCommandError, Repo

    cwd = Path.cwd()
    print(f"🔍 Scanning for git repositories in: {cwd}")
    repos = find_git_repos(cwd)
    if not repos:
        print("No git repositories found")
        return
    print(f"Found {len(repos)} git repository(ies)\n")
    pulled_repos = []
    failed_repos = []
    for repo_path in repos:
        print(f"📁 Repository: {repo_path.relative_to(cwd)}")
        try:
            repo = Repo(repo_path)
            current_branch = repo.active_branch.name
            print(f"   Branch: {current_branch}")
            if not repo.remotes:
                failed_repos.append((repo_path, "No remote configured"))
                print("   ❌ No remote configured")
                continue
            remote_name = repo.remotes[0].name
            pull_result = repo.remotes[remote_name].pull()
            success = False
            for info in pull_result:
                if hasattr(info, "flags"):
                    if info.flags & info.ERROR:
                        failed_repos.append((repo_path, str(info.note)))
                        print(f"   ❌ Failed: {info.note}")
                    else:
                        success = True
                        if hasattr(info, "commit") and info.commit:
                            print(f"   ✅ Pulled successfully: {info.commit}")
                        else:
                            print("   ℹ️  Already up to date")
                else:
                    success = True
                    print("   ✅ Pull completed")
            if success:
                pulled_repos.append(repo_path)
        except GitCommandError as e:
            failed_repos.append((repo_path, str(e)))
            print(f"   ❌ Git error: {e}")
        except Exception as e:
            failed_repos.append((repo_path, f"Unexpected error: {e!s}"))
            print(f"   ❌ Error: {e}")
    print("\n" + "=" * 40)
    print("SUMMARY")
    print("-" * 40)
    if pulled_repos:
        print(f"\n✅ Successfully pulled ({len(pulled_repos)} repos):")
        for repo_path in pulled_repos:
            print(f"   - {repo_path.relative_to(cwd)}")
    if failed_repos:
        print(f"\n❌ Failed ({len(failed_repos)} repos):")
        for repo_path, error in failed_repos:
            print(f"   - {repo_path.relative_to(cwd)}: {error}")


if __name__ == "__main__":
    try:
        git_pull_all()
    except KeyboardInterrupt:
        print("\n\n⚠️  Operation cancelled by user")
    except Exception as e:
        print(f"\n❌ Unexpected error: {e}")
