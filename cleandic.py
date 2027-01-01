#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement cleandic.py, a CLI that cleans a translation dictionary JSON file: drops entries where the original equals the translation, and separates failures.

## Goal
Read a JSON file that is either a dict mapping orig to translated or a list of objects with orig and translated keys, remove identical pairs, rewrite the input file with only good records, produce a unified dict file, and log failures to failed.txt.

## Interface
- main(): the whole program; takes the JSON path as the single argv element.
Script entry: run main() under the main guard and exit with its return.

## Behavior and Invariants
- Wrong argument count: print Usage: <argv0> <dic.json> and exit 1. Missing file: print Error: file not found: <path> and exit 1. All diagnostics go to stdout.
- Unsupported JSON top level (neither dict nor list): print Error: unsupported JSON structure (expected dict or list). and exit 1.
- For a list input, items are the orig and translated values of each entry object; for a dict input, its items.
- An entry whose orig equals its translated is failed; others are good, in input order.
- Rewrite the input file in place preserving its shape: dict input yields a dict of good pairs; list input yields a list of orig/translated objects. Both rewrites use ensure_ascii=False and indent 2 (UTF-8 for the input file).
- Also write unified.json in the cwd: a dict mapping each good orig to the list of its translated values, indent 2, ensure_ascii=False. Print Kept N records in <path>.
- With no failures: print No failed records, skipped creating failed.txt and stop. Otherwise write or append to failed.txt next to the input: create it with one failed orig per line plus trailing newline, or append (inserting a separating newline first if the existing content does not end with one) and report Appended or Wrote N failed records to <path>.

## Constraints
Shebang: Termux env python. No __future__ import. Stdlib only: collections (defaultdict), json, pathlib, sys. Keep the exact message wordings above.
"""

from collections import defaultdict
import json
from pathlib import Path
import sys


def main():
    if len(sys.argv) != 2:
        print(f"Usage: {sys.argv[0]} <dic.json>")
        sys.exit(1)

    json_path = Path(sys.argv[1])

    if not json_path.is_file():
        print(f"Error: file not found: {json_path}")
        sys.exit(1)

    with json_path.open("r", encoding="utf-8") as f:
        data = json.load(f)

    if isinstance(data, dict):
        items = list(data.items())
    elif isinstance(data, list):
        items = [(entry["orig"], entry["translated"]) for entry in data]
    else:
        print("Error: unsupported JSON structure (expected dict or list).")
        sys.exit(1)

    good = []
    failed = []
    good2 = defaultdict(list)
    for orig, translated in items:
        if orig == translated:
            failed.append(orig)
        else:
            good.append((orig, translated))
            good2[orig].append(translated)

    if isinstance(data, dict):
        good_data = dict(good)
    else:
        good_data = [{"orig": o, "translated": t} for o, t in good]

    with json_path.open("w", encoding="utf-8") as f:
        json.dump(good_data, f, ensure_ascii=False, indent=2)

    with open("unified.json", "w") as f:
        json.dump(good2, f, indent=2, ensure_ascii=False)
    print(f"Kept {len(good)} records in {json_path}")

    if not failed:
        print("No failed records — skipped creating failed.txt")
        return

    failed_path = json_path.with_name("failed.txt")

    if failed_path.exists():
        existing = failed_path.read_text(encoding="utf-8")
        with failed_path.open("a", encoding="utf-8") as f:
            if existing and not existing.endswith("\n"):
                f.write("\n")
            f.write("\n".join(failed))
            f.write("\n")
        print(f"Appended {len(failed)} failed records to {failed_path}")
    else:
        with failed_path.open("w", encoding="utf-8") as f:
            f.write("\n".join(failed))
            f.write("\n")
        print(f"Wrote {len(failed)} failed records to {failed_path}")


if __name__ == "__main__":
    raise SystemExit(main())
