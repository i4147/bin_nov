#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Convert a CSV file into a JSON array of row objects.

## Goal
CLI: python csv2json2.py INPUT.csv. Reads the CSV with headers as keys and writes INPUT.json (suffix replaced) next to it: a JSON array where each element is an object mapping the header row to that row's string values.

## Interface
- main() -> None: the entire logic.
Usage check: with fewer than two argv entries, print "Usage: python csv_to_json.py <input.csv>" (keep this historical message text verbatim) and exit 1 via sys.exit.
Entry: the main guard runs raise SystemExit(main()); main returns None so a successful run exits 0.

## Behavior
- input_path = Path(sys.argv[1]); output_path = input_path.with_suffix(".json").
- Open the input with newline="" and encoding="utf-8" and read all rows with csv.DictReader: the first row supplies the keys; every later row becomes a dict of strings (csv semantics apply for short and long rows).
- Write with json.dump(data, indent=2, ensure_ascii=False) to the output file opened UTF-8; json.dump adds no trailing newline.
- A missing input file or malformed CSV raises an unhandled traceback; no other validation is performed.

## Constraints
- stdlib only: csv, json, pathlib, sys.
- shebang "#!/data/data/com.termux/files/usr/bin/env python"; "from __future__ import annotations".
"""

from __future__ import annotations
import csv
import json
from pathlib import Path
import sys


def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: python csv_to_json.py <input.csv>")
        sys.exit(1)
    input_path = Path(sys.argv[1])
    output_path = input_path.with_suffix(".json")
    with open(input_path, newline="", encoding="utf-8") as csv_file:
        reader = csv.DictReader(csv_file)
        data = list(reader)
    with open(output_path, mode="w", encoding="utf-8") as json_file:
        json.dump(data, json_file, indent=2, ensure_ascii=False)


if __name__ == "__main__":
    raise SystemExit(main())
