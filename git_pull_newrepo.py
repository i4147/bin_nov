#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Git repository sync tool that pulls repos with remotes and creates-and-pushes repos without one.

## Goal
Scan the working directory for git repositories. Repositories that already have a remote are pulled from origin; repositories without one get a fresh public GitHub repository created through the API, their origin remote configured, and their current branch pushed. Authentication uses GITHUB_TOKEN loaded from a .env file via python-dotenv.

## Interface
- find_git_repos(root_path: Path) -> list[Path]: iterate the direct children of root_path; non-hidden directories containing a .git entry are repositories; other non-hidden directories are searched recursively.
- create_github_repo(repo_name: str, github_token: str) -> str | None: POST https://api.github.com/user/repos with token authorization and the GitHub v3 Accept header; body: name, description "Repository for {name}", private False, auto_init False. Success returns the clone_url after printing "   ✅ GitHub repo created: {url}". On a failure with status 422 (already exists) print "   ⚠️  Repository '{name}' already exists on GitHub", resolve the authenticated login via get_github_username and return "https://github.com/{login}/{name}.git" after printing "   ℹ️  Using existing repo: {url}"; when that lookup fails return None. Other failures print "   ❌ Failed to create repo: {e}" and return None.
- get_github_username(github_token: str) -> str | None: GET https://api.github.com/user with token auth; return the login field, None on any error.
- setup_remote_and_push(repo: Repo, repo_path: Path, remote_url: str) -> bool: an existing origin gets set_url ("   🔄 Updated existing remote 'origin' to {url}"), otherwise create_remote ("   🔗 Added remote 'origin': {url}"); print "   📤 Pushing to GitHub..." and push the active branch with refspec branch-to-branch and set_upstream, then "   ✅ Pushed branch '{branch}' to GitHub" and True. GitCommandError prints "   ❌ Git error: {stderr or message}" and returns False; other exceptions print "   ❌ Error: {e}" and return False.
- process_repository(repo_path: Path, github_token: str) -> tuple[bool, str]: open a Repo; display the path relative to the cwd. With remotes: print the folder line with "(has remote)" and the branch, run repo.remotes.origin.pull(); success gives (True, "Pull successful") after "   ✅ Pull successful"; an error mentioning merge conflict gives (False, "Merge conflicts detected"); other failures give (False, "Pull failed: {stderr or message}"). Without remotes: print "(no remote configured)", create the GitHub repo, then push; outcomes "Created and pushed to {url}", "Failed to create GitHub repository", or "Failed to push to GitHub". Any unexpected exception gives (False, "Error: {message}").
- main() -> None.

## Behavior & Invariants
- load_dotenv runs at startup; a missing or empty GITHUB_TOKEN prints an error explaining the .env file format and stops (exit 0).
- No repositories found prints "No git repositories found" and stops.
- Per-repository failures never abort the run; results are collected and a SUMMARY block prints successful and failed repositories with their paths relative to the cwd.
- Ctrl-C prints a cancellation note; unexpected top-level exceptions print an error; exit 0 in both cases.

## Known Issues
The create_github_repo error handler reads the response object even when the request failed before any response existed (connection errors), which would raise NameError. The fixed behavior handles an absent response by reporting the failure and returning None.

