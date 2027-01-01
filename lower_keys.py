#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Lowercase all top-level keys of a JSON file in place.

## Goal
Rewrite a JSON object file so every top-level key is lowercase, values untouched, output formatted readably.

## Interface
No functions and NO main guard: the module runs its work at top level, so it must only be executed as a script (importing it performs the rewrite immediately).
Input: sys.argv[1] names the JSON file; that file is both input and output.

## Behavior & Invariants
- Load the JSON (UTF-8); it must be an object (dict).
- Rebuild as a new mapping with key.lower() for every top-level item; values are kept as-is and nested structures are not descended into.
- Collision rule: keys differing only in case collapse into one entry, with the later one in file order winning.
- Dump back over the same file with ensure_ascii=False and indent=2 (non-ASCII kept literally, two-space indentation).
- Print "Successfully updated <input_file>".
- A missing argument raises IndexError; malformed JSON raises JSONDecodeError; both unhandled. Exit 0 on success.

## Constraints

- Stdlib only: json, sys. No argparse, no pathlib, no third-party dependencies.
"""

from __future__ import annotations
import json
import sys


input_file = sys.argv[1]
with open(input_file, "r", encoding="utf-8") as f:
    data = json.load(f)
lowercased_data = {key.lower(): value for key, value in data.items()}
with open(input_file, "w", encoding="utf-8") as f:
    json.dump(lowercased_data, f, ensure_ascii=False, indent=2)
print(f"Successfully updated {input_file}")
