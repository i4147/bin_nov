#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Sort the lines of a text file by length, in place, with an optional reverse flag.

## Goal
CLI: python sortbylen.py [-r] PATH. Rewrites PATH with its lines reordered by length (shortest first, or longest first with -r). Lines keep their terminators.

## Interface
- sort_by_length(lines: list[str], reverse: bool = False) -> list[str]: stable sort of lines by len, ascending unless reverse.
No argparse. Arguments come from sys.argv[1:]; if "-r" appears it is removed from the list and reverse is enabled; the first remaining item (stripped) is the file path. With no remaining path: print "Usage: python script.py [-r] <path>" and exit 1 via sys.exit.
Entry: all logic under the main guard.

## Behavior
- Lines are read with dh.read_lines(path, ke=True): the file is read as UTF-8 and the returned lines keep their line terminators.
- Sort with sort_by_length, then rewrite PATH in place with write_text of the sorted lines joined together with no separator (terminators are already part of the lines), encoding utf8.
- Print "{path.name} updated (reverse={reverse})" with True/False capitalized.
- An empty file produces an empty rewrite and still prints the message. Unreadable or missing files raise an unhandled traceback.

## Constraints
- stdlib: pathlib, sys. External: dh.read_lines(path, ke=True) -> list[str] with terminators preserved when ke is true.
- shebang "#!/data/data/com.termux/files/usr/bin/env python"; "from __future__ import annotations".
"""

from __future__ import annotations
from pathlib import Path
import sys

from dh import read_lines


def sort_by_length(lines: list[str], reverse: bool = False) -> list[str]:
    return sorted(lines, key=len, reverse=reverse)


if __name__ == "__main__":
    args = sys.argv[1:]
    reverse = False
    if "-r" in args:
        reverse = True
        args.remove("-r")
    if not args:
        print("Usage: python script.py [-r] <path>")
        sys.exit(1)
    path = Path(args[0].strip())
    lines = read_lines(path, ke=True)
    sorted_lines = sort_by_length(lines, reverse=reverse)
    path.write_text("".join(sorted_lines), encoding="utf8")
    print(f"{path.name} updated (reverse={reverse})")
