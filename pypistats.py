#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement pypistats.py, a CLI tool that fetches a package's download statistics from the pypistats.org API and prints per-Python-version and per-system aggregates.

## Interface
Shebang `#!/data/data/com.termux/files/usr/bin/env python`, `from __future__ import annotations`; stdlib collections (defaultdict), json, ssl, sys, urllib.request (imported locally in the fetch function).

Constant `PACKAGE` — read from sys.argv[1] at module import time (the module is intended as a script; no argument raises IndexError).

Functions:
- `get_stats(stats_type, package=PACKAGE, period="month")` — GET https://pypistats.org/api/packages/<package>/<stats_type>?period=<period> over an ssl context with hostname checking disabled and verify mode CERT_NONE; parse the JSON body and return the decoded object.
- `aggregate(stats)` — from the response's data list of entries with category and downloads, produce a dict mapping each category to its downloads summed over the period divided by its entry count (average per day).
- `version_sorter(version_and_count)` — a dotted purely numeric version string sorts by its integer components as a tuple; anything else sorts last (represented by a maximal sentinel tuple).
- `system_sorter(name_and_count)` — rank by the fixed order linux, windows, darwin; unknown systems rank after all three (case-insensitive match).
- `print_agg_stats(stats, sort_key=None)` — print one line per category sorted descending by sort_key: two spaces, the category left-padded to the longest category name, a colon, the per-day average in a 12-wide field with one decimal, the literal text / day, then the cumulative percentage of the grand total in a 5-wide one-decimal field surrounded by parentheses.
- `main()`.

## Behavior
main prints `Downloads by Python version:` with stats from get_stats("python_minor") sorted by version_sorter, a blank line, then `Downloads by system:` with get_stats("system") sorted by system_sorter, finishing with `Total downloads per month: <total times 30, thousands-grouped, one decimal>`. Entry: main guard `raise SystemExit(main())`.
"""

from __future__ import annotations
from collections import defaultdict
import json
import ssl
import sys


PACKAGE = sys.argv[1]


def get_stats(stats_type, package=PACKAGE, period="month"):
    from urllib.request import urlopen

    stats_url = f"https://pypistats.org/api/packages/{package}/{stats_type}?period={period}"
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    with urlopen(stats_url, context=ctx) as stats:
        data = json.load(stats)
    return data


def aggregate(stats):
    counts = defaultdict(int)
    days = defaultdict(int)
    for entry in stats["data"]:
        category = entry["category"]
        counts[category] += entry["downloads"]
        days[category] += 1
    return {category: counts[category] / days[category] for category in counts}


def version_sorter(version_and_count):
    version = version_and_count[0]
    return tuple(map(int, version.split("."))) if version.replace(".", "").isdigit() else (2**32,)


def system_sorter(name_and_count):
    order = ("linux", "windows", "darwin")
    system = name_and_count[0]
    try:
        return order.index(system.lower())
    except ValueError:
        return len(order)


def print_agg_stats(stats, sort_key=None):
    total = sum(stats.values())
    max_len = max(len(category) for category in stats)
    agg_sum = 0.0
    for category, count in sorted(stats.items(), key=sort_key, reverse=True):
        agg_sum += count
        print(f"  {category:{max_len}}: {count:-12.1f} / day ({agg_sum / total * 40:-5.1f}%)")


def main():

    package_name = sys.argv[1] if len(sys.argv) > 1 else PACKAGE
    counts = get_stats("python_minor", package=package_name)
    stats = aggregate(counts)
    print("Downloads by Python version:")
    print_agg_stats(stats, sort_key=version_sorter)
    print()
    counts = get_stats("system", package=package_name)
    stats = aggregate(counts)
    print("Downloads by system:")
    print_agg_stats(stats, sort_key=system_sorter)
    total = sum(stats.values())
    days = {"month": 30, "week": 7, "day": 1}
    print(f"Total downloads per month: {total * days['month']:-12,.1f}")


if __name__ == "__main__":
    raise SystemExit(main())
