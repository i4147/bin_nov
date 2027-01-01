#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI script that removes duplicate lines from the bash history file in place.

## Goal
Deduplicate ~/.bash_history while preserving the first occurrence and original order of every line, reporting how many lines were dropped.

## Interface
- def main() -> None; no CLI arguments; exit status 0 on every completed run.

## Behavior & Invariants
- Target file: Path.home() / ".bash_history". When it does not exist, print "~/.bash_history does not exist." and return without creating it.
- Read all lines with errors="ignore" and print "history length: <total>" first.
- A line is a duplicate when its text with the trailing newline stripped was already seen; keep the first occurrence, writing back the original line including its newline.
- Rewrite the file in place with UTF-8 and print "<removed> lines removed" where removed is the original count minus the unique count.
- Comparison is exact after newline stripping; case and whitespace differences count as distinct lines.

## Constraints
Stdlib only: pathlib.  and from __future__ import annotations required; entry guarded by if __name__ == "__main__".
"""

from __future__ import annotations
from pathlib import Path


def main() -> None:
    hist_file = Path.home() / ".bash_history"
    if not hist_file.exists():
        print("~/.bash_history does not exist.")
        return
    with hist_file.open("r", encoding="utf-8", errors="ignore") as f:
        lines = f.readlines()
    seen = set()
    unique_lines = []
    histlen = len(lines)
    print(f"history length: {histlen}")
    for line in lines:
        stripped = line.rstrip("\n")
        if stripped not in seen:
            seen.add(stripped)
            unique_lines.append(line)
    with hist_file.open("w", encoding="utf-8") as f:
        f.writelines(unique_lines)
    print(f"{histlen - len(unique_lines)} lines removed")


if __name__ == "__main__":
    raise SystemExit(main())
