#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI script that obfuscates a text file into a self-contained POSIX shell snippet.

## Goal
Given a text file, emit a shell script on stdout that rebuilds the original text from quoted variable assignments and evals it.

## Interface
- def varnames(): generator of shell-safe names in this order: every single letter from string.ascii_letters (a-z then A-Z), then every letter+z pair (aZ through ZZ), then every letter+letter+z triple (aaZ through zzZ).
- def obfuscate(src: str) -> str: performs the transformation.
- CLI: one positional file (sys.argv[1]); its content is read and the obfuscated script is printed to stdout.
- This module has no from __future__ import; entry guarded by if __name__ == "__main__".

## Behavior & Invariants
- Split src into consecutive 3-character chunks (the final chunk may be shorter); each chunk gets the next generated name.
- Each assignment line is "<name>='<chunk>';" where any single quote inside the chunk is escaped the POSIX way: close the quoted string, add a backslash-escaped quote, reopen the quote (the four-character sequence quote, backslash, quote, quote).
- The final line is: eval "<all variable references concatenated in order>", each reference being a dollar sign followed by the name.
- Lines are joined with single newlines; executing the output with sh prints exactly src, including all whitespace and newlines.
- Text longer than three times the generated name count (780 names, so 2340 characters) exhausts the generator and raises StopIteration.

## Constraints
Stdlib only: string, sys.  required.
"""

import string
import sys


def varnames():
    letters = string.ascii_letters
    for c in letters:
        yield c
    for c in letters:
        yield c + "z"
    for c in letters:
        for d in letters:
            yield c + d + "z"


def obfuscate(src: str) -> str:
    names = varnames()
    out = []
    eval_parts = []

    CHUNK = 3
    for i in range(0, len(src), CHUNK):
        piece = src[i : i + CHUNK]
        name = next(names)

        escaped = piece.replace("'", "'\\''")
        out.append(f"{name}='{escaped}';")
        eval_parts.append(f"${name}")

    out.append('eval "' + "".join(eval_parts) + '"')
    return "\n".join(out)


if __name__ == "__main__":
    src = open(sys.argv[1]).read()
    print(obfuscate(src))
