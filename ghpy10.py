#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Query GitHub for Python repositories created in the last 10 days, sorted by stars, and save the top results to ghpy10.txt.

## Interface
def search_github_repos() -> None. Entry: called directly under the main guard. Third-party: dotenv.load_dotenv (loads an env-style file into the environment) and requests (HTTP with params, raise_for_status, json()), both imported inside the function.

## Behavior
- Load the env file at ~/.env and read GITHUB_TOKEN from the environment; a missing token raises ValueError("GITHUB_TOKEN not found in {env path}").
- Query the GitHub search/repositories API for "language:Python created:>{date 10 days before now as YYYY-MM-DD}", sorted by stars descending, 50 per page, with the v3 Accept header and a token Authorization header; raise_for_status propagates HTTP errors. Only the first page is fetched (no pagination).
- Write ghpy10.txt in the current directory, one line per result item: "{full_name} - {stargazers_count} stars".
- Print a check-mark line "Saved {n} repos to ghpy10.txt".

## Constraints
; from __future__ import annotations; stdlib datetime, os, pathlib; third-party python-dotenv and requests only, imported inside the function so the module imports cleanly without them.
"""

from __future__ import annotations
from datetime import datetime, timedelta
import os
from pathlib import Path


def search_github_repos() -> None:
    from dotenv import load_dotenv
    import requests

    env_path = Path.home() / ".env"
    load_dotenv(env_path)
    token = os.getenv("GITHUB_TOKEN")
    if not token:
        raise ValueError(f"GITHUB_TOKEN not found in {env_path}")
    date_10_days_ago = (datetime.now() - timedelta(days=10)).strftime("%Y-%m-%d")
    query = f"language:Python created:>{date_10_days_ago}"
    headers = {"Accept": "application/vnd.github.v3+json", "Authorization": f"token {token}"}
    params = {"q": query, "sort": "stars", "order": "desc", "per_page": 50}
    response = requests.get("https://api.github.com/search/repositories", headers=headers, params=params)
    response.raise_for_status()
    data = response.json()
    output_file = Path("ghpy10.txt")
    with output_file.open("w") as f:
        for repo in data["items"]:
            f.write(f"{repo['full_name']} - {repo['stargazers_count']} stars\n")
    print(f"✓ Saved {len(data['items'])} repos to ghpy10.txt")


if __name__ == "__main__":
    search_github_repos()
