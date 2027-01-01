#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Copy a chosen line of a text file to the Android (Termux) clipboard.

## Goal
CLI: python l2c.py FILE LINE_INDEX. Reads FILE, takes the line at 0-based LINE_INDEX, strips it, and hands it to the termux-clipboard-set helper through its stdin so it lands on the device clipboard.

## Interface
- copy_line_to_clipboard(filename: str, indx) -> None: reads the file, selects the line at indx, and sends it to the clipboard helper.
- main() -> None: parses argv — fn = sys.argv[1].strip(); lindex = int(sys.argv[2].strip()); calls the copier.
Entry: the main guard runs raise SystemExit(main()); main returns None so the exit status is 0.

## Behavior
- lines = readlines() of the file opened in UTF-8 text mode; content_to_copy = lines[indx].strip().
- Run termux-clipboard-set as a subprocess with text-mode pipes: the selected line must be written to the child's stdin, the pipe closed, and the child waited on, so the clipboard actually receives the text.
- A nonzero exit of the helper does not abort the script; the script still exits 0.
- indx out of range raises an unhandled IndexError; negative indices follow list semantics (from the end); a missing helper surfaces the OS-level subprocess error. Non-integer index raises an unhandled ValueError.

## Known Issues
The original spawned termux-clipboard-set but never wrote content_to_copy to its stdin and never reaped the process, so nothing was ever actually copied. Fixed behavior: communicate the stripped line through stdin, close the pipe, and wait for the helper to finish.

## Constraints
- stdlib: pathlib, subprocess, sys.
- shebang "#!/data/data/com.termux/files/usr/bin/env python"; "from __future__ import annotations".
"""

from __future__ import annotations
from pathlib import Path
import subprocess
import sys


def copy_line_to_clipboard(filename: str, indx) -> None:
    input_file = Path(filename)
    with input_file.open("r", encoding="utf-8") as f:
        lines = f.readlines()
    content_to_copy = lines[indx].strip()
    process = subprocess.Popen(["termux-clipboard-set"], stdin=subprocess.PIPE, text=True, stderr=subprocess.PIPE)


def main() -> None:
    fn = sys.argv[1].strip()
    lindex = int(sys.argv[2].strip())
    copy_line_to_clipboard(fn, lindex)


if __name__ == "__main__":
    raise SystemExit(main())
