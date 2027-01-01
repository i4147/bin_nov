#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement get_trending_py_repos.py, a scraper that fetches GitHub's trending Python repositories for daily, weekly, and monthly windows and saves per-timeframe CSV and JSON snapshots.

## Interface
Shebang `#!/data/data/com.termux/files/usr/bin/env python`, `from __future__ import annotations`; stdlib csv, dataclasses (asdict, dataclass), json, pathlib. Third-party bs4 (BeautifulSoup) and requests are imported locally inside the fetch function.

Constants: `BASE_URL` = "https://github.com/trending/python"; `TIMEFRAMES` = ["daily", "weekly", "monthly"]; `OUTPUT_DIR` = Path("trending_repos").

Dataclass `Repo` with string fields in order: name, url, description, stars, language, timeframe.

Functions:
- `fetch_trending(timeframe: str) -> list[Repo]` — GET `<BASE_URL>?since=<timeframe>` with timeout 10 and raise_for_status; parse with BeautifulSoup html.parser selecting article.Box-row entries. Per article: name from the h2 text stripped of newlines and spaces; url = https://github.com plus the h2 anchor href; description from the first p tag or empty; language from the span with itemprop programmingLanguage or empty; stars from the anchor whose href ends with stargazers or the string 0.
- `save_csv(repos: list[Repo], path: Path) -> None` — DictWriter with fieldnames taken from the Repo annotations order, header plus one asdict row per repo, opened with newline disabled and UTF-8.
- `save_json(repos: list[Repo], path: Path) -> None` — write json.dumps of the asdict list with indent 2, UTF-8.
- `main() -> None` — create OUTPUT_DIR with exist_ok; for each timeframe fetch and extend a running list, saving python_trending_<timeframe>.csv and .json; finally print `Saved <N> repos to <resolved OUTPUT_DIR>`.

## Behavior
Entry: under main guard `raise SystemExit(main())`.
"""

from __future__ import annotations
import csv
from dataclasses import asdict, dataclass
import json
from pathlib import Path


BASE_URL = "https://github.com/trending/python"
TIMEFRAMES = ["daily", "weekly", "monthly"]
OUTPUT_DIR = Path("trending_repos")


@dataclass
class Repo:
    name: str
    url: str
    description: str
    stars: str
    language: str
    timeframe: str


def fetch_trending(timeframe: str) -> list[Repo]:
    from bs4 import BeautifulSoup
    import requests

    url = f"{BASE_URL}?since={timeframe}"
    response = requests.get(url, timeout=10)
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")
    repos = []
    for article in soup.select("article.Box-row"):
        name = article.h2.text.strip().replace("\n", "").replace(" ", "")
        repo_url = "https://github.com" + article.h2.a["href"]
        description_tag = article.find("p")
        description = description_tag.text.strip() if description_tag else ""
        language_tag = article.find("span", itemprop="programmingLanguage")
        language = language_tag.text.strip() if language_tag else ""
        stars_tag = article.select_one("a[href$='stargazers']")
        stars = stars_tag.text.strip() if stars_tag else "0"
        repos.append(
            Repo(name=name, url=repo_url, description=description, stars=stars, language=language, timeframe=timeframe)
        )
    return repos


def save_csv(repos: list[Repo], path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=Repo.__annotations__.keys())
        writer.writeheader()
        for repo in repos:
            writer.writerow(asdict(repo))


def save_json(repos: list[Repo], path: Path) -> None:
    path.write_text(json.dumps([asdict(r) for r in repos], indent=2), encoding="utf-8")


def main() -> None:
    OUTPUT_DIR.mkdir(exist_ok=True)
    all_repos: list[Repo] = []
    for timeframe in TIMEFRAMES:
        repos = fetch_trending(timeframe)
        all_repos.extend(repos)
        save_csv(repos, OUTPUT_DIR / f"python_trending_{timeframe}.csv")
        save_json(repos, OUTPUT_DIR / f"python_trending_{timeframe}.json")
    print(f"Saved {len(all_repos)} repos to {OUTPUT_DIR.resolve()}")


if __name__ == "__main__":
    raise SystemExit(main())
