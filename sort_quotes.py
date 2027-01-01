#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement sort_quotes.py, a Termux script that de-duplicates and author-sorts a quotes JSON file in place.

## Goal
Given a JSON file holding a list of quote objects (each with a "quote" value and an optional "author"), remove duplicate quotes case-insensitively, sort by author, and rewrite the file pretty-printed.

## Interface
- dedup_quotes(quotes) -> list: key = item["quote"] lowercased and stripped; keep the first occurrence of each key, preserving order.
- sort_quotes_by_author(path): if the path does not exist print "Error: '{path}' could not be found." and return; if json.load fails print "Error: 'quotes.json' is empty or contains invalid formatting." and return. Otherwise dedup, sort by item.get("author", "") lowercased, dump back to the same path with indent=2 and ensure_ascii=False, and print "Success: Sorted".
- "__main__": fn = sys.argv[1]; a missing argument raises IndexError.
- ; from __future__ import annotations; stdlib json, os and sys only.

## Behavior
Items without a "quote" key raise KeyError (the input contract requires it). Sorting is stable, so equal authors keep dedup order. The rewrite keeps non-ASCII text unescaped and UTF-8 encoded. Neither error path changes the file or exits nonzero.
"""

from __future__ import annotations
import json
import os
import sys


def dedup_quotes(quotes):
    seen = set()
    unique = []
    for q in quotes:
        key = q["quote"].lower().strip()
        if key not in seen:
            seen.add(key)
            unique.append(q)
    return unique


def sort_quotes_by_author(path):
    if not os.path.exists(path):
        print(f"Error: '{path}' could not be found.")
        return
    with open(path, "r", encoding="utf-8") as f:
        try:
            quotes = json.load(f)
        except json.JSONDecodeError:
            print("Error: 'quotes.json' is empty or contains invalid formatting.")
            return
    uniques = dedup_quotes(quotes)
    uniques.sort(key=lambda item: item.get("author", "").lower())
    with open(path, "w", encoding="utf-8") as f:
        json.dump(uniques, f, indent=2, ensure_ascii=False)
    print("Success: Sorted")


if __name__ == "__main__":
    fn = sys.argv[1]
    sort_quotes_by_author(fn)
