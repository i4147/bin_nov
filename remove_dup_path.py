#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement remove_dup_path.py, a one-shot Termux script that de-duplicates a fixed PATH string and re-exports it through the user's .bashrc.

## Goal
Take an embedded PATH value (a colon-separated list of Termux directories: pyenv shims and bin, ~/bin, ~/bashbin, cargo bin, npm-global bin, node_modules .bin, Termux usr/bin, ~/.local/bin, ~/sbin, nvim mason bin, usr/local/bin), remove duplicate entries, report on them, and append an export line to ~/.bashrc.

## Interface
No functions or module constants; all logic lives inside the "__main__" guard. ; from __future__ import annotations; stdlib pathlib only.

## Behavior
- Split the PATH value on colons into entries.
- Print "dup found" when duplicates exist; print the entry count and the de-duplicated count.
- Print all entries sorted, then a separator line of forty dashes, then the sorted unique entries.
- Append to Path.home() / ".bashrc": an empty line, then export PATH="{deduplicated entries joined by colons}" quoted exactly like that.

## Known Issues
The source de-duplicates with set(), which (a) makes the exported PATH order nondeterministic and (b) makes the dup check compare a list against a set-derived list, so "dup found" prints even when there are no duplicates. Correct behavior: de-duplicate preserving first-seen order, and detect duplicates by comparing counts (or as sets), so "dup found" prints only when real duplicates exist.
"""

from __future__ import annotations
from pathlib import Path


if __name__ == "__main__":
    path = "/data/data/com.termux/files/home/.pyenv/shims:/data/data/com.termux/files/home/.pyenv/bin:/data/data/com.termux/files/home/bin:/data/data/com.termux/files/home/bashbin:/data/data/com.termux/files/home/.cargo/bin:/data/data/com.termux/files/home/.npm-global/bin:/data/data/com.termux/files/usr/lib/node_modules/.bin:/data/data/com.termux/files/usr/bin:/data/data/com.termux/files/home/.local/bin:/data/data/com.termux/files/home/sbin:/data/data/com.termux/files/home/.pyenv/bin:/data/data/com.termux/files/home/.local/share/nvim/mason/bin:/data/data/com.termux/files/usr/local/bin"
    entries = path.split(":")
    dduped = list(set(entries))
    if dduped != entries:
        print("dup found")
    print(len(entries))
    print(len(dduped))
    for k in sorted(entries):
        print(k)
    print("-" * 40)
    for k in sorted(dduped):
        print(k)
    bashrc = Path.home() / ".bashrc"
    new_path = ":".join(dduped)
    with open(bashrc, "a") as f:
        f.write(f'\nexport PATH="{new_path}"\n')
