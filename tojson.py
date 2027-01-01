#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement tojson.py, a CLI utility that converts a delimiter-separated word/number file into JSON, de-duplicating keys and numeric values.

## Interface
Shebang `#!/data/data/com.termux/files/usr/bin/env python`, `from __future__ import annotations`, stdlib json/pathlib/secrets (randbelow)/sys only.

Function:
- `file_to_json(path: Path, delimiter: str)` — returns a dict mapping key strings to ints. Read UTF-8, line by line with line numbers from 1: skip blank lines and lines starting with a hash character. If a line lacks the delimiter, fall back to tab as delimiter from then on, print the offending line to stdout, and prompt with `press any key ...` via input() (interactive confirmation). Split each line on the delimiter at most once; if that yields fewer than 2 parts print `Warning: Line <n> doesn't contain delimiter '<delim>': <repr(line)>` to stderr and skip. Keys are stripped; values are parsed as int. Track seen keys and seen values: a repeated key prints `repeated key: <key>` but the entry is still stored (overwriting); a repeated value is replaced by a fresh random int from randbelow(22704) until unique, printing `repeated random` for each collision. File errors: FileNotFoundError prints `Error: File '<path>' not found.` to stderr and exits 1; any other exception prints `Error reading file: <e>` to stderr and exits 1. After parsing, write all seen keys, one per line, to a file literally named words (relative to cwd), each line newline-terminated. Return the dict.

## Behavior
Script mode: require exactly 2 arguments, else print `Usage: python <argv0> <filename> <delimiter>` to stderr and exit 1. Convert, then dump the result to the input path with suffix replaced by .json as UTF-8, ensure_ascii=False, indent 2, sort_keys=True.
"""

from __future__ import annotations
import json
from pathlib import Path
from secrets import randbelow
import sys


def file_to_json(path: Path, delimiter: str):
    result = {}
    seenkeys = set()
    seenvals = set()
    try:
        with open(path, encoding="utf-8") as f:
            for line_num, line in enumerate(f, start=1):
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                if delimiter not in line:
                    delimiter = "\t"
                    print(line)
                    input("press any key ...")
                parts = line.split(delimiter, 1)
                if len(parts) != 2:
                    print(
                        f"Warning: Line {line_num} doesn't contain delimiter '{delimiter}': {line!r}", file=sys.stderr
                    )
                    continue
                key, value = parts
                key = key.strip()
                value = int(value.lstrip().strip())
                if key not in seenkeys:
                    seenkeys.add(key)
                else:
                    print(f"repeated key: {key}")
                if value not in seenvals:
                    seenvals.add(value)
                else:
                    while True:
                        value = int(randbelow(22704))
                        if value not in seenvals:
                            break
                        else:
                            print("repeated random")
                            continue
                result[key] = int(value)
    except FileNotFoundError:
        print(f"Error: File '{path}' not found.", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"Error reading file: {e}", file=sys.stderr)
        sys.exit(1)
    keys = list(seenkeys)
    with open("words", "w") as f:
        for key in keys:
            f.write(f"{key}\n")
    return result


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(f"Usage: python {sys.argv[0]} <filename> <delimiter>", file=sys.stderr)
        sys.exit(1)
    filename = Path(sys.argv[1])
    delimiter = sys.argv[2]
    result = file_to_json(filename, delimiter)
    jsonfile = filename.with_suffix(".json")
    with jsonfile.open("w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2, sort_keys=True)
