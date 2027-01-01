#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Remove from file A every line whose content also appears in file B.

## Goal
CLI: python a-b.py FILE_A FILE_B (both required). Rewrites FILE_A in place, dropping any line whose text (ignoring only the trailing newline character) matches any line of FILE_B. The order and multiplicity of the remaining A lines are preserved.

## Interface
- main() -> None: the entire logic.
Entry: the main guard runs raise SystemExit(main()); main returns None so the exit status is 0. Missing arguments raise an unhandled IndexError.

## Behavior
- b_lines = set of FILE_B's lines with the trailing newline character removed, read UTF-8 via read_text and splitlines.
- a_lines = FILE_A's lines read with terminators kept (splitlines with keepends).
- kept = the a_lines whose rstrip of the newline character is not present in b_lines; matching is exact after newline removal, so interior whitespace matters.
- tmp_path = file_a.with_suffix(file_a.suffix + ".tmp"), producing e.g. notes.txt.tmp beside the original; write "".join(kept) to it, UTF-8 (endings preserved, including a missing final newline).
- tmp_path.replace(file_a): the tmp file disappears and A now holds the filtered content.
- If every line matches, A becomes empty. A missing FILE_B raises an unhandled traceback.

## Constraints
- stdlib only: pathlib, sys.
- shebang "#!/data/data/com.termux/files/usr/bin/env python"; "from __future__ import annotations".
"""

from __future__ import annotations
from pathlib import Path
import sys


def main() -> None:
    file_a = Path(sys.argv[1])
    file_b = Path(sys.argv[2])
    b_lines = {line.rstrip("\n") for line in file_b.read_text(encoding="utf-8").splitlines()}
    a_lines = file_a.read_text(encoding="utf-8").splitlines(keepends=True)
    kept_lines = [line for line in a_lines if line.rstrip("\n") not in b_lines]
    tmp_path = file_a.with_suffix(file_a.suffix + ".tmp")
    tmp_path.write_text("".join(kept_lines), encoding="utf-8")
    tmp_path.replace(file_a)


if __name__ == "__main__":
    raise SystemExit(main())
