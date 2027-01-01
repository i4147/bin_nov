#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux script that harvests command lines from Midnight Commander's history file and appends them to the bash history.

## Goal
Extract the commands recorded under the [cmdline] section of ~/.local/share/mc/history and append the unique ones to ~/.bash_history.

## Interface
- No functions or classes; the whole logic runs under the if __name__ == "__main__" guard.
- Fixed paths: input /data/data/com.termux/files/home/.local/share/mc/history, output /data/data/com.termux/files/home/.bash_history.

## Behavior & Invariants
- Read the input as UTF-8 and splitlines. A line that strips to "[cmdline]" starts capture. From then on, append the part of each stripped line after the first "=" (split on "=" once, take the last part, then strip). The first empty line after capture begins stops the scan.
- Deduplicate the captured commands with a set, so the append order is arbitrary and not reproducible.
- Append each unique command followed by a newline to the output file in append mode with UTF-8, preserving existing history; duplicates already present in the file are not removed.
- A missing input file propagates its error uncaught; nothing is printed on success.

## Constraints
Stdlib only: pathlib.  and from __future__ import annotations required; entry guarded by if __name__ == "__main__".
"""

from __future__ import annotations
from pathlib import Path


if __name__ == "__main__":
    input_file = Path("/data/data/com.termux/files/home/.local/share/mc/history")
    output_file = Path("/data/data/com.termux/files/home/.bash_history")
    cmdline_section = []
    lines = input_file.read_text(encoding="utf8").splitlines()
    capture = False
    for line in lines:
        line = line.strip()
        if line == "[cmdline]":
            capture = True
            continue
        if capture:
            if line == "":
                break
            cleaned_line = line.split("=", 1)[-1].strip()
            cmdline_section.append(cleaned_line)
    soniq = list(set(cmdline_section))
    with output_file.open("a", encoding="utf-8") as file:
        file.writelines(cmd + "\n" for cmd in soniq)
