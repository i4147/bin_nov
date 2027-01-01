#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a GitHub query CLI with subcommands to list a user's repositories, search repositories, scrape github.com/trending, harvest newly created Python users with their repos, and report a repository's size, writing results to stdout or txt/json/csv files.

## Goal
A Termux helper for GitHub data pulls: REST API at api.github.com with optional token auth, plus a trending-page scrape via requests and BeautifulSoup. Results print to stdout in compact form or save to a file as txt, json or csv with per-subcommand defaults. Built for shell pipelines.

## Interface
- Constant API = "https://api.github.com".
- dataclass Repo (slots): name, full_name, url, description="", stars=0, forks=0, language="", created_at="", updated_at="".
- load_token() -> str or None: the GITHUB_TOKEN environment variable, else the GITHUB_TOKEN= line of the user's .env file (value stripped of surrounding quotes).
- get_json(url, params=None) -> parsed JSON: appends urlencode(params); Accept header vnd.github+json; Authorization Bearer token when available; requests GET with timeout 30 and raise_for_status; falls back to urllib.request with a github-query-tool User-Agent when requests cannot be imported.
- get_textpage(url) -> str: requests GET timeout 30 with the tool User-Agent; same urllib fallback; returns the decoded text.
- to_repo(raw: dict) -> Repo extracting name, full_name, html_url, description, stargazers_count, forks_count, language, created_at, updated_at with type-guarded defaults.
- save_repos(repos, output: Path or None, fmt: str): stdout mode prints full name, a star glyph with the star count and the url, plus an indented description when present; file mode creates parent directories and writes json via atomic_write (indent 2, non-ascii preserved, trailing newline), csv via DictWriter using the Repo field names (header ["name"] when the list is empty), or txt blocks containing full name, URL, Updated and Stars; always prints a saved-count line naming the output.
- Handlers: cmd_user_repos, cmd_search, cmd_trending, cmd_trending_users, parse_repo_spec(spec) -> (user, repo), cmd_repo_size, add_output(child), build_parser(), main(argv) -> int.
- Parser: required subparsers with dest command; each subcommand sets defaults handler to its cmd function; main calls args.handler(args) and returns its int; OSError prints an Error line to stderr and returns 1.
- Shared output flags via add_output: -o/--output type Path default None; -f/--format choices txt, json, csv, default txt.
- Subcommands: user-repos takes username and -p/--python-only plus output flags; search takes -q/--query (default None), -P/--preset choices active, new (default active), -d/--days int default 10, -s/--sort choices stars, updated, forks (default updated), -e/--per-page int default 50, plus output flags; trending takes -l/--language default python and -t/--timeframe choices daily, weekly, monthly (default daily), plus output flags; trending-users takes -D/--days int default 7, -L/--limit int default 10 and -o/--output type Path default trending_github_python_users.json; repo-size takes the positional repo (user/repo or a full github.com URL).

## Behavior & Invariants
- user-repos: paginate /users/NAME/repos with per_page 100 and sort updated until a page is short or a non-list/empty response arrives; with -p keep only language Python.
- search: -q wins and uses the -s sort; preset new builds a query of language Python plus created after UTC now minus days and sorts by stars; preset active uses language Python sorted by updated. Query goes to /search/repositories with order desc and the per-page size; items map through to_repo. Default output filename when there is no -q and no -o: ghpy.txt for active, ghpy10.txt for new; with -q the default is stdout.
- trending: fetch the trending page for the language and timeframe; parse article rows selecting the h2 link href as full_name (edge slashes stripped) and the paragraph text as description; default output path trending_repos/TIMEFRAME.FORMAT. When beautifulsoup4 is missing, print an install hint to stderr and return 1.
- trending-users: search users created after UTC now minus days, sorted by followers, per_page equal to the limit; per user fetch the profile and their updated-sorted repos filtered to Python; print a per-user summary line with login, name, follower count and python repo count; write a JSON payload with a UTC timestamp key and the users list via atomic_write.
- parse_repo_spec: accept user/repo or github.com URLs (http and https prefixes, trailing slashes and a .git suffix stripped); anything without exactly two non-empty segments exits with a descriptive message.
- repo-size: fetch the repo endpoint; a non-dict response prints an error and returns 1; print the size as KiB with thousands separators plus MiB and GiB, then a line with stars, forks, language and default branch.
- Handlers return 0 on success and 1 on handled failures.

