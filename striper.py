#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Strip leading and trailing whitespace from every line of a file, in place, with friendly error messages.

## Goal
CLI: python striper.py FILE (argv[1]). Rewrites FILE so that each line has no leading or trailing whitespace; blank lines stay blank. All failures are reported as printed messages, never as tracebacks.

## Interface
- remove_spaces_from_file(fname: str) -> None: performs the read, strip, rewrite, and status printing.
Entry: the main guard calls remove_spaces_from_file(argv[1]). Note the argument is read in the guard itself: running with no argument raises an unhandled IndexError before the function is entered.

## Behavior
- Read all lines UTF-8; each line is cleaned with lstrip, then strip, then rstrip (net effect: full strip, terminator removed).
- Rewrite the file by writing every cleaned line followed by a newline character. Empty cleaned lines are written as bare newlines, so line count is preserved and the file always ends with exactly one newline, even if the original did not.
- On success print "{fname} cleaned.".
- FileNotFoundError: print "Error: File '{fname}' not found."
- Any other exception: caught by a broad except and printed as "An error occurred: {e}" (covers decode errors, permission problems, and so on).
- In every handled path the script still terminates with exit status 0; only an uncaught IndexError (no argument) exits nonzero.

## Constraints
- stdlib only: pathlib, sys.
- shebang "#!/data/data/com.termux/files/usr/bin/env python"; "from __future__ import annotations".
"""

from __future__ import annotations
from pathlib import Path
from sys import argv


def remove_spaces_from_file(fname: str) -> None:
    try:
        with Path(fname).open(encoding="utf-8") as file:
            lines = file.readlines()
            cleaned_lines = [line.lstrip().strip().rstrip() for line in lines]
        with Path(fname).open("w", encoding="utf-8") as file:
            for k in cleaned_lines:
                file.writelines(k + "\n")
        print(f"{fname} cleaned.")
    except FileNotFoundError:
        print(f"Error: File '{fname}' not found.")
    except Exception as e:
        print(f"An error occurred: {e}")


if __name__ == "__main__":
    remove_spaces_from_file(argv[1])
