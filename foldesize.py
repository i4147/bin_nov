#!/data/data/com.termux/files/usr/bin/env python
"""
Distribute current-directory items into N size-balanced folders named by size range.

"""

from __future__ import annotations
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path
import re


SKIP: set[str] = {".git", ".gitignore"}
RANGE_RE = re.compile(r"^(empty(_\d+)?|\d+(?:\.\d+)?[a-z]+-\d+(?:\.\d+)?[a-z]+(_\d+)?)$")


def chunk_label(sizes: list[int], first: bool) -> str:
    from dh import fsz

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
    from dh import fsz
    from dh import gsz
    from pathlib import Path
    import shutil
    import sys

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
