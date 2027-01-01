#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement ghpy.py, a Termux script that fetches the most recently updated Python repositories from GitHub and saves a formatted list.

## Goal
Query the GitHub search API for Python-language repositories sorted by update date (50 per page), write a readable report to ghpy.txt in the current directory.

## Interface
- search_python_repos(): the only function; no parameters, no return value.
- "__main__" calls it directly; no CLI arguments are read.
- ; from __future__ import annotations; stdlib os and pathlib; third-party dotenv (load_dotenv) and requests.

## Behavior
- Load environment variables from Path.home() / ".env" via dotenv.load_dotenv; read GITHUB_TOKEN.
- GET https://api.github.com/search/repositories with headers Authorization "Bearer {token}" and params q "language:Python", sort "updated", order "desc", per_page 50. response.raise_for_status() propagates HTTP errors uncaught.
- Write ghpy.txt: the line "50 most active py repos", a line of forty equals signs, a blank line, then for each item in data["items"] (up to 50): the repo full_name, then "  URL: {html_url}", "  Updated: {updated_at}", "  Stars: {stargazers_count}", and a blank line after each repo.
- Print "Results saved to {output}" where output is the Path ghpy.txt.

## Constraints
GITHUB_TOKEN must be present in ~/.env for authenticated search. Network failures surface as request exceptions (unhandled). Output encoding is the platform default, as the file is opened without an explicit encoding.
"""

from __future__ import annotations
import os
from pathlib import Path


def search_python_repos():
    from dotenv import load_dotenv
    import requests

    load_dotenv(Path.home() / ".env")
    token = os.getenv("GITHUB_TOKEN")
    headers = {"Authorization": f"Bearer {token}"}
    params = {"q": "language:Python", "sort": "updated", "order": "desc", "per_page": 50}
    response = requests.get("https://api.github.com/search/repositories", headers=headers, params=params)
    response.raise_for_status()
    data = response.json()
    output = Path("ghpy.txt")
    with output.open("w") as f:
        f.write("50 most active py repos\n")
        f.write("=" * 40 + "\n\n")
        for repo in data["items"]:
            f.write(f"{repo['full_name']}\n")
            f.write(f"  URL: {repo['html_url']}\n")
            f.write(f"  Updated: {repo['updated_at']}\n")
            f.write(f"  Stars: {repo['stargazers_count']}\n\n")
    print(f"Results saved to {output}")


if __name__ == "__main__":
    search_python_repos()
