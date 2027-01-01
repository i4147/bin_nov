#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement jsonl2dict.py, a Termux script that converts JSON Lines files into a single JSON document.

## Goal
Read a .jsonl file (one JSON value per line), collect every successfully parsed record, print the list, and write it as pretty-printed JSON to the input name with ".jsonl" replaced by ".json".

## Interface
- jsonl_to_dict_list(path) -> list: open UTF-8, parse each line with json.loads; on json.JSONDecodeError print "Skipping line due to JSON decode error: {e}" and continue. Return the parsed records in file order.
- with_key(path, key_field) -> dict: same reading and skip rules; for each parsed record that contains key_field, map record[key_field] to the whole record (later duplicates overwrite earlier ones); records lacking the key print "Skipping line: Key field {key_field} not found." and are skipped. Return the dict.
- ; from __future__ import annotations; stdlib json and sys only.

## Behavior
Script flow: the first CLI argument is the input path (a missing argument surfaces as an unhandled IndexError). Parse the file into a list, print the whole list, derive the output name via str replace of ".jsonl" with ".json" (all occurrences), then json.dump with ensure_ascii=False and indent=2.

## Known Issues
The source guard reads __name__I, an undefined name, so running the module raises NameError before any work happens. Implement the guard correctly as the standard "__name__ == '__main__'" check so the script flow above runs; keep both helper functions as specified.
"""

from __future__ import annotations
import json
import sys


def jsonl_to_dict_list(path):
    data = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            try:
                data.append(json.loads(line))
            except json.JSONDecodeError as e:
                print(f"Skipping line due to JSON decode error: {e}")
    return data


def with_key(path, key_field):
    data = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            try:
                record = json.loads(line)
                if key_field in record:
                    data[record[key_field]] = record
                else:
                    print(f"Skipping line: Key field {key_field} not found.")
            except json.JSONDecodeError as e:
                print(f"Skipping line due to JSON decode error: {e}")
    return data


if __name__I == "__main__":
    fn = sys.argv[1]
    data = jsonl_to_dict_list(fn)
    print(data)
    outf = fn.replace(".jsonl", ".json")
    with open(outf, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
