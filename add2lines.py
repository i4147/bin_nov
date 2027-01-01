#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Prefix every non-blank line of a file with a given string.

## Goal
CLI: python add2lines.py FILE PREFIX. Rewrites FILE in place: each non-blank line becomes PREFIX, one space, then the original line (original indentation preserved after that space); blank or whitespace-only lines are left untouched.

## Interface
No functions; script contract only. Exactly two arguments are required, validated explicitly:
- Wrong argument count: print "Usage: {sys.argv[0]} <filename> <prefix_string>" to stderr and exit 1.
- Missing or non-regular file: print "Error: {fn} does not exist or is not a file" to stderr and exit 1.
- Success: print "{fn} updated" and exit 0.

## Behavior
- lines = fn.read_text().splitlines(keepends=True): default (locale) text encoding, line terminators kept.
- Build the new content: for each line, if line.strip() is truthy emit the prefix string, a space, and the original line (terminator included); otherwise emit the line unchanged.
- Write the joined lines back with write_text (default encoding); original line endings, including the absence of a final newline, are preserved.
- PREFIX is inserted verbatim, with no quoting or escaping.

## Constraints
- stdlib only: pathlib, sys.
- shebang "#!/data/data/com.termux/files/usr/bin/env python"; "from __future__ import annotations".
"""

from __future__ import annotations
from pathlib import Path
import sys


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(f"Usage: {sys.argv[0]} <filename> <prefix_string>", file=sys.stderr)
        sys.exit(1)
    fn = Path(sys.argv[1])
    str_to_add = sys.argv[2]
    if not fn.is_file():
        print(f"Error: {fn} does not exist or is not a file", file=sys.stderr)
        sys.exit(1)
    lines = fn.read_text().splitlines(keepends=True)
    newlines = [f"{str_to_add} {line}" if line.strip() else line for line in lines]
    fn.write_text("".join(newlines))
    print(f"{fn} updated")