## Constraints
; from __future__ import annotations. Stdlib: os, pathlib. Third-party as used: python-dotenv (load_dotenv reading ./.env), GitPython (git.Repo and git.GitCommandError; remotes, pull, push with refspec and set_upstream), requests (imported lazily inside the API functions; post/get with json bodies, raise_for_status, response.json()).
"""

from __future__ import annotations
import os
from pathlib import Path

from dotenv import load_dotenv
from git import GitCommandError, Repo


load_dotenv()


def find_git_repos(root_path: Path) -> list[Path]:
    repos = []
    for item in root_path.iterdir():
        if item.is_dir() and not item.name.startswith("."):
            if (item / ".git").exists():
                repos.append(item)
            else:
                repos.extend(find_git_repos(item))
    return repos


def create_github_repo(repo_name: str, github_token: str) -> str | None:
    import requests

    url = "https://api.github.com/user/repos"
    headers = {"Authorization": f"token {github_token}", "Accept": "application/vnd.github.v3+json"}
    data = {"name": repo_name, "description": f"Repository for {repo_name}", "private": False, "auto_init": False}
    try:
        response = requests.post(url, headers=headers, json=data)
        response.raise_for_status()
        repo_info = response.json()
        clone_url = repo_info["clone_url"]
        print(f"   ✅ GitHub repo created: {clone_url}")
        return clone_url
    except requests.exceptions.RequestException as e:
        if response.status_code == 422:
            print(f"   ⚠️  Repository '{repo_name}' already exists on GitHub")
            try:
                f"https://api.github.com/repos/{response.json().get('errors', [{}])[0].get('resource', '')}"
                username = get_github_username(github_token)
                if username:
                    existing_url = f"https://github.com/{username}/{repo_name}.git"
                    print(f"   ℹ️  Using existing repo: {existing_url}")
                    return existing_url
            except:
                pass
        else:
            print(f"   ❌ Failed to create repo: {e}")
        return None


def get_github_username(github_token: str) -> str | None:
    import requests

    url = "https://api.github.com/user"
    headers = {"Authorization": f"token {github_token}"}
    try:
        response = requests.get(url, headers=headers)
        response.raise_for_status()
        return response.json()["login"]
    except:
        return None


def setup_remote_and_push(repo: Repo, repo_path: Path, remote_url: str) -> bool:
    try:
        if "origin" in repo.remotes:
            repo.remotes.origin.set_url(remote_url)
            print(f"   🔄 Updated existing remote 'origin' to {remote_url}")
        else:
            repo.create_remote("origin", remote_url)
            print(f"   🔗 Added remote 'origin': {remote_url}")
        print("   📤 Pushing to GitHub...")
        current_branch = repo.active_branch.name
        repo.remotes.origin.push(refspec=f"{current_branch}:{current_branch}", set_upstream=True)
        print(f"   ✅ Pushed branch '{current_branch}' to GitHub")
        return True
    except GitCommandError as e:
        print(f"   ❌ Git error: {e.stderr.strip() if e.stderr else str(e)}")
        return False
    except Exception as e:
        print(f"   ❌ Error: {e}")
        return False


def process_repository(repo_path: Path, github_token: str) -> tuple[bool, str]:
    try:
        repo = Repo(repo_path)
        rel_path = repo_path.relative_to(Path.cwd())
        if repo.remotes:
            print(f"\n📁 {rel_path} (has remote)")
            print(f"   Branch: {repo.active_branch.name}")
            try:
                repo.remotes.origin.pull()
                print("   ✅ Pull successful")
                return True, "Pulled successfully"
            except GitCommandError as e:
                if "merge conflict" in str(e).lower():
                    return False, "Merge conflicts detected"
                return (False, f"Pull failed: {e.stderr.strip() if e.stderr else str(e)}")
        else:
            print(f"\n📁 {rel_path} (no remote configured)")
            print(f"   Creating GitHub repository: {repo_path.name}")
            remote_url = create_github_repo(repo_path.name, github_token)
            if not remote_url:
                return False, "Failed to create GitHub repository"
            if setup_remote_and_push(repo, repo_path, remote_url):
                return True, f"Created and pushed to {remote_url}"
            else:
                return False, "Failed to push to GitHub"
    except Exception as e:
        return False, f"Error: {e!s}"


def main() -> None:
    github_token = os.getenv("GITHUB_TOKEN")
    if not github_token:
        print("❌ Error: GITHUB_TOKEN not found in .env file")
        print("Please create a .env file with: GITHUB_TOKEN=your_token_here")
        return
    cwd = Path.cwd()
    print(f"🔍 Scanning for git repositories in: {cwd}")
    repos = find_git_repos(cwd)
    if not repos:
        print("No git repositories found")
        return
    print(f"Found {len(repos)} repository(ies)\n")
    results = []
    for repo_path in repos:
        success, message = process_repository(repo_path, github_token)
        results.append((repo_path, success, message))
    print("\n" + "=" * 40)
    print("SUMMARY")
    print("-" * 40)
    successful = [r for r in results if r[1]]
    failed = [r for r in results if not r[1]]
    if successful:
        print(f"\n✅ Successful ({len(successful)} repos):")
        for repo_path, _, msg in successful:
            print(f"   - {repo_path.relative_to(cwd)}: {msg}")
    if failed:
        print(f"\n❌ Failed ({len(failed)} repos):")
        for repo_path, _, msg in failed:
            print(f"   - {repo_path.relative_to(cwd)}: {msg}")


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\n\n⚠️  Operation cancelled by user")
    except Exception as e:
        print(f"\n❌ Unexpected error: {e}")
