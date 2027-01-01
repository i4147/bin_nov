#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Delete every *.bak file under the current directory, printing each as it goes.

## Goal
Walks the whole tree below the cwd, prints the path of each backup file relative to the cwd, and unlinks it immediately. No confirmation prompt, no arguments, no flags. Importing the module does nothing.

## Interface
No functions; script contract only. argv is ignored entirely. Output: one relative path per deleted file, in os.walk order, and nothing else.

## Behavior
- os.walk from Path.cwd(), covering all subdirectories recursively.
- A candidate must satisfy both: path.name ends with ".bak" (case-sensitive, exact suffix) and path.is_file() is true.
- For each candidate print path.relative_to(cwd), then remove it with path.unlink().
- Directories named *.bak are never removed because of the is_file check; symlinks pointing to files count as files and are unlinked (the link itself is removed).
- Removal failures (permissions and the like) raise and abort the remaining walk; nothing is caught.
- An empty tree simply produces no output; normal completion exits with status 0.

## Constraints
- stdlib only: os, pathlib.
- shebang "#!/data/data/com.termux/files/usr/bin/env python"; "from __future__ import annotations".
"""

from __future__ import annotations
import os
from pathlib import Path


if __name__ == "__main__":
    cwd = Path.cwd()
    for r, _d, files in os.walk(cwd):
        for file in files:
            path = Path(r) / file
            if path.is_file() and path.name.endswith(".bak"):
                print(path.relative_to(cwd))
                path.unlink()
