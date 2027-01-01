#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Sort the lines of a text file by the value part of key:value or key=value pairs, in place.

## Goal
Termux CLI utility. Given a file of dict-like lines, it rewrites the file ordered by the substring after the first ":" or "=" (trimmed). Typical use: tidying dumped dictionaries or settings files.

## Interface
- dict_val(line: str) -> str: returns the value part of the line: text after the first ":" when one is present, otherwise text after the first "=", otherwise the line unchanged. As a side effect it prints the extracted value to stdout (only in the separator cases).
- main() -> None: reads sys.argv[1] as the file path, filters, sorts, rewrites.
Entry: the main guard runs raise SystemExit(main()); main returns None so the exit status is 0.

## Behavior
- Read the file as UTF-8 with errors="replace" via readlines, so original line terminators are preserved.
- Keep only lines containing ":" or "="; all other lines are dropped.
- Sort with key=dict_val. Since every kept line contains a separator, each kept line's value is echoed to stdout exactly once while the sort keys are computed.
- Write the sorted lines back to the same path in UTF-8 with writelines; original endings are kept.
- A missing file raises FileNotFoundError and a missing argument raises IndexError; neither is handled.

## Constraints
- stdlib only: pathlib, sys.
- shebang "#!/data/data/com.termux/files/usr/bin/env python"; "from __future__ import annotations".
"""

from __future__ import annotations
from pathlib import Path
import sys


def dict_val(line: str) -> str:
    if ":" in line:
        out = line.split(":", 1)[1].strip()
        print(out)
        return out
    if "=" in line:
        out = line.split("=", 1)[1].strip()
        print(out)
        return out
    return line


def main() -> None:
    fname = sys.argv[1]
    with Path(fname).open(encoding="utf8", errors="replace") as f:
        lines = f.readlines()
    all_lines = [line for line in lines if ":" in line or "=" in line]
    all_lines.sort(key=dict_val)
    with Path(fname).open("w", encoding="utf-8") as fo:
        fo.writelines(all_lines)


if __name__ == "__main__":
    raise SystemExit(main())
