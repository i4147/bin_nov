#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Invert a JSON dictionary in place.

## Goal
Swap the keys and values of the JSON object stored in the file named on the command line, writing the inverted mapping back to the same file in sorted, pretty-printed form.

## Interface
No functions; all logic runs under a main guard. Input: sys.argv[1] names the JSON file; it is both input and output.

## Behavior & Invariants
- Load the JSON with plain open(fn, encoding="utf-8") and json.load.
- Invert it with dh.reverse_dict(data), producing a mapping whose keys are the original values and whose values are the original keys.
- Dump the result back over the same file with ensure_ascii=False, indent=2, sort_keys=True (UTF-8, two-space indentation, keys sorted).
- Print "done" when finished.
- Values must be hashable to serve as keys; a missing argument raises IndexError and a missing file FileNotFoundError, both unhandled. Exit 0 on success.

## Constraints

- Stdlib: json, sys. External: dh, importing reverse_dict — contract: takes a mapping and returns a new mapping with keys and values exchanged.

## Spec Gaps
- dh.reverse_dict's behavior on duplicate values or non-dict input is not observable from the call site; assume a plain value-to-key comprehension as the baseline.
"""

from __future__ import annotations
import json
import sys

from dh import reverse_dict


if __name__ == "__main__":
    fn = sys.argv[1]
    with open(fn, encoding="utf-8") as f:
        data = json.load(f)
    revdict = reverse_dict(data)
    with open(fn, "w", encoding="utf-8") as fo:
        json.dump(revdict, fo, ensure_ascii=False, indent=2, sort_keys=True)
    print("done")
