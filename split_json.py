#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement split_json.py, a CLI that writes every value of a JSON list of objects to its own .txt file named after the key.

## Interface
- def main() -> None; wrapped in raise SystemExit(main()). No other public functions.

## Behavior and invariants
CLI: at least one argument (the input JSON path); missing arguments raise SystemExit carrying the message "Usage: python SCRIPTNAME input.json". Load the JSON list from the file as UTF-8. Iterate records with a 1-based index: non-dict records print "Skipping record N: expected a JSON object" and are skipped. For each key/value pair of a record: the output base name is the final path component of the key (directory parts stripped); its suffix is replaced or extended to .txt (Path.with_suffix); when the target already exists, insert an underscore plus the record index before the suffix instead of overwriting. The content written is str(value), atomically via dh.atomic_write (temp file then replace) as UTF-8, printing "Saved PATH" per file. Files land in the current working directory.

## Constraints
Shebang "#!/data/data/com.termux/files/usr/bin/env python"; from __future__ import annotations; stdlib json, pathlib, sys; dh.atomic_write as the only dh helper.

## Spec Gaps
A non-list JSON root and an unopenable input fail with the natural exception (no friendly message). Keys containing dots lose everything after the last dot to the .txt replacement.
"""

from __future__ import annotations
import json
from pathlib import Path
import sys

from dh import atomic_write


def main() -> None:

    if len(sys.argv) < 2:
        msg = f"Usage: python {Path(sys.argv[0]).name} input.json"
        raise SystemExit(msg)
    input_path = Path(sys.argv[1])
    with input_path.open("r", encoding="utf-8") as f:
        records = json.load(f)
    for index, record in enumerate(records, start=1):
        if not isinstance(record, dict):
            print(f"Skipping record {index}: expected a JSON object")
            continue
        for name, content in record.items():
            output_name = Path(name).name
            output_path = Path(output_name).with_suffix(".txt")
            if output_path.exists():
                output_path = output_path.with_name(f"{output_path.stem}_{index}{output_path.suffix}")
            atomic_write(output_path, str(content), encoding="utf-8")
            print(f"Saved {output_path}")


if __name__ == "__main__":
    raise SystemExit(main())
