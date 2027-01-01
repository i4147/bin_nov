#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI script that moves a script file into ~/sbin, deduplicating identical targets by hash.

## Goal
Install a file into the sbin directory under its own name; when a file with that name already exists, compare SHA-256 hashes to decide between deduplication and replacement.

## Interface
- Module constants CHUNK_SIZE = 32768 and dest = Path.home() / "sbin".
- def get_sha256(path: str | Path) -> str: stream the file in CHUNK_SIZE binary chunks through hashlib.sha256 and return the hexdigest.
- def main() -> None; CLI takes one positional: the source path (sys.argv[1]).

## Behavior & Invariants
- Target path: dest / fn.name; the sbin directory is not created by this module.
- Target absent: move the source with fn.rename(dest_path).
- Target present: print "target exists"; when the hashes match, print "the target hash and source are equal", delete the source, and exit with status 1.
- When the hashes differ, rename the source over the target (POSIX rename replaces an existing file).
- Hashing is chunked so large files stay memory-light; a missing source propagates its error uncaught.

## Constraints
Stdlib: hashlib (sha256), pathlib, sys.  and from __future__ import annotations required; entry guarded by if __name__ == "__main__".
"""

from __future__ import annotations
from hashlib import sha256
from pathlib import Path
import sys


CHUNK_SIZE = 32768
dest = Path.home() / "sbin"


def get_sha256(path: str | Path) -> str:
    path = Path(path)
    h = sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(CHUNK_SIZE), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> None:
    fn = Path(sys.argv[1])
    dest_path = dest / fn.name
    if dest_path.exists():
        print("target exists")
        if get_sha256(dest_path) == get_sha256(fn):
            print("the target hash and source are equal")
            fn.unlink()
            sys.exit(1)
    fn.rename(dest_path)


if __name__ == "__main__":
    raise SystemExit(main())
