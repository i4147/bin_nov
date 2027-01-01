#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement clean_req.py, a stdlib-only tool that cleans a requirements.txt in place: strips comments, environment markers, extras and version specifiers, deduplicates, groups and sorts the names, and rewrites the file.

## Interface
- Module constant _VERSION_OP_RE: compiled regex splitting on the version operators ===, ==, !=, >=, <=, ~=, >, < with optional surrounding whitespace.
- def clean_requirement(line: str) -> str: drop everything after the first # and strip, empty means return ""; drop everything after the first ; (environment marker) and strip, empty means return ""; remove bracketed extras groups (square-bracket segments) and strip, empty means return ""; split on the first version operator and return the part before it, stripped.
- def group_key(name: str) -> tuple[int, str]: sort key giving 0 for names starting uppercase, 1 for lowercase, 2 for anything else, with the name itself as tiebreaker.
- def main() -> None; wrapped in raise SystemExit(main()).

## Behavior and invariants
CLI: exactly one argument (the file); otherwise print "Usage: ARGV0 requirements.txt" to stderr and exit 1. Missing file: print "Error: File 'NAME' not found." to stderr and exit 1. Read all lines, clean each, keep the first occurrence of each nonempty name in file order, then sort by group_key and rewrite the file with one name per line, each terminated by a newline. Print an empty line, then the header "=== Cleaned Requirements ===", then each name on its own line.

## Constraints
Shebang "#!/data/data/com.termux/files/usr/bin/env python"; from __future__ import annotations; stdlib pathlib, re, sys only; no third-party modules.
"""

from __future__ import annotations
from pathlib import Path
import re
import sys


_VERSION_OP_RE = re.compile(r"\s*(?:===|==|!=|>=|<=|~=|>|<)\s*")


def clean_requirement(line: str) -> str:
    line = line.split("#", 1)[0].strip()
    if not line:
        return ""
    line = line.split(";", 1)[0].strip()
    if not line:
        return ""
    line = re.sub(r"\[.*?\]", "", line).strip()
    if not line:
        return ""
    parts = _VERSION_OP_RE.split(line, maxsplit=1)
    return parts[0].strip()


def group_key(name: str) -> tuple[int, str]:
    first = name[0]
    if first.isupper():
        return 0, name
    if first.islower():
        return 1, name
    return 2, name


def main() -> None:
    if len(sys.argv) != 2:
        print(f"Usage: {sys.argv[0]} requirements.txt", file=sys.stderr)
        sys.exit(1)
    fname = sys.argv[1]
    try:
        with Path(fname).open(encoding="utf-8") as f:
            lines = f.readlines()
    except FileNotFoundError:
        print(f"Error: File '{fname}' not found.", file=sys.stderr)
        sys.exit(1)
    cleaned = []
    seen = set()
    for line in lines:
        c = clean_requirement(line)
        if c and c not in seen:
            cleaned.append(c)
            seen.add(c)
    cleaned = sorted(cleaned, key=group_key)
    with Path(fname).open("w", encoding="utf-8") as f:
        f.writelines(item + "\n" for item in cleaned)
    print("\n=== Cleaned Requirements ===")
    for item in cleaned:
        print(item)


if __name__ == "__main__":
    raise SystemExit(main())
