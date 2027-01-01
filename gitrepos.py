#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Fetch a GitHub user's public repositories and save a formatted summary report to a text file.

## Interface
- get_github_repos(username: str, output_file=None) -> None: requests imported inside. Always queries https://api.github.com/users/{username}/repos with a plain GET; output_file defaults to a per-user file (for example "{username}_repos.txt"). Never raises: RequestException prints "Error fetching data: {e}", JSON decode failure prints "Error parsing JSON response: {e}", anything else prints "An unexpected error occurred: {e}".
- Entry: if __name__ == "__main__": prompts input("Enter GitHub username: "), strips it, calls get_github_repos(username). No SystemExit wrapper.

## Behavior & Invariants
- raise_for_status() guards HTTP errors; an empty repo list prints "No repositories found for user: {username}" and writes nothing.
- Output file (utf-8): header "GitHub repositories for user: {username}", a line of 40 equals signs, a blank line, then per repository: "Repository: {name}", "Description: {description or No description}", "URL: {html_url}", "Stars: {stargazers_count} | Forks: {forks_count} | Language: {language or Not specified}", and a 40-dash separator line.
- On success prints "Successfully saved {len(repos)} repositories to {output_file}".
- Fields come straight from the GitHub API JSON objects.

## Constraints
Third-party: requests (requests.get, response.raise_for_status, response.json, requests.exceptions.RequestException). Stdlib: __future__ annotations, json (JSONDecodeError), pathlib. Requires network access. Termux shebang.

## Known Issues
Source built the URL only when output_file was None (NameError otherwise) and then called Path(None), so every run failed into the generic error handler; fixed behavior always constructs the URL and resolves output_file to the default filename above before writing.
"""

from __future__ import annotations
import json
from pathlib import Path


def get_github_repos(username: str, output_file=None) -> None:
    import requests

    url = f"https://api.github.com/users/{username}/repos"
    if output_file is None:
        output_file = f"{username}_repos.txt"
    try:
        response = requests.get(url)
        response.raise_for_status()
        repos = response.json()
        if not repos:
            print(f"No repositories found for user: {username}")
            return
        with Path(output_file).open("w", encoding="utf-8") as f:
            f.write(f"GitHub repositories for user: {username}\n")
            f.write("=" * 40 + "\n\n")
            for repo in repos:
                name = repo["name"]
                description = repo["description"] or "No description"
                url = repo["html_url"]
                stars = repo["stargazers_count"]
                forks = repo["forks_count"]
                language = repo["language"] or "Not specified"
                f.write(f"Repository: {name}\n")
                f.write(f"Description: {description}\n")
                f.write(f"URL: {url}\n")
                f.write(f"Stars: {stars} | Forks: {forks} | Language: {language}\n")
                f.write("-" * 40 + "\n")
        print(f"Successfully saved {len(repos)} repositories to {output_file}")
    except requests.exceptions.RequestException as e:
        print(f"Error fetching data: {e}")
    except json.JSONDecodeError as e:
        print(f"Error parsing JSON response: {e}")
    except Exception as e:
        print(f"An unexpected error occurred: {e}")


if __name__ == "__main__":
    username = input("Enter GitHub username: ").strip()
    get_github_repos(username)
