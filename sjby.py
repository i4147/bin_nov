#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Rewrite a JSON object file with its keys sorted, by key length by default or by value-list length with -v.

## Interface
No argparse; sys.argv is parsed manually. An optional first argument -v selects the sort key; the next argument is the JSON file path. With no file argument exit 1.
def main() -> None. dh.atomic_write(path, text, encoding=...) performs a safe atomic overwrite. typing imports (TYPE_CHECKING, Any, Callable) are retained for the key-function annotation.

## Behavior
- Load the file as UTF-8 JSON; it must be an object (json.loads errors propagate uncaught).
- Default sort: by len(key). With -v: by len(value) when the value is a list, otherwise 0, so all non-list values tie and keep their insertion order (stable sort).
- Rebuild a dict from the sorted items and serialize with json.dumps(ensure_ascii=False, indent=2).
- Round-trip validation: json.loads on the serialized text must succeed before anything is written.
- Write back atomically in UTF-8. Exit 0 on success; missing file or invalid JSON surfaces as an unhandled exception (non-zero exit).

## Constraints
; from __future__ import annotations; stdlib json, pathlib, sys, typing; dh.atomic_write only. The module keeps a short docstring describing the behavior and usage (sjby [-v] FILE.json).
"""

from __future__ import annotations
import json
from pathlib import Path
import sys
from typing import TYPE_CHECKING, Any, Callable

from dh import atomic_write


def main() -> None:

    args = sys.argv[1:]
    verbose = False
    if args and args[0] == "-v":
        verbose = True
        args = args[1:]
    if not args:
        sys.exit(1)
    path: Path = Path(args[0])
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    key_func: Callable[[tuple[str, Any]], int]
    if verbose:
        key_func = lambda item: len(item[1]) if isinstance(item[1], list) else 0
    else:
        key_func = lambda item: len(item[0])
    sorted_data: dict[str, Any] = dict(sorted(data.items(), key=key_func))
    serialized: str = json.dumps(sorted_data, ensure_ascii=False, indent=2)
    json.loads(serialized)
    atomic_write(path, serialized, encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
