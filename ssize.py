#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: List the entries of the current directory sorted by size, with a color-highlighted total.

## Goal
Non-recursive size survey of the cwd: every immediate entry (symlinks excluded) gets its byte size, the list is printed sorted ascending with human-readable sizes wrapped in ANSI styling, and a grand total is printed at the end.

## Interface
- total: module-level int accumulator, starting at 0; it grows by the size of every counted entry and persists across calls within a process.
- list_and_sort_by_size(path: Path = Path()) -> list: returns dicts with keys "name" (entry name) and "size" (int bytes), sorted ascending by size; the default Path() denotes the current directory. Mutates the global total.
Entry: the main guard calls it with no argument and prints the results.

## Behavior
- Iterate path.glob("*") (non-recursive, hidden entries included); skip symlinks.
- size = dh.gsz(p) per entry (byte size; directories are sized recursively by gsz) and added to total.
- Sort the item dicts ascending by the "size" key using operator.itemgetter.
- Per entry print: the name, then " : ", then ESC [ 5 ; 9 6 m (SGR blink plus bright cyan), a space, dh.fsz(size) (human-formatted), then ESC [ 0 m (reset).
- Then print an empty line followed by "total:" immediately followed by ESC [ 5 ; 9 4 m (blink plus bright blue), a space, dh.fsz(total), and ESC [ 0 m.
- With a single call, total is the sum over all cwd entries.

## Constraints
- stdlib: operator, pathlib. External: dh.gsz(path) -> int byte size; dh.fsz(n) -> human-readable size string.
- shebang "#!/data/data/com.termux/files/usr/bin/env python"; "from __future__ import annotations".
"""

from __future__ import annotations
import operator
from pathlib import Path

from dh import fsz, gsz


total = 0


def list_and_sort_by_size(path: Path = Path()):
    items = []
    global total
    for p in path.glob("*"):
        if p.is_symlink():
            continue
        size = gsz(p)
        total += size
        items.append({"name": p.name, "size": size})
    items.sort(key=operator.itemgetter("size"), reverse=False)
    return items


if __name__ == "__main__":
    data = list_and_sort_by_size()
    for k in data:
        print(f"{k['name']} : \x1b[5;96m {fsz(k['size'])}\x1b[0m")
    print(f"\ntotal:\x1b[5;94m {fsz(total)}\x1b[0m")
