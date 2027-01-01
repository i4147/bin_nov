#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a Termux CLI script that converts a CSV file into a JSON list of row objects.

## Goal
Given one UTF-8 CSV with a header row, produce a sibling file with the same stem and a .json suffix containing the rows as a JSON array of objects, pretty-printed with a 4-space indent. Typical use: python csvtojson.py table.csv on-device (Termux/Android).

## Interface
- def convert_csv_to_json(input_path: Path) -> None: reads the CSV and writes the JSON output next to it.
- CLI: exactly one positional argument, the input CSV path (sys.argv[1]).
- No module constants or classes.

## Behavior & Invariants
- Output path is input_path.with_suffix(".json"); an existing suffix is replaced (table.csv becomes table.json) and an existing output file is overwritten.
- The CSV is opened in text mode with encoding utf-8 and untranslated newlines; csv.DictReader uses the first row as field names, so each output object maps a header name to its cell value.
- A header-only CSV yields an empty JSON array.
- No usage guard: with no argument the script fails with an IndexError traceback; IO and parse errors propagate uncaught.
- The module is importable; conversion runs only under the script entry.

## Constraints
Stdlib only: csv, json, pathlib.Path, sys. Shebang: #!/data/data/com.termux/files/usr/bin/env python. Include from __future__ import annotations. Entry guarded by if __name__ == "__main__".
"""

from __future__ import annotations
import csv
import json
from pathlib import Path
import sys


def convert_csv_to_json(input_path: Path) -> None:

    output_path = input_path.with_suffix(".json")
    with input_path.open("r", encoding="utf-8", newline="") as csv_file:
        reader = csv.DictReader(csv_file)
        data = list(reader)
    with output_path.open("w", encoding="utf-8") as json_file:
        json.dump(data, json_file, indent=4)


if __name__ == "__main__":
    input_path = Path(sys.argv[1])
    convert_csv_to_json(input_path)
