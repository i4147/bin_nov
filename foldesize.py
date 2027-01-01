#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement foldesize.py, a CLI tool that distributes the current directory's items into N folders named by size range, so each folder holds a roughly equal share of items ordered by size.

## Interface
Shebang `#!/data/data/com.termux/files/usr/bin/env python`, `from __future__ import annotations`, docstring stating the purpose; stdlib pathlib/re/shutil/sys/typing plus `from dh import fsz, gsz` — dh is a device-side helper lib; `fsz(n)` formats a byte count as a human-readable size string and `gsz(path)` returns a path's total recursive size in bytes.

Constants: `SKIP` = {".git", ".gitignore"}; `RANGE_RE` — compiled regex that matches folder names already produced by this tool (either `empty`, `empty_<digits>`, or a range label like `1.5MB-2MB` optionally suffixed with `_<digits>`, where each bound is an optional decimal number followed by lowercase letters).

Functions:
- `chunk_label(sizes: list[int], first: bool) -> str` — `empty` for no items; otherwise `<fsz(low)>-<fsz(max)>` where low is 0 for the first chunk and min(sizes) otherwise.
- `make_unique(labels: list[str]) -> list[str]` — second and later occurrences of a label get a `_<n>` counter suffix (n starts at 2).
- `main() -> None`.

## Behavior
CLI: exactly one argument else print `Usage: <argv0> N` to stderr and exit 1; N must parse as an integer (`N must be an integer`) and be at least 1 (`N must be >= 1`), exiting 1 otherwise. Collect (name, gsz size) for every direct child of the cwd whose name is not in SKIP and does not already look like a size-range folder per RANGE_RE. With nothing to do print `Nothing to move.` Sort by size ascending and split into N chunks: when items are fewer than or equal to N each gets its own chunk, otherwise distribute by index times N over the item count. Name chunks with chunk_label/make_unique, mkdir each with exist_ok, move every item into its label folder printing `<name>  ->  <label>` (two spaces around the arrow), then print a blank line, `Summary:`, and per folder `  <label>: <fsz(total bytes) right-aligned to 10>  (<k> item(s))`. Entry: main guard `raise SystemExit(main())`.
"""

from __future__ import annotations
from pathlib import Path
import re
import shutil
import sys
from typing import TYPE_CHECKING

from dh import fsz, gsz


SKIP: set[str] = {".git", ".gitignore"}
RANGE_RE = re.compile(r"^(empty(_\d+)?|\d+(?:\.\d+)?[a-z]+-\d+(?:\.\d+)?[a-z]+(_\d+)?)$")


def chunk_label(sizes: list[int], first: bool) -> str:

    if not sizes:
        return "empty"
    lo = 0 if first else min(sizes)
    return f"{fsz(lo)}-{fsz(max(sizes))}"


def make_unique(labels: list[str]) -> list[str]:
    seen: dict[str, int] = {}
    result: list[str] = []
    for label in labels:
        count = seen.get(label, 0) + 1
        seen[label] = count
        result.append(label if count == 1 else f"{label}_{count}")
    return result


def main() -> None:

    if len(sys.argv) != 2:
        print(f"Usage: {sys.argv[0]} N", file=sys.stderr)
        sys.exit(1)
    try:
        n = int(sys.argv[1])
    except ValueError:
        print("N must be an integer", file=sys.stderr)
        sys.exit(1)
    if n < 1:
        print("N must be >= 1", file=sys.stderr)
        sys.exit(1)

    cwd = Path.cwd()
    items: list[tuple[str, int]] = [
        (p.name, gsz(p)) for p in cwd.iterdir() if p.name not in SKIP and not RANGE_RE.match(p.name)
    ]

    if not items:
        print("Nothing to move.")
        return

    items.sort(key=lambda x: x[1])
    m = len(items)

    chunks: list[list[tuple[str, int]]] = [[] for _ in range(n)]
    for idx, item in enumerate(items):
        chunk_idx = idx if m <= n else idx * n // m
        chunks[chunk_idx].append(item)

    labels = make_unique([chunk_label([s for _, s in chunk], first=(i == 0)) for i, chunk in enumerate(chunks)])

    for label in labels:
        (cwd / label).mkdir(exist_ok=True)

    for label, chunk in zip(labels, chunks):
        for name, _ in chunk:
            shutil.move(str(cwd / name), str(cwd / label / name))
            print(f"{name}  ->  {label}")

    print("\nSummary:")
    for label, chunk in zip(labels, chunks):
        total = sum(s for _, s in chunk)
        print(f"  {label}: {fsz(total):>10}  ({len(chunk)} item(s))")


if __name__ == "__main__":
    raise SystemExit(main())
