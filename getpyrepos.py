#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a GitHub survey tool that, given a username, collects that user's Python repositories into a JSON file, and with no argument fetches the currently trending Python-focused GitHub users and summarizes them.

## Goal

Two modes driven by command-line arguments (no argparse, plain sys.argv):
1. With a username argument: page through the GitHub REST API for the user's repositories, keep those whose primary language is Python, and save them to "{username}_python_repos.json".
2. Without arguments: query the GitHub user search API for accounts created in the last 7 days that use Python, sorted by followers (top 10), fetch each user's full profile plus their Python repositories, and save everything to "trending_github_python_users.json" with a timestamp, printing a short per-user summary.
Termux/Android CLI script; unauthenticated GitHub API access (subject to rate limits).

## Interface

- get_user_repos(username: str) -> list[dict]: GET https://api.github.com/users/{username}/repos with params page (starting at 1), per_page=100, sort="updated". raise_for_status on each response; an empty page ends pagination; a short page (fewer than 100 items) also ends it. For each repository with repo.get("language") == "Python" append a dict with keys: name, full_name, description (default "" when absent), url (from html_url), stars (stargazers_count), forks (forks_count), language, created_at, updated_at, private. Any requests.exceptions.RequestException prints "Error fetching repos for {username}: {e}" to stderr and stops pagination, returning the repositories collected so far.
- get_top_trending_users() -> list[dict]: compute the date one week ago formatted as YYYY-MM-DD; GET https://api.github.com/search/users with q "language:python created:>{week_ago}", sort="followers", order="desc", per_page=10. For each item in the response's "items", GET the item's "url" (the full user endpoint), raise_for_status, and build a dict with keys: username (login), name (default "" when absent), followers, repos_url, html_url, repositories (result of get_user_repos(login)). Any RequestException in the whole flow prints "Error fetching trending users: {e}" to stderr and returns an empty list.
- save_to_json(data: any, filename: str = "github_repos.json") -> None: write JSON with indent=2 and ensure_ascii=False, then print "Data saved to {filename}".
- main(): argument mode prints "Fetching Python repositories for user: {username}"; on non-empty results writes a JSON object {"username": username, "total_python_repos": count, "repositories": [...]} to "{username}_python_repos.json" and prints "Found {n} Python repositories"; otherwise prints "No Python repositories found for user {username}". No-argument mode prints "No username provided. Fetching top trending GitHub users with Python repos..."; on non-empty results writes {"timestamp": now in isoformat, "trending_users": [...]} to "trending_github_python_users.json", prints "Found {n} trending users", and per user prints three lines: a marked line "{username} ({name})", "   Followers: {n}", "   Python repos: {n}"; otherwise prints "No trending users found". Entry point: raise SystemExit(main()) under the main guard (main returns None, so exit status is always 0).

## Behavior & Invariants

- Pagination must continue until an empty or short page; partial results are kept on network errors rather than discarded.
- Network errors go to stderr; all other chatter goes to stdout; the process never raises out of main for request failures.
- JSON output is human-readable (indented) and preserves unicode.

## Constraints

- Shebang: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations.
- Stdlib: datetime (datetime, timedelta), json, sys. Third-party: requests, imported lazily inside the functions that use it (requests.get(url, params=dict) returning an object with raise_for_status() and .json(); requests.exceptions.RequestException as the catch-all error class).
- No authentication headers, no retries: exactly the calls described.
"""

from __future__ import annotations
from datetime import datetime, timedelta
import json
import sys


def get_user_repos(username: str) -> list[dict]:
    import requests

    repos = []
    page = 1
    while True:
        url = f"https://api.github.com/users/{username}/repos"
        params = {"page": page, "per_page": 100, "sort": "updated"}
        try:
            response = requests.get(url, params=params)
            response.raise_for_status()
            page_repos = response.json()
            if not page_repos:
                break
            for repo in page_repos:
                if repo.get("language") == "Python":
                    repos.append({
                        "name": repo["name"],
                        "full_name": repo["full_name"],
                        "description": repo.get("description", ""),
                        "url": repo["html_url"],
                        "stars": repo["stargazers_count"],
                        "forks": repo["forks_count"],
                        "language": repo["language"],
                        "created_at": repo["created_at"],
                        "updated_at": repo["updated_at"],
                        "private": repo["private"],
                    })
            if len(page_repos) < 100:
                break
            page += 1
        except requests.exceptions.RequestException as e:
            print(f"Error fetching repos for {username}: {e}", file=sys.stderr)
            break
    return repos


def get_top_trending_users() -> list[dict]:
    import requests

    week_ago = (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d")
    url = "https://api.github.com/search/users"
    params = {"q": f"language:python created:>{week_ago}", "sort": "followers", "order": "desc", "per_page": 10}
    try:
        response = requests.get(url, params=params)
        response.raise_for_status()
        data = response.json()
        trending_users = []
        for user in data.get("items", []):
            user_url = user["url"]
            user_response = requests.get(user_url)
            user_response.raise_for_status()
            user_data = user_response.json()
            trending_users.append({
                "username": user_data["login"],
                "name": user_data.get("name", ""),
                "followers": user_data["followers"],
                "repos_url": user_data["repos_url"],
                "html_url": user_data["html_url"],
                "repositories": get_user_repos(user_data["login"]),
            })
        return trending_users
    except requests.exceptions.RequestException as e:
        print(f"Error fetching trending users: {e}", file=sys.stderr)
        return []


def save_to_json(data: any, filename: str = "github_repos.json") -> None:
    with open(filename, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    print(f"Data saved to {filename}")


def main():
    if len(sys.argv) > 1:
        username = sys.argv[1]
        print(f"Fetching Python repositories for user: {username}")
        repos = get_user_repos(username)
        if repos:
            output = {"username": username, "total_python_repos": len(repos), "repositories": repos}
            filename = f"{username}_python_repos.json"
            save_to_json(output, filename)
            print(f"Found {len(repos)} Python repositories")
        else:
            print(f"No Python repositories found for user {username}")
    else:
        print("No username provided. Fetching top trending GitHub users with Python repos...")
        trending_data = get_top_trending_users()
        if trending_data:
            output = {"timestamp": datetime.now().isoformat(), "trending_users": trending_data}
            save_to_json(output, "trending_github_python_users.json")
            print(f"Found {len(trending_data)} trending users")
            for user in trending_data:
                print(f"\n👤 {user['username']} ({user['name']})")
                print(f"   Followers: {user['followers']}")
                print(f"   Python repos: {len(user['repositories'])}")
        else:
            print("No trending users found")


if __name__ == "__main__":
    raise SystemExit(main())
