#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a JSON key extractor CLI: pull the keys of a JSON document into a text file, one per line, with optional sorting and deduplication.

## Interface
- load_json(path: Path) -> Any: json.load from a utf-8 opened handle.
- extract_keys(data: Any) -> list[str]: dict gives its keys as str in original order; list gives the stringified indices 0 through n-1; anything else raises TypeError("Unsupported top-level JSON type: <TypeName>").
- dedupe(keys: list[str]) -> list[str]: order-preserving uniqueness via dict.fromkeys.
- write_keys(keys: list[str], path: Path) -> None: refuses to overwrite: if the path exists print "<name> exists. remove it and run again." and write nothing; otherwise one key plus a newline per key, utf-8.
- parse_args(argv: list[str] | None = None) -> argparse.Namespace: description "Extract JSON keys to a text file."; positional input (type=Path, "Path to input JSON file"); -o/--output (type=Path, default Path("keys.txt"), "Output text file (default: keys.txt)"); -s/--sort store_true ("Sort keys alphabetically before writing"); -u/--unique store_true ("Write only unique keys").
- main(argv: list[str] | None = None) -> int.

## Behavior & Invariants
Load then extract; OSError, json.JSONDecodeError or TypeError print "Error: <e>" to stderr and return 1. -u applies dedupe first, then -s sorts alphabetically. After write_keys, print "Extracted N keys from <input> to <output>" (even when the write was refused because the output file already existed) and return 0.

## Constraints
; from __future__ import annotations; stdlib only: argparse, json, pathlib, sys, typing.
"""

from __future__ import annotations
import argparse
import json
from pathlib import Path
import sys
from typing import TYPE_CHECKING, Any


def load_json(path: Path) -> Any:

    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def extract_keys(data: Any) -> list[str]:
    if isinstance(data, dict):
        return [str(k) for k in data]
    if isinstance(data, list):
        return [str(i) for i in range(len(data))]
    msg = f"Unsupported top-level JSON type: {type(data).__name__}"
    raise TypeError(msg)


def dedupe(keys: list[str]) -> list[str]:
    return list(dict.fromkeys(keys))


def write_keys(keys: list[str], path: Path) -> None:
    if path.exists():
        print(f"{path.name} exists. remove it and run again.")
        return
    with path.open("w", encoding="utf-8") as f:
        for key in keys:
            f.write(key + "\n")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:

    parser = argparse.ArgumentParser(description="Extract JSON keys to a text file.")
    parser.add_argument("input", type=Path, help="Path to input JSON file")
    parser.add_argument(
        "-o", "--output", type=Path, default=Path("keys.txt"), help="Output text file (default: keys.txt)"
    )
    parser.add_argument("-s", "--sort", action="store_true", help="Sort keys alphabetically before writing")
    parser.add_argument("-u", "--unique", action="store_true", help="Write only unique keys")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:

    args: argparse.Namespace = parse_args(argv)
    try:
        data: Any = load_json(args.input)
        keys: list[str] = extract_keys(data)
    except (OSError, json.JSONDecodeError, TypeError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    if args.unique:
        keys = dedupe(keys)
    if args.sort:
        keys = sorted(keys)
    write_keys(keys, args.output)
    print(f"Extracted {len(keys)} keys from {args.input} to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
