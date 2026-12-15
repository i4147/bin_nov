#!/data/data/com.termux/files/usr/bin/env python

"""Report Python file names that appear more than once across ~/bin and ~/.local/bin."""

from __future__ import annotations

import multiprocessing as mp
from collections import defaultdict
from pathlib import Path

ROOTS: tuple[Path, ...] = (Path.home() / "bin", Path.home() / ".local" / "bin")
SKIP_NAMES: frozenset[str] = frozenset({".git"})
SUFFIX: str = ".py"
WORKERS: int = 4


def scan_root(root: Path) -> list[tuple[str, str]]:
    """Walk one root and return (file name, full path) pairs for .py files only."""
    from loguru import logger

    found: list[tuple[str, str]] = []
    if not root.is_dir() or root.is_symlink():
        logger.warning("Skipping missing or symlinked root: {}", root)
        return found

    for dirpath, dirnames, filenames in root.walk():
        # Prune in place: do not descend into .git or symlinked directories.
        dirnames[:] = [d for d in dirnames if d not in SKIP_NAMES and not (dirpath / d).is_symlink()]
        for name in filenames:
            if name in SKIP_NAMES or not name.endswith(SUFFIX):
                continue
            path = dirpath / name
            if path.is_symlink() or not path.is_file():
                continue
            found.append((name, str(path)))

    logger.debug("{} .py files scanned under {}", len(found), root)
    return found


def find_duplicates(roots: tuple[Path, ...]) -> dict[str, list[str]]:
    """Return {file name: [paths]} for .py names occurring more than once."""

    index: defaultdict[str, list[str]] = defaultdict(list)
    with mp.Pool(WORKERS) as pool:
        for batch in pool.imap_unordered(scan_root, roots):
            for name, path in batch:
                index[name].append(path)
    return {name: sorted(paths) for name, paths in index.items() if len(paths) > 1}


def main() -> None:
    from loguru import logger

    duplicates = find_duplicates(ROOTS)
    if not duplicates:
        logger.success("No duplicate .py file names found.")
        return

    home = Path.home()
    logger.info("{} duplicate .py name(s) found", len(duplicates))
    for name in sorted(duplicates):
        print(f"{name} ({len(duplicates[name])} copies)")
        for path in duplicates[name]:
            print(f"  {Path(path).relative_to(home)}")


if __name__ == "__main__":
    raise SystemExit(main())
