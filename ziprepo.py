#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement ziprepo.py, a CLI tool that downloads a GitHub repository branch as a ZIP archive using a token from the environment.

## Interface
Shebang `#!/data/data/com.termux/files/usr/bin/env python`, `from __future__ import annotations`; stdlib argparse/os/pathlib/sys plus third-party dotenv (load_dotenv), loguru (logger), and github (PyGithub: Github, GithubException — imported locally inside the download function). Module setup at import: logger configured to write to stdout at INFO level with message-only format (no timestamps or levels), and environment loaded from <home>/.env when that file exists.

Function:
- `download_repo_zip(username: str, repo: str, branch: str = "main", output_name: str | None = None) -> Path | None` — require the GITHUB_TOKEN environment variable, logging an error about it being unset and returning None when missing. Connect with Github(token); print `Connecting to repository: <username/repo>...` then `Fetching zipball for branch: <branch>...`; fetch the branch zipball bytes, print a package-emoji line `Download size: <MB, 2 decimals> MB (<comma-grouped bytes> bytes)`; default output name is `<repo>-<branch>.zip`; write the bytes to that path and print a check-emoji line `Successfully downloaded: <absolute path>`, returning the path. GithubException logs the API message from the error data as a GitHub error; any other exception logs it as a generic error; both return None.
- `main() -> None`.

## Behavior
argparse: description "Download a GitHub repository as ZIP archive"; positional `repo` with help text requiring the username/repo form; `--branch/-b` default "main"; `--output/-o` optional output filename. A repo argument without a slash logs an error that the repository must be in username/repo format and exits 1. Split on the first slash into username and repo, download, and exit 1 when the result is None. Entry: main guard `raise SystemExit(main())`.
"""

from __future__ import annotations
import argparse
import os
from pathlib import Path
import sys

from dotenv import load_dotenv
from loguru import logger


logger.remove()
logger.add(sys.stdout, level="INFO", format="{message}")
env_path = Path.home() / ".env"
if env_path.exists():
    load_dotenv(env_path)


def download_repo_zip(username: str, repo: str, branch: str = "main", output_name: str | None = None) -> Path | None:
    from github import Github, GithubException

    token = os.getenv("GITHUB_TOKEN")
    if not token:
        logger.error("❌ Error: GITHUB_TOKEN environment variable not set.")
        return None
    g = Github(token)
    try:
        repo_full_name = f"{username}/{repo}"
        print(f"Connecting to repository: {repo_full_name}...")
        repo_obj = g.get_repo(repo_full_name)
        print(f"Fetching zipball for branch: {branch}...")
        zip_data = repo_obj.get_zipball(branch)
        size_mb = len(zip_data) / (1024 * 1024)
        print(f"📦 Download size: {size_mb:.2f} MB ({len(zip_data):,} bytes)")
        if output_name is None:
            output_name = f"{repo}-{branch}.zip"
        out_path = Path(output_name)
        out_path.write_bytes(zip_data)
        print(f"✅ Successfully downloaded: {out_path.absolute()}")
        return out_path
    except GithubException as e:
        logger.error(f"❌ GitHub Error: {e.data.get('message', str(e))}")
    except Exception as e:
        logger.error(f"❌ Error: {e}")
    return None


def main() -> None:
    parser = argparse.ArgumentParser(description="Download a GitHub repository as ZIP archive")
    parser.add_argument("repo", help='Repository in format "username/repo"')
    parser.add_argument("--branch", "-b", default="main", help="Branch name (default: main)")
    parser.add_argument("--output", "-o", help="Output filename")
    args = parser.parse_args()
    if "/" not in args.repo:
        logger.error("❌ Error: Repository must be in format 'username/repo'")
        sys.exit(1)
    username, repo = args.repo.split("/", 1)
    result = download_repo_zip(username, repo, args.branch, args.output)
    if not result:
        sys.exit(1)


if __name__ == "__main__":
    raise SystemExit(main())
