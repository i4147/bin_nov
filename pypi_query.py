#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a PyPI query CLI that fetches the newest-release and newest-project RSS feeds, substring-searches the simple index, shows one package's metadata, and reports pypistats.org download statistics.

## Goal
Termux/Android console tool (python pypi_query.py), four HTTPS subcommands: latest (RSS of new releases or brand-new projects), search (substring over all project names via the simple index JSON), info (one package's JSON metadata), stats (pypistats.org downloads per Python version and OS). Files written only when an output or format is requested. HTTP prefers requests when installed, else urllib.request.

## Interface
argparse with global -t/--timeout float default 30.0 (seconds); subparsers dest command required, each setting handler; main returns int(handler(args)).
latest: -F/--feed choices packages,updates default updates (updates = new releases, packages = new projects); -n/--limit/--num-packages int default None dest limit; -f/--format choices json,csv,txt default None; -o/--output type Path default None.
search: positional query; -l/--limit int default None; -j/--json store_true.
info: positional package; -u/--full store_true (dump full info dict).
stats: positional package; -p/--period choices day,week,month default month.
Constants: FEEDS maps updates to https://pypi.org/rss/updates.xml, packages to https://pypi.org/rss/packages.xml; SIMPLE_INDEX = https://pypi.org/simple/.
Dataclasses (slots): FeedPackage fields package_name, version, title, link, description, pub_date, all str. SearchHit fields name, url with __str__ returning name, newline, two spaces, url.
Functions: fetch(url: str, timeout: float, as_json: bool = False) -> object; parse_feed(xml_text: str) -> list[FeedPackage]; cmd_latest/cmd_search/cmd_info/cmd_stats(args: argparse.Namespace) -> int; stats_data(package: str, kind: str, period: str, timeout: float) -> dict[str, float]; version_key(item: tuple[str, float]) -> tuple[int, ...]; print_stats(title: str, stats: dict[str, float], by_version: bool) -> float; build_parser() -> argparse.ArgumentParser; main(argv: Sequence[str] | None = None) -> int.

## Behavior and Invariants
fetch sends User-Agent pypi-query-tool plus, when as_json, Accept "application/vnd.pypi.simple.v1+json, application/json"; requests.get with raise_for_status then .json()/.text; on ImportError urllib.request instead, body decoded UTF-8 errors=replace (JSON via json.loads).
parse_feed walks RSS item elements; package_name is the title's first whitespace token ("Unknown" when empty), version the second token (empty when absent); link, description, pubDate default to "".
latest parses the feed, slices to limit when given. Screen mode (format and output unset): header "PyPI {feed} feed: {total} item(s), showing {shown} (fetched {UTC stamp %Y-%m-%d %H:%M:%S UTC})", then per item a blank line, "#i name version", indented link and pubDate, and the first 160 characters of any description. File mode: format defaults to json when only an output is given; output defaults to pypi_{feed}.{fmt} in CWD. json goes through dh.atomic_write as pretty JSON (indent 2, ensure_ascii False) with trailing newline; csv uses csv.DictWriter with fieldnames from the first record (fallback single column package_name when empty), file opened with newline translation disabled, UTF-8; txt writes one "name version - link (pubDate)" line per package via atomic_write. Prints "Saved {n} package(s) to {output} ({stamp})". Exit 0.
search fetches the simple index JSON, matches project names case-insensitively, builds hits with url https://pypi.org/project/{name}/, sorts by lowercased name, then applies the limit. No hits: stderr "No packages found for {query!r}", exit 1. JSON mode prints the asdict list (indent 2); else "Found {n} package(s):" plus each hit's string. Success also prints to stderr "(Exact metadata: use the `info` subcommand.)".
info fetches https://pypi.org/pypi/{package}/json, printing "name (version)", indented summary and package_url, then author, license, requires_python, home_page when truthy; --full pretty-prints the whole info dict. A non-dict info payload prints "Unexpected API response." to stderr, exit 1.
stats calls pypistats.org twice (kinds python_minor and system) at https://pypistats.org/api/packages/{package}/{kind}?period={period}, averaging per-day downloads per category (downloads over day-row counts). print_stats prints the title, "(no data)" when empty; rows sorted by version_key when by_version else by value descending; each row shows the category padded to the widest name, the count as {count:12,.1f} / day and a running cumulative percentage {share:5.1f} percent; returns the per-day total. The stats command ends with "Total downloads per month: {total times 30/7/1 for month/week/day:,.1f}". version_key maps dotted all-digit versions to integer tuples; anything else compares larger than every version, appearing first in the descending display.
Errors: main catches OSError (both HTTP stacks surface network and HTTP failures) and XML parse errors, printing "Error: {exc}" to stderr, exit 1.

## Constraints
Stdlib: argparse, collections, collections.abc, csv, dataclasses, datetime, json, pathlib, sys, typing, urllib.request, xml.etree.ElementTree. Third-party: requests (get with timeout/headers, raise_for_status, json/text) when importable; dh.atomic_write(path, text, encoding=...) writes atomically. Shebang and the annotations future import required. Keep fetch and parse_feed separate, HTTP imports inside fetch.
"""

from __future__ import annotations
import argparse
from collections import defaultdict
from collections.abc import Sequence
import csv
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from typing import TYPE_CHECKING

from dh import atomic_write


FEEDS: dict[str, str] = {"updates": "https://pypi.org/rss/updates.xml", "packages": "https://pypi.org/rss/packages.xml"}
SIMPLE_INDEX: str = "https://pypi.org/simple/"


@dataclass(slots=True)
class FeedPackage:
    """One RSS item."""

    package_name: str
    version: str
    title: str
    link: str
    description: str
    pub_date: str


@dataclass(slots=True)
class SearchHit:
    """One package-index search result."""

    name: str
    url: str

    def __str__(self) -> str:
        return f"{self.name}\n  {self.url}"


def fetch(url: str, timeout: float, as_json: bool = False) -> object:
    """Fetch *url* as text (or parsed JSON)."""

    import urllib.request
    import requests

    headers: dict[str, str] = {"User-Agent": "pypi-query-tool"}
    if as_json:
        headers["Accept"] = "application/vnd.pypi.simple.v1+json, application/json"
    try:
        response = requests.get(url, timeout=timeout, headers=headers)
        response.raise_for_status()
        return response.json() if as_json else response.text
    except ImportError:
        request = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body: bytes = response.read()
            return json.loads(body.decode()) if as_json else body.decode("utf-8", errors="replace")


def parse_feed(xml_text: str) -> list[FeedPackage]:
    """Parse a PyPI RSS feed into package records."""

    import xml.etree.ElementTree as ET

    root: ET.Element = ET.fromstring(xml_text)
    packages: list[FeedPackage] = []
    for item in root.findall(".//item"):
        title: str = item.findtext("title", "") or ""
        parts = str(title).split()
        packages.append(
            FeedPackage(
                package_name=parts[0] if parts else "Unknown",
                version=parts[1] if len(parts) > 1 else "",
                title=title,
                link=item.findtext("link", "") or "",
                description=item.findtext("description", "") or "",
                pub_date=item.findtext("pubDate", "") or "",
            )
        )
    return packages


def cmd_latest(args: argparse.Namespace) -> int:
    """Show/save the newest packages/releases from a PyPI RSS feed."""

    xml_text: object = fetch(FEEDS[args.feed], args.timeout)
    packages: list[FeedPackage] = parse_feed(str(xml_text))
    shown: list[FeedPackage] = packages[: args.limit] if args.limit else packages
    stamp: str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    if args.output is None and args.format is None:
        print(f"PyPI {args.feed} feed: {len(packages)} item(s), showing {len(shown)} (fetched {stamp})")
        for index, pkg in enumerate(shown, start=1):
            print(f"\n#{index} {pkg.package_name} {pkg.version}\n  {pkg.link}\n  {pkg.pub_date}")
            if pkg.description:
                print(f"  {pkg.description[:160]}")
        return 0
    fmt: str = args.format or "json"
    output: Path = args.output or Path(f"pypi_{args.feed}.{fmt}")
    if fmt == "json":
        atomic_write(output, json.dumps([asdict(p) for p in shown], indent=2, ensure_ascii=False) + "\n")
    elif fmt == "csv":
        with output.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(asdict(shown[0]).keys()) if shown else ["package_name"])
            writer.writeheader()
            for pkg in shown:
                writer.writerow(asdict(pkg))
    else:
        lines: list[str] = [f"{p.package_name} {p.version} - {p.link} ({p.pub_date})" for p in shown]
        atomic_write(output, "\n".join(lines) + "\n", encoding="utf-8")
    print(f"Saved {len(shown)} package(s) to {output} ({stamp})")
    return 0


def cmd_search(args: argparse.Namespace) -> int:
    """Substring search over every PyPI project name (simple index)."""

    data: object = fetch(SIMPLE_INDEX, args.timeout, as_json=True)
    projects: object = data.get("projects", []) if isinstance(data, dict) else []
    needle: str = args.query.lower()
    hits: list[SearchHit] = []
    if isinstance(projects, list):
        for entry in projects:
            name: object = entry.get("name") if isinstance(entry, dict) else None
            if isinstance(name, str) and needle in name.lower():
                hits.append(SearchHit(name=name, url=f"https://pypi.org/project/{name}/"))
    hits.sort(key=lambda hit: hit.name.lower())
    if args.limit:
        hits = hits[: args.limit]
    if not hits:
        print(f"No packages found for {args.query!r}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps([asdict(h) for h in hits], indent=2))
    else:
        print(f"Found {len(hits)} package(s):\n")
        for hit in hits:
            print(f"{hit}\n")
    print("(Exact metadata: use the `info` subcommand.)", file=sys.stderr)
    return 0


def cmd_info(args: argparse.Namespace) -> int:
    """Show PyPI JSON metadata for one exact package name."""

    data: object = fetch(f"https://pypi.org/pypi/{args.package}/json", args.timeout, as_json=True)
    info: object = data.get("info", {}) if isinstance(data, dict) else {}
    if not isinstance(info, dict):
        print("Unexpected API response.", file=sys.stderr)
        return 1
    print(f"{info.get('name')} ({info.get('version')})")
    print(f"  {info.get('summary')}")
    print(f"  {info.get('package_url')}")
    for key in ("author", "license", "requires_python", "home_page"):
        if info.get(key):
            print(f"  {key}: {info[key]}")
    if args.full:
        print(json.dumps(info, indent=2, ensure_ascii=False))
    return 0


def stats_data(package: str, kind: str, period: str, timeout: float) -> dict[str, float]:
    """Average daily downloads per category from pypistats.org."""

    url: str = f"https://pypistats.org/api/packages/{package}/{kind}?period={period}"
    data: object = fetch(url, timeout, as_json=True)
    rows: object = data.get("data", []) if isinstance(data, dict) else []
    counts: dict[str, int] = defaultdict(int)
    days: dict[str, int] = defaultdict(int)
    if isinstance(rows, list):
        for row in rows:
            if isinstance(row, dict):
                category: str = str(row.get("category", "?"))
                counts[category] += int(str(row.get("downloads", 0)))
                days[category] += 1
    return {cat: counts[cat] / days[cat] for cat in counts}


def version_key(item: tuple[str, float]) -> tuple[int, ...]:
    """Sort key: numeric python-minor versions, newest first-friendly."""
    version: str = item[0]
    return tuple(int(p) for p in version.split(".")) if version.replace(".", "").isdigit() else (2**32,)


def print_stats(title: str, stats: dict[str, float], by_version: bool) -> float:
    """Print one stats table; return the total per-day downloads."""
    print(title)
    if not stats:
        print("  (no data)")
        return 0.0
    total: float = sum(stats.values())
    width: int = max(len(k) for k in stats)
    order: list[tuple[str, float]] = sorted(stats.items(), key=version_key if by_version else None, reverse=True)
    cumulative: float = 0.0
    for category, count in order:
        cumulative += count
        share: float = cumulative / total * 100 if total else 0.0
        print(f"  {category:<{width}}: {count:12,.1f} / day ({share:5.1f}%)")
    return total


def cmd_stats(args: argparse.Namespace) -> int:
    """Download statistics by Python version and OS (pypistats.org)."""
    by_python: dict[str, float] = stats_data(args.package, "python_minor", args.period, args.timeout)
    print_stats("Downloads by Python version:", by_python, by_version=True)
    print()
    by_system: dict[str, float] = stats_data(args.package, "system", args.period, args.timeout)
    total: float = print_stats("Downloads by system:", by_system, by_version=False)
    days: dict[str, int] = {"month": 30, "week": 7, "day": 1}
    print(f"\nTotal downloads per month: {total * days.get(args.period, 30):,.1f}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Create the command-line parser."""

    parser = argparse.ArgumentParser(description="PyPI newest/search/stats queries.")
    parser.add_argument("-t", "--timeout", type=float, default=30.0, help="HTTP timeout s (default: 30)")
    sub = parser.add_subparsers(dest="command", required=True)
    la = sub.add_parser("latest", help="Newest packages/releases (RSS)")
    la.add_argument(
        "-F", "--feed", choices=sorted(FEEDS), default="updates", help="updates: new releases; packages: new projects"
    )
    la.add_argument("-n", "--limit", "--num-packages", type=int, default=None, dest="limit")
    la.add_argument("-f", "--format", choices=("json", "csv", "txt"), default=None)
    la.add_argument("-o", "--output", type=Path, default=None, help="Default: print to screen")
    la.set_defaults(handler=cmd_latest)
    se = sub.add_parser("search", help="Substring search over project names")
    se.add_argument("query")
    se.add_argument("-l", "--limit", type=int, default=None)
    se.add_argument("-j", "--json", action="store_true")
    se.set_defaults(handler=cmd_search)
    inf = sub.add_parser("info", help="Metadata for one exact package")
    inf.add_argument("package")
    inf.add_argument("-u", "--full", action="store_true", help="Dump the full info dict")
    inf.set_defaults(handler=cmd_info)
    st = sub.add_parser("stats", help="Download stats (pypistats.org)")
    st.add_argument("package")
    st.add_argument("-p", "--period", choices=("day", "week", "month"), default="month")
    st.set_defaults(handler=cmd_stats)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point."""

    import xml.etree.ElementTree as ET

    args: argparse.Namespace = build_parser().parse_args(argv)
    try:
        return int(args.handler(args))
    except (OSError, ET.ParseError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
