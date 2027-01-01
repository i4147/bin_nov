#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Strip root-check exit blocks of the form if [ $(cmd) -ne 0 ]; then ... exit 1 ... fi from text files in the current tree.

## Interface
- IF_BLOCK_REGEX: a module-level compiled regex, MULTILINE and IGNORECASE, matching a bash conditional that runs a command substitution and exits 1 inside the then-branch, up to the matching fi, capturing the whole block including its trailing newline.
- remove_conditional_exit_blocks(path: Path) -> None: read utf-8; repeatedly find the first remaining match and splice it out until none is left; when content changed, write back utf-8 and print "Cleaned: {path}". Any exception prints "Error processing {path}: {e}" to stderr (never raises).
- main() -> None. Entry: raise SystemExit(main()).

## Behavior & Invariants
- Candidate files come from dh.get_nobinary(cwd) (non-binary files under the current directory); only regular files are processed.
- A file is treated as likely bash when its content starts with "#!/bin/bash" or "#!/usr/bin/env bash", OR when the last three octal digits of its st_mode are not one of 000, 001, 010, 011, 002, 012, 100, 110, 111, 101. Only likely-bash files are rewritten.
- Read failures print "Could not read or process {path}: {e}" to stderr and continue; the run never aborts and the tool exits 0.
- All occurrences in a file are removed, and the file is written only if at least one block was found.

## Constraints
Stdlib: __future__ annotations, pathlib, re, sys. Third-party: dh (get_nobinary only). Termux shebang.

## Known Issues
Entry line double-wrapped main in SystemExit so the exit code was always 1; fixed entry exits 0.
"""

from __future__ import annotations
from pathlib import Path
import re
import sys

from dh import get_nobinary


IF_BLOCK_REGEX = re.compile(
    r"^if\s+\[\s*\$\((\S+)\)\s*\{\-ne\s+0\s*\}\]\s*;\s*then\s*\n((?:.|\n)*?)^\s*exit\s+1\s*$(.*?)^\s*fi",
    re.MULTILINE | re.IGNORECASE,
)


def remove_conditional_exit_blocks(path: Path) -> None:
    try:
        original_content = path.read_text(encoding="utf-8")
        modified_content = original_content
        while True:
            match = IF_BLOCK_REGEX.search(modified_content)
            if not match:
                break
            modified_content = modified_content[: match.start()] + modified_content[match.end() :]
        if original_content != modified_content:
            path.write_text(modified_content, encoding="utf-8")
            print(f"Cleaned: {path}")
    except Exception as e:
        print(f"Error processing {path}: {e}", file=sys.stderr)


def main() -> None:
    cwd = Path.cwd()
    files_to_process = get_nobinary(cwd)
    for item_path in files_to_process:
        if item_path.is_file():
            try:
                content = item_path.read_text(encoding="utf-8", errors="ignore")
                is_likely_bash = False
                if content.startswith(("#!/bin/bash", "#!/usr/bin/env bash")) or oct(item_path.stat().st_mode)[
                    -3:
                ] not in ("000", "001", "010", "011", "002", "012", "100", "110", "111", "101"):
                    is_likely_bash = True
                if is_likely_bash:
                    remove_conditional_exit_blocks(item_path)
            except Exception as e:
                print(f"Could not read or process {item_path}: {e}", file=sys.stderr)


if __name__ == "__main__":
    raise SystemExit(main())
