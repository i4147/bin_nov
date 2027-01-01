#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Shallow-clone a GitHub repository with progress reporting and submodule follow-up.

## Goal
Given a repository URL or an "owner/repo" shorthand (bare values get the https://github.com/ prefix), check the repo size via the GitHub API, warn above 10 MB, clone with git clone --depth 1 --single-branch --branch main --progress, retry with master when main is missing, and offer submodule initialization when .gitmodules exists.

## Interface
- get_repo_size(repo_url) -> float (MB): lazily imports requests; the API URL replaces the first "github.com" occurrence with "api.github.com/repos"; the JSON "size" (KB) divided by 1024; any failure prints "[ERROR] Could not fetch repo size: {e}" and returns 0.
- clone_repo(repo, branch="main") -> None: lazily imports regex (as re) and tqdm; runs the git command above with piped stdout/stderr in text mode; stderr lines containing "Receiving objects:" have percent and MB extracted by regex and emitted via tqdm.write as "[PROGRESS] {p}% ({mb} MB)" (the raw line when no match); lines containing "fatal:" raise Exception(line); other non-empty lines emit "[INFO] {line}". Any failure is re-raised as Exception("[ERROR] Clone failed: {e}").
- main().

## Behavior
No argument → "[ERROR] Usage: script.py <repository_url>" and return (exit 0). "[INFO] Checking repository size for: {repo}"; above 10 MB prompts "[WARNING] Repository size is {x:.2f} MB. Continue? (y/n)" — anything but "y" prints "[INFO] Aborted by user." and returns. A clone failure whose message contains "not found" retries branch master after "[WARNING] 'main' branch not found, trying 'master'..."; other failures print "[ERROR] {e}" and return. When .gitmodules exists: prompt "[INFO] Submodules found. Initialize and update? (y/n)"; "y" runs git submodule update --init --recursive with check=True and captured output, then "[INFO] Submodules updated.".

## Constraints
 required; NO annotations future import. Stdlib: os, subprocess, sys. Third-party: requests, regex, tqdm (tqdm.write only).

## Known Issues
A failure of the master-branch retry propagates uncaught as a traceback.
"""

import os
import subprocess
import sys


def get_repo_size(repo_url):
    """Get repository size in MB using GitHub API."""
    import requests

    if not repo_url.startswith(("http://", "https://")):
        repo_url = f"https://github.com/{repo_url}"
    api_url = repo_url.replace("github.com", "api.github.com/repos", 1)
    try:
        response = requests.get(api_url)
        response.raise_for_status()
        size_kb = response.json().get("size", 0)
        return size_kb / 1024  # Convert KB to MB
    except Exception as e:
        print(f"[ERROR] Could not fetch repo size: {e}")
        return 0


def clone_repo(repo, branch="main"):
    """Clone repository with detailed progress output."""
    import regex as re
    from tqdm import tqdm

    if not repo.startswith(("http://", "https://")):
        repo = f"https://github.com/{repo}"
    cmd = ["git", "clone", "--depth", "1", "--single-branch", "--branch", branch, repo, "--progress"]
    print(f"[INFO] Cloning repository: {repo} (branch: {branch})")
    try:
        process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
        for line in process.stderr:
            line = line.strip()
            if "Receiving objects:" in line:
                progress = re.search(r"(\d+)%.*?(\d+\.?\d*)\s*MB", line)
                if progress:
                    percent, mb = progress.groups()
                    tqdm.write(f"[PROGRESS] {percent}% ({mb} MB)")
                else:
                    tqdm.write(f"[PROGRESS] {line}")
            elif "fatal:" in line:
                raise Exception(line)
            elif line:
                tqdm.write(f"[INFO] {line}")
    except Exception as e:
        raise Exception(f"[ERROR] Clone failed: {e}")


def main():
    if len(sys.argv) < 2:
        print("[ERROR] Usage: script.py <repository_url>")
        return
    repo = sys.argv[1].strip()
    print(f"[INFO] Checking repository size for: {repo}")
    size_mb = get_repo_size(repo)
    if size_mb > 10:
        print(f"[WARNING] Repository size is {size_mb:.2f} MB. Continue? (y/n)")
        if input().lower() != "y":
            print("[INFO] Aborted by user.")
            return

    try:
        clone_repo(repo, "main")
    except Exception as e:
        if "not found" in str(e):
            print("[WARNING] 'main' branch not found, trying 'master'...")
            clone_repo(repo, "master")
        else:
            print(f"[ERROR] {e}")
            return

    # Check for submodules
    if os.path.exists(".gitmodules"):
        print("[INFO] Submodules found. Initialize and update? (y/n)")
        if input().lower() == "y":
            print("[INFO] Initializing and updating submodules...")
            subprocess.run(
                ["git", "submodule", "update", "--init", "--recursive"],
                check=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            print("[INFO] Submodules updated.")


if __name__ == "__main__":
    raise SystemExit(main())
