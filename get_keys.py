#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Flatten a JSON document and extract its keys or values to a text file.

## Goal
Load a JSON file, flatten it to dotted key paths, and write one key (or one JSON-encoded leaf value) per line to keys.txt or values.txt, or to the -o path; -s sorts the lines. Success prints "Extracted {n} {keys|values} from {input} to {out}" and returns 0; unreadable/invalid input or unwritable output prints "Error: {e}" to stderr and returns 1. Duplicate lines are kept.

## Interface
- load_json(path: Path) -> Any: open utf-8, json.load.
- flatten(data: Any, parent: str = "") -> Iterator[tuple[str, Any]]: dicts yield children keyed "parent.key" (bare "key" at the root); lists yield "parent[i]"; an empty dict or list yields (parent, the container) itself; scalars yield (parent, value); a top-level scalar yields an empty key path.
- format_value(value: Any) -> str: strings verbatim, everything else json.dumps with ensure_ascii=False.
- write_lines(lines: list[str], path: Path) -> None: each line followed by a newline, utf-8.
- parse_args(argv: list[str] | None = None) -> argparse.Namespace: description "Extract JSON keys or values to a text file."; positional input type=Path; -o/--output type=Path default None; mutually exclusive -k/--keys and -v/--values (store_true, keys is the default mode); -s/--sort store_true.
- main(argv: list[str] | None = None) -> int: exit 0 or 1 as above.

## Behavior
Values mode lines come from format_value over leaf values; keys mode writes the dotted paths. Sorting uses sorted(). Default outputs are keys.txt and values.txt in the cwd.

## Constraints
Shebang and annotations future import; stdlib only: argparse, json, pathlib, sys, typing.

## Known Issues
The module docstring claims the result is deduplicated; the actual output is not — do not dedupe.
"""

from __future__ import annotations
import argparse
import json
from pathlib import Path
import sys
from typing import TYPE_CHECKING, Any, Iterator


def load_json(path: Path) -> Any:

    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def flatten(data: Any, parent: str = "") -> Iterator[tuple[str, Any]]:
    if isinstance(data, dict):
        if not data:
            yield parent, data
            return
        for k, v in data.items():
            child = f"{parent}.{k}" if parent else str(k)
            yield from flatten(v, child)
    elif isinstance(data, list):
        if not data:
            yield parent, data
            return
        for i, v in enumerate(data):
            yield from flatten(v, f"{parent}[{i}]")
    else:
        yield parent, data


def format_value(value: Any) -> str:

    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False)


def write_lines(lines: list[str], path: Path) -> None:
    with path.open("w", encoding="utf-8") as f:
        for line in lines:
            f.write(line + "\n")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:

    parser = argparse.ArgumentParser(description="Extract JSON keys or values to a text file.")
    parser.add_argument("input", type=Path, help="Path to input JSON file")
    parser.add_argument(
        "-o", "--output", type=Path, default=None, help="Output text file (default: keys.txt or values.txt)"
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("-k", "--keys", action="store_true", help="Extract keys to keys.txt (default)")
    mode.add_argument("-v", "--values", action="store_true", help="Extract values to values.txt")
    parser.add_argument("-s", "--sort", action="store_true", help="Sort output lines")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:

    args: argparse.Namespace = parse_args(argv)
    try:
        data: Any = load_json(args.input)
        flat: list[tuple[str, Any]] = list(flatten(data))
    except (OSError, json.JSONDecodeError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    if args.values:
        lines: list[str] = [format_value(v) for _, v in flat]
        default_out = Path("values.txt")
        mode_name = "values"
    else:
        lines = [k for k, _ in flat]
        default_out = Path("keys.txt")
        mode_name = "keys"
    if args.sort:
        lines = sorted(lines)
    out_path: Path = args.output or default_out
    try:
        write_lines(lines, out_path)
    except OSError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    print(f"Extracted {len(lines)} {mode_name} from {args.input} to {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
