#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Convert a two-column CSV into a JSON object mapping first-column keys to second-column values.

## Interface
- def csv_to_json_map(csv_file: str) -> None.
- def main() -> None: exactly one CLI argument required, else print "Usage: {sys.argv[0]} <file.csv>" and exit 1; then convert sys.argv[1].
Entry: raise SystemExit(main()).

## Behavior
- Missing CSV: "Error: file not found: {path}" and exit 1.
- The output path is the input path with its suffix replaced by .json.
- Read with csv.reader (newline="" mode, UTF-8); the first row is the header and must contain at least two columns, else print "Error: CSV must have at least two columns" and exit 1. The header row is not included in the output.
- Each later row with fewer than two fields is skipped; otherwise the stripped first field is the key and the stripped second field the value; empty keys are skipped and later rows overwrite earlier keys.
- Write the object as JSON (indent=2, ensure_ascii=False, UTF-8) and print "Converted : {csv} -> {json}". Exit 0.

## Constraints
; from __future__ import annotations; stdlib csv, json, pathlib, sys only.
"""

from __future__ import annotations
import csv
import json
from pathlib import Path
import sys


def csv_to_json_map(csv_file: str) -> None:
    csv_path = Path(csv_file)
    if not csv_path.exists():
        print(f"Error: file not found: {csv_path}")
        sys.exit(1)
    json_path = csv_path.with_suffix(".json")
    result = {}
    with csv_path.open(newline="", encoding="utf-8") as f:
        reader = csv.reader(f)
        header = next(reader, None)
        if not header or len(header) < 2:
            print("Error: CSV must have at least two columns")
            sys.exit(1)
        for row in reader:
            if len(row) < 2:
                continue
            key = row[0].strip()
            value = row[1].strip()
            if key:
                result[key] = value
    with json_path.open("w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
    print(f"Converted : {csv_path} → {json_path}")


def main() -> None:
    if len(sys.argv) != 2:
        print(f"Usage: {sys.argv[0]} <file.csv>")
        sys.exit(1)
    csv_to_json_map(sys.argv[1])


if __name__ == "__main__":
    raise SystemExit(main())
