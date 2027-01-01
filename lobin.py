#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Report Python file names that appear more than once across ~/bin and ~/.local/bin.

## Goal
Termux housekeeping tool. Compares the top-level .py file names of ~/bin and ~/.local/bin and lists the names present in both, so duplicates can be pruned. Non-recursive: only direct *.py glob matches in each directory. No arguments or flags.

## Interface
- SKIP_DIRS: module-level constant, a frozenset containing ".git"; declared for future use but not used by the current logic. Keep it as part of the module surface.
- main() -> None: performs the comparison and all printing.
Entry: the main guard runs raise SystemExit(main()); main returns None so the exit status is 0.

## Behavior
- hbin = names of (Path.home() / "bin").glob("*.py"); lbin = the same for (Path.home() / ".local/bin").glob("*.py").
- Print the counts line "~/bin : {len(hbin)}  ~/.local/bin : {len(lbin)}" (two spaces between the two count fields).
- Duplicate names are those in hbin that also appear in lbin, reported in hbin's order.
- If any duplicates: print "  - {name}" (two-space indent) for each; otherwise print "no dups".
- Either directory being missing behaves as empty (glob over a nonexistent directory yields nothing) and is not an error.

## Constraints
- stdlib: collections, pathlib. Third-party: loguru — the module imports from loguru import logger although logger is unused by the logic; the dependency must remain importable.
- shebang "#!/data/data/com.termux/files/usr/bin/env python"; "from __future__ import annotations".
"""

from __future__ import annotations
from collections import defaultdict
from pathlib import Path

from loguru import logger


SKIP_DIRS: frozenset[str] = frozenset({".git"})


def main() -> None:

    hbin = [p.name for p in (Path.home() / "bin").glob("*.py")]
    lbin = [p.name for p in (Path.home() / ".local/bin").glob("*.py")]

    print(f"~/bin : {len(hbin)}  ~/.local/bin : {len(lbin)}")
    comm = [p for p in hbin if p in lbin]

    if comm:
        for k in comm:
            print(f"  - {k}")
    else:
        print("no dups")


if __name__ == "__main__":
    raise SystemExit(main())