## Constraints
- Shebang `#!/data/data/com.termux/files/usr/bin/env python`; `from __future__ import annotations`.
- Stdlib: argparse, collections.abc, csv, dataclasses, datetime, json, os, pathlib, sys, typing, urllib.parse, urllib.request.
- External: dh.atomic_write (text mode with encoding, parent-directory creation) used for json and txt outputs; requests and bs4 (BeautifulSoup with html.parser, select and select_one) imported lazily inside functions.
- Keep pagination by full-page detection and the type-guarded JSON field extraction.

## Known Issues
- The urllib fallbacks are gated on ImportError, so they trigger only when requests is not installed, never on transport errors; requests-level failures propagate. Intended behavior: use requests when available and fall back to urllib only when the module is missing, letting request errors surface as handler failures.
- main catches only OSError, so a requests-level network error escapes as a traceback. Intended behavior: handlers convert request failures to a nonzero exit status.
- In cmd_trending the bs4 import sits outside a try block whose body is empty, so a missing bs4 raises instead of returning 1 with the install hint. Intended behavior: guard the import and return 1 with the hint.
"""

from __future__ import annotations
import argparse
from collections.abc import Sequence
import csv
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sys
from typing import TYPE_CHECKING
import urllib.parse
import urllib.request

from dh import atomic_write


API: str = "https://api.github.com"


@dataclass(slots=True)
class Repo:
    name: str
    full_name: str
    url: str
    description: str = ""
    stars: int = 0
    forks: int = 0
    language: str = ""
    created_at: str = ""
    updated_at: str = ""


def load_token() -> str | None:

    token: str | None = os.environ.get("GITHUB_TOKEN")
    if token:
        return token
    env_path: Path = Path.home() / ".env"
    if env_path.is_file():
        for line in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
            key, sep, value = line.partition("=")
            if sep and key.strip() == "GITHUB_TOKEN":
                return value.strip().strip('"').strip("'")
    return None


def get_json(url: str, params: dict[str, object] | None = None) -> object:

    import requests

    full_url: str = url
    if params:
        full_url = url + "?" + urllib.parse.urlencode(params)
    token: str | None = load_token()
    try:
        headers: dict[str, str] = {"Accept": "application/vnd.github+json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        response = requests.get(full_url, headers=headers, timeout=30)
        response.raise_for_status()
        return response.json()
    except ImportError:
        request = urllib.request.Request(full_url)
        request.add_header("Accept", "application/vnd.github+json")
        request.add_header("User-Agent", "github-query-tool")
        if token:
            request.add_header("Authorization", f"Bearer {token}")
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read().decode())


def get_textpage(url: str) -> str:

    import requests

    try:
        response = requests.get(url, timeout=30, headers={"User-Agent": "github-query-tool"})
        response.raise_for_status()
        return response.text
    except ImportError:
        request = urllib.request.Request(url, headers={"User-Agent": "github-query-tool"})
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.read().decode("utf-8", errors="replace")


def to_repo(raw: dict[str, object]) -> Repo:

    def text(key: str) -> str:
        value: object = raw.get(key)
        return value if isinstance(value, str) else ""

    stars: object = raw.get("stargazers_count")
    forks: object = raw.get("forks_count")
    return Repo(
        name=text("name"),
        full_name=text("full_name"),
        url=text("html_url"),
        description=text("description"),
        stars=stars if isinstance(stars, int) else 0,
        forks=forks if isinstance(forks, int) else 0,
        language=text("language"),
        created_at=text("created_at"),
        updated_at=text("updated_at"),
    )


def save_repos(repos: list[Repo], output: Path | None, fmt: str) -> None:

    if output is None:
        for repo in repos:
            print(f"{repo.full_name}  ★{repo.stars}  {repo.url}")
            if repo.description:
                print(f"    {repo.description}")
        return
    output.parent.mkdir(parents=True, exist_ok=True)
    if fmt == "json" or output.suffix == ".json":
        atomic_write(output, json.dumps([asdict(r) for r in repos], indent=2, ensure_ascii=False) + "\n")
    elif fmt == "csv" or output.suffix == ".csv":
        with output.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(asdict(repos[0]).keys()) if repos else ["name"])
            writer.writeheader()
            for repo in repos:
                writer.writerow(asdict(repo))
    else:
        lines: list[str] = []
        for repo in repos:
            lines.append(f"{repo.full_name}\n  URL: {repo.url}\n  Updated: {repo.updated_at}\n  Stars: {repo.stars}\n")
        atomic_write(output, "\n".join(lines), encoding="utf-8")
    print(f"Saved {len(repos)} repo(s) to {output}")


def cmd_user_repos(args: argparse.Namespace) -> int:
    repos: list[Repo] = []
    page: int = 1
    while True:
        batch: object = get_json(
            f"{API}/users/{args.username}/repos", {"page": page, "per_page": 100, "sort": "updated"}
        )
        if not isinstance(batch, list) or not batch:
            break
        for raw in batch:
            if isinstance(raw, dict):
                repo = to_repo(raw)
                if not args.python_only or repo.language == "Python":
                    repos.append(repo)
        if len(batch) < 100:
            break
        page += 1
    save_repos(repos, args.output, args.format)
    return 0


def cmd_search(args: argparse.Namespace) -> int:

    if args.query:
        query: str = args.query
        sort: str = args.sort
    elif args.preset == "new":
        since: str = (datetime.now(timezone.utc) - timedelta(days=args.days)).strftime("%Y-%m-%d")
        query = f"language:Python created:>{since}"
        sort = "stars"
    else:
        query = "language:Python"
        sort = "updated"
    data: object = get_json(
        f"{API}/search/repositories", {"q": query, "sort": sort, "order": "desc", "per_page": args.per_page}
    )
    items: object = data.get("items") if isinstance(data, dict) else []
    repos: list[Repo] = [to_repo(raw) for raw in items if isinstance(raw, dict)] if isinstance(items, list) else []
    save_repos(
        repos,
        (
            args.output or Path("ghpy.txt" if args.preset == "active" else "ghpy10.txt")
            if args.query is None and args.preset
            else args.output
        ),
        args.format,
    )
    return 0


def cmd_trending(args: argparse.Namespace) -> int:

    from bs4 import BeautifulSoup

    try:
        pass
    except ImportError:
        print("Error: trending needs beautifulsoup4 (pip install beautifulsoup4 requests).", file=sys.stderr)
        return 1
    url: str = f"https://github.com/trending/{args.language}?since={args.timeframe}"
    soup = BeautifulSoup(get_textpage(url), "html.parser")
    repos: list[Repo] = []
    for article in soup.select("article.Box-row"):
        link = article.select_one("h2 a")
        if link is None:
            continue
        href: str = str(link.get("href", "")).strip("/")
        desc: str = article.p.get_text(strip=True) if article.p else ""
        repos.append(
            Repo(
                name=href.rsplit("/", maxsplit=1)[-1],
                full_name=href,
                url=f"https://github.com/{href}",
                description=desc,
            )
        )
    out: Path | None = args.output or Path("trending_repos") / f"{args.timeframe}.{args.format}"
    save_repos(repos, out, args.format)
    return 0


def cmd_trending_users(args: argparse.Namespace) -> int:

    since: str = (datetime.now(timezone.utc) - timedelta(days=args.days)).strftime("%Y-%m-%d")
    data: object = get_json(
        f"{API}/search/users",
        {"q": f"language:python created:>{since}", "sort": "followers", "order": "desc", "per_page": args.limit},
    )
    items: object = data.get("items") if isinstance(data, dict) else []
    users: list[dict[str, object]] = []
    if isinstance(items, list):
        for raw in items:
            if not isinstance(raw, dict):
                continue
            detail: object = get_json(str(raw.get("url", "")))
            if not isinstance(detail, dict):
                continue
            login: str = str(detail.get("login", ""))
            repos_raw: object = get_json(f"{API}/users/{login}/repos", {"per_page": 100, "sort": "updated"})
            repos: list[dict[str, object]] = (
                [asdict(to_repo(r)) for r in repos_raw if isinstance(r, dict) and r.get("language") == "Python"]
                if isinstance(repos_raw, list)
                else []
            )
            users.append({
                "username": login,
                "name": detail.get("name", ""),
                "followers": detail.get("followers", 0),
                "repositories": repos,
            })
            print(
                f"{login} ({detail.get('name', '')}) followers={detail.get('followers', 0)} python-repos={len(repos)}"
            )
    payload: dict[str, object] = {"timestamp": datetime.now(timezone.utc).isoformat(), "trending_users": users}
    atomic_write(args.output, json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Saved {args.output}")
    return 0


def parse_repo_spec(spec: str) -> tuple[str, str]:
    cleaned: str = spec.strip().removeprefix("https://github.com/").removeprefix("http://github.com/")
    cleaned = cleaned.rstrip("/").removesuffix(".git")
    parts: list[str] = cleaned.split("/")
    if len(parts) != 2 or not all(parts):
        msg = f"Error: expected user/repo or a github.com URL, got {spec!r}"
        raise SystemExit(msg)
    return parts[0], parts[1]


def cmd_repo_size(args: argparse.Namespace) -> int:

    user, repo = parse_repo_spec(args.repo)
    data: object = get_json(f"{API}/repos/{user}/{repo}")
    if not isinstance(data, dict):
        print("Error: unexpected API response.", file=sys.stderr)
        return 1
    size_kb: object = data.get("size")
    kib: int = size_kb if isinstance(size_kb, int) else 0
    print(f"{user}/{repo}: {kib:,} KiB ({kib / 1024:.2f} MiB, {kib / 1024 / 1024:.3f} GiB)")
    print(
        f"  stars={data.get('stargazers_count')} forks={data.get('forks_count')} "
        f"language={data.get('language')} default_branch={data.get('default_branch')}"
    )
    return 0


def add_output(child: argparse.ArgumentParser) -> None:

    child.add_argument("-o", "--output", type=Path, default=None, help="Output file (default: print)")
    child.add_argument("-f", "--format", choices=("txt", "json", "csv"), default="txt")


def build_parser() -> argparse.ArgumentParser:

    parser = argparse.ArgumentParser(description="GitHub repository/user queries.")
    sub = parser.add_subparsers(dest="command", required=True)
    ur = sub.add_parser("user-repos", help="List a user's repos")
    ur.add_argument("username")
    ur.add_argument("-p", "--python-only", action="store_true")
    add_output(ur)
    ur.set_defaults(handler=cmd_user_repos)
    se = sub.add_parser("search", help="Search repositories")
    se.add_argument("-q", "--query", default=None, help="Raw GitHub search query")
    se.add_argument(
        "-P",
        "--preset",
        choices=("active", "new"),
        default="active",
        help="active: latest updated Python (ghpy); new: created recently (ghpy10)",
    )
    se.add_argument("-d", "--days", type=int, default=10, help="Window for --preset new (default: 10)")
    se.add_argument("-s", "--sort", choices=("stars", "updated", "forks"), default="updated")
    se.add_argument("-e", "--per-page", type=int, default=50)
    add_output(se)
    se.set_defaults(handler=cmd_search)
    tr = sub.add_parser("trending", help="github.com/trending scrape")
    tr.add_argument("-l", "--language", default="python")
    tr.add_argument("-t", "--timeframe", choices=("daily", "weekly", "monthly"), default="daily")
    add_output(tr)
    tr.set_defaults(handler=cmd_trending)
    tu = sub.add_parser("trending-users", help="New users by followers + their Python repos")
    tu.add_argument("-D", "--days", type=int, default=7)
    tu.add_argument("-L", "--limit", type=int, default=10)
    tu.add_argument("-o", "--output", type=Path, default=Path("trending_github_python_users.json"))
    tu.set_defaults(handler=cmd_trending_users)
    rs = sub.add_parser("repo-size", help="Size of one repository")
    rs.add_argument("repo", help="user/repo or https://github.com/user/repo")
    rs.set_defaults(handler=cmd_repo_size)
    return parser


def main(argv: Sequence[str] | None = None) -> int:

    args: argparse.Namespace = build_parser().parse_args(argv)
    try:
        return int(args.handler(args))
    except OSError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
