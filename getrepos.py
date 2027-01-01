#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: List a GitHub user's public repositories ranked by stars and save them as JSON.

## Goal
Given a username argument, load GITHUB_TOKEN from ~/.env via python-dotenv, fetch all public repos through PyGithub (authenticated when a token exists), sort by stargazers_count descending, print name, stars, language and a truncated description, and write {username}.json (indent 4, ensure_ascii False) with name, stars, language, description and html_url; ends printing "Data successfully saved to {file}".

## Interface
- countdown(timeout: int) -> None: once per second writes a carriage return followed by "Timeout in {remaining:2d} seconds... " to stdout, then clears the line with 30 spaces and a carriage return.
- get_repos(username: str, token: str | None = None, timeout: int = 60) -> list: lazily imports github (Auth, Github, GithubException); starts countdown as a daemon thread; token → Github(auth=Auth.Token(token), timeout=timeout) else Github(timeout=timeout); returns list(user.get_repos()); empty → prints "No public repositories found for user '{username}'." and returns []. GithubException handling always ends in sys.exit(1): 404 user not found; 401 invalid or expired token mentioning the .env file; 403 distinguishes rate-limit from a forbidden message; otherwise "GitHub API Error: {status} - {message}". Any other exception → "Error: {e}", exit 1.
- main() -> None.

## CLI contract (manual argv)
Fewer than two argv entries → "Usage: script.py <username>", exit 1. Token present prints "Using authenticated access (rate limit: 5000 requests/hour)" else "No token found in .env, using unauthenticated access (rate limit: 60 requests/hour)". Per repo: "- {name}" then "  ⭐ {stars} | 🔤 {language or N/A} | {first 80 description chars or No description}".

## Constraints
 with the annotations future import; stdlib: json, os (getenv), pathlib, sys, threading, time. Third-party: PyGithub (the github package), python-dotenv (load_dotenv).
"""

from __future__ import annotations
import json
from os import getenv
from pathlib import Path
import sys
import threading
import time


def countdown(timeout: int) -> None:
    for remaining in range(timeout, 0, -1):
        sys.stdout.write(f"\rTimeout in {remaining:2d} seconds... ")
        sys.stdout.flush()
        time.sleep(1)
    sys.stdout.write("\r" + " " * 30 + "\r")
    sys.stdout.flush()


def get_repos(username: str, token: str | None = None, timeout: int = 60) -> list:
    from github import Auth, Github, GithubException

    countdown_thread = threading.Thread(target=countdown, args=(timeout,), daemon=True)
    countdown_thread.start()
    try:
        if token:
            auth = Auth.Token(token)
            g = Github(auth=auth, timeout=timeout)
        else:
            g = Github(timeout=timeout)
        user = g.get_user(username)
        repos = list(user.get_repos())
        if not repos:
            print(f"\nNo public repositories found for user '{username}'.")
            return []
        return repos
    except GithubException as e:
        if e.status == 404:
            print(f"\nError: User '{username}' not found.")
        elif e.status == 401:
            print("\nError: Invalid or expired token. Check your .env file.")
        elif e.status == 403:
            if "rate limit" in str(e).lower():
                print("\nError: API rate limit exceeded. Use a token for higher limits.")
            else:
                print(f"\nError: Access forbidden. {e.data.get('message', '')}")
        else:
            print(f"\nGitHub API Error: {e.status} - {e.data.get('message', 'Unknown error')}")
        sys.exit(1)
    except Exception as e:
        print(f"\nError: {e}")
        sys.exit(1)


def main() -> None:
    from dotenv import load_dotenv

    if len(sys.argv) < 2:
        print("Usage: script.py <username>")
        sys.exit(1)
    env_path = Path("~/.env").expanduser()
    load_dotenv(env_path)
    token = getenv("GITHUB_TOKEN")
    username = sys.argv[1]
    if token:
        print("Using authenticated access (rate limit: 5000 requests/hour)")
    else:
        print("No token found in .env, using unauthenticated access (rate limit: 60 requests/hour)")
    repos = get_repos(username, token=token, timeout=60)
    repos.sort(key=lambda r: r.stargazers_count, reverse=True)
    print(f"\nRepositories of '{username}' (sorted by stars):")
    for repo in repos:
        stars = repo.stargazers_count
        language = repo.language or "N/A"
        description = repo.description or "No description"
        print(f"- {repo.name}")
        print(f"  ⭐ {stars} | 🔤 {language} | {description[:80]}")
    json_data = [
        {
            "name": repo.name,
            "stars": repo.stargazers_count,
            "language": repo.language or "N/A",
            "description": repo.description or "No description",
            "url": repo.html_url,
        }
        for repo in repos
    ]
    json_filename = f"{username}.json"
    with Path(json_filename).open("w", encoding="utf-8") as f:
        json.dump(json_data, f, indent=4, ensure_ascii=False)
    print(f"\nData successfully saved to {json_filename}")


if __name__ == "__main__":
    raise SystemExit(main())
