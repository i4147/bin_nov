#!/data/data/com.termux/files/usr/bin/env python
"""
Retrieve public GitHub repositories for a user via the GitHub REST API.

Usage:
    python github_repos.py <github_username>

Results (repository names, one per line) are written to '<username>.txt'
in the current working directory.

Environment:
    GITHUB_TOKEN (optional) - a personal access token, can be set in a .env file
"""

from __future__ import annotations

import sys
from pathlib import Path

from github import GithubException

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

DEFAULT_TIMEOUT: int = 60


# ---------------------------------------------------------------------------
# Countdown thread
# ---------------------------------------------------------------------------


def countdown(timeout: int) -> None:
    """Print a live countdown line while a request is in progress."""
    import time

    for remaining in range(timeout, 0, -1):
        sys.stdout.write(f"\rTimeout in {remaining} seconds...")
        sys.stdout.flush()
        time.sleep(1)

    # Clear the line: 30 spaces then carriage return, then flush.
    sys.stdout.write("\r" + " " * 30 + "\r")
    sys.stdout.flush()


# ---------------------------------------------------------------------------
# Repository retrieval
# ---------------------------------------------------------------------------


def get_repos(
    username: str,
    token: str | None = None,
    timeout: int = DEFAULT_TIMEOUT,
) -> list:
    """Return the public repositories of *username* (or an empty list)."""
    import threading
    from github import Auth, Github

    # Start the countdown as a daemon thread so it dies with the process.
    counter = threading.Thread(target=countdown, args=(timeout,), daemon=True)
    counter.start()

    try:
        # Build the client, authenticated or anonymous.
        if token:
            auth = Auth.Token(token)
            client = Github(auth=auth, timeout=timeout)
        else:
            client = Github(timeout=timeout)

        user = client.get_user(username)
        repos = list(user.get_repos())

        if not repos:
            print(f"\nNo public repositories found for user '{username}'.")
            return []

        return repos

    except GithubException as e:
        _handle_github_exception(e, username)
        return []

    except Exception as e:  # network errors, timeouts, etc.
        print(f"\nUnexpected error while fetching repositories: {e}")
        return []

    finally:
        # Make sure the countdown line is cleared before any output follows.
        sys.stdout.write("\r" + " " * 30 + "\r")
        sys.stdout.flush()


def _handle_github_exception(e: GithubException, username: str) -> None:
    """Print a clear, user-facing message for a GithubException."""
    status = e.status
    message = str(e)

    if status == 404:
        print(f"\nError: User '{username}' not found.")
    elif status == 401:
        print("\nError: Invalid or expired token. Check your .env file.")
    elif status == 403:
        if "rate limit" in message.lower():
            print(
                "\nError: GitHub API rate limit exceeded. Please wait a while, or add a GITHUB_TOKEN to your .env file."
            )
        else:
            print("\nError: Access forbidden (403). You may not have permission to access this resource.")
    else:
        print(f"\nError: GitHub API returned status {status}: {message}")


# ---------------------------------------------------------------------------
# File output
# ---------------------------------------------------------------------------


def write_repo_names_to_file(username: str, repos: list) -> Path:
    """Write one repository name per line to '<username>.txt' in the CWD."""
    output_path = Path.cwd() / f"{username}.txt"
    content = "\n".join(repo.name for repo in repos) + "\n"
    output_path.write_text(content, encoding="utf-8")
    return output_path


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------


def main() -> int:
    from os import getenv
    from dotenv import load_dotenv

    load_dotenv()

    args = sys.argv[1:]

    if not args:
        print("Usage: python github_repos.py <github_username>")
        return 1

    username = args[0]
    token = getenv("GITHUB_TOKEN")

    try:
        repos = get_repos(username, token=token, timeout=DEFAULT_TIMEOUT)
        if not repos:
            return 1

        output_path = write_repo_names_to_file(username, repos)
        print(f"\nResults written to: {output_path}")
        return 0

    except KeyboardInterrupt:
        print("\nInterrupted by user. Exiting.")
        return 130
    except OSError as e:
        print(f"\nError writing output file: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
