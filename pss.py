#!/data/data/com.termux/files/usr/bin/env python
from __future__ import annotations
from typing import Any
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typing import TypeAlias
from pathlib import Path

JSON_PATH: Path = Path("/sdcard/data/pip.json")
DEFAULT_LIMIT: int = 20

PackageRecord: TypeAlias = tuple[str, int, int]


def to_int(value: Any) -> int:
    try:
        return int(value)
    except (ValueError, TypeError, OverflowError):
        return 0


def load_json_records(json_path: Path) -> list[PackageRecord]:
    import json

    try:
        with json_path.open("r", encoding="utf-8") as file:
            data: object = json.load(file)
    except (OSError, json.JSONDecodeError) as exc:
        msg = f"Failed to read JSON file {json_path}: {exc}"
        raise SystemExit(msg) from exc

    if not isinstance(data, list):
        msg = f"Invalid JSON in {json_path}: expected a top-level list."
        raise SystemExit(msg)

    records: list[PackageRecord] = []
    for item in data:
        if isinstance(item, list) and len(item) >= 3:
            records.append((str(item[0]), to_int(item[1]), to_int(item[2])))

    if not records:
        msg = f"No valid package records found in {json_path}."
        raise SystemExit(msg)

    return records


def search_json(
    json_path: Path,
    keyword: str,
    limit: int,
    nonzero_only: bool,
) -> list[PackageRecord]:
    import heapq

    if limit <= 0:
        return []

    folded_keyword: str = keyword.casefold()
    matches: list[PackageRecord] = []

    for name, monthly_dl, all_time_dl in load_json_records(json_path):
        if nonzero_only and monthly_dl == 0 and all_time_dl == 0:
            continue
        if folded_keyword in name.casefold():
            matches.append((name, monthly_dl, all_time_dl))

    return heapq.nlargest(limit, matches, key=lambda record: record[2])


def resolve_json_path(user_path: str | None) -> Path:
    if user_path:
        path: Path = Path(user_path).expanduser()
        if not path.is_file():
            msg = f"JSON file not found: {path}"
            raise SystemExit(msg)
        return path

    candidates: tuple[Path, ...] = (
        JSON_PATH,
        Path("pip.json"),
    )
    for path in candidates:
        if path.is_file():
            return path

    msg = "Could not find pip.json. Put it at /sdcard/data/pip.json or provide its location with --json."
    raise SystemExit(msg)


def main() -> int:
    import argparse
    import sys

    parser: argparse.ArgumentParser = argparse.ArgumentParser(description="Search PyPI package names using pip.json.")
    parser.add_argument(
        "keyword",
        nargs="?",
        help="substring to search for (case-insensitive)",
    )
    parser.add_argument(
        "-n",
        "--limit",
        type=int,
        default=DEFAULT_LIMIT,
        help=f"maximum results to print (default: {DEFAULT_LIMIT})",
    )
    parser.add_argument(
        "-z",
        "--nonzero",
        action="store_true",
        help="exclude packages with zero monthly and all-time downloads",
    )
    parser.add_argument(
        "--json",
        dest="json_path",
        help="path to pip.json (default: /sdcard/data/pip.json or ./pip.json)",
    )

    args: argparse.Namespace = parser.parse_args()

    keyword: str | None = args.keyword
    if keyword is None:
        keyword = input("Search package: ").strip()
    if not keyword:
        print("No keyword given.")
        return 0

    json_path: Path = resolve_json_path(args.json_path)
    print(f"Searching {json_path}...", file=sys.stderr)
    results: list[PackageRecord] = search_json(
        json_path,
        keyword,
        args.limit,
        args.nonzero,
    )

    if not results:
        print(f"No matches for {keyword}.")
        return 0

    for name, monthly_dl, all_time_dl in results:
        print(f"{name} {monthly_dl} {all_time_dl}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
