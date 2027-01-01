#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement group_by_size.py, a CLI tool that groups the subdirectories of the current directory into N size-balanced group folders using greedy packing.

## Interface
Shebang `#!/data/data/com.termux/files/usr/bin/env python`, `from __future__ import annotations`, docstring documenting usage `group_by_size [-n PARTS]` with default 3; stdlib argparse/pathlib/shutil/typing plus `from dh import gsz` — dh is a device-side helper lib; here `gsz(path)` returns the total recursive byte size of a directory.

Function:
- `folderize_directories(n_parts: int) -> None`. Collect direct subdirectories of the cwd, excluding names starting with group_ (so prior runs are not re-packed). With none, print `No subdirectories found in the current directory.` and return. Otherwise print `Found <N> subdirectories. Calculating sizes...`, measure each with gsz, and print one line per subdir ` - <name>: <size in MB, 2 decimals> MB`. Sort by size descending; create n_parts bins each tracking accumulated size and items; assign each subdir in order to the bin with the smallest current size (greedy LPT). For each bin index starting at 1: mkdir group_<i> with exist_ok, print a blank line, `--- group_<i> (Total Size: <MB 2 decimals> MB) ---`, then for each item print `Moving '<name>' -> 'group_<i>/'` and shutil.move it inside, keeping its name. Finish printing a blank line and `Folderization complete successfully!`.

## Behavior
argparse: description "Group top-level subdirectories into N parts by similar size."; flag `-n/--parts` type int default 3, help "Number of parts/groups to create (default: 3)". Entry: main guard parses args and calls folderize_directories(args.parts).
"""

from __future__ import annotations
import argparse
from pathlib import Path
import shutil
from typing import TYPE_CHECKING, Any

from dh import gsz


def folderize_directories(n_parts: int) -> None:

    current_dir = Path()
    subdirs = [p for p in current_dir.iterdir() if p.is_dir() and not p.name.startswith("group_")]
    if not subdirs:
        print("No subdirectories found in the current directory.")
        return
    print(f"Found {len(subdirs)} subdirectories. Calculating sizes...")
    dir_sizes = {}
    for subdir in subdirs:
        size = gsz(subdir)
        dir_sizes[subdir] = size
        print(f" - {subdir.name}: {size / (1024 * 1024):.2f} MB")
    sorted_subdirs = sorted(subdirs, key=lambda x: dir_sizes[x], reverse=True)
    bins: list[dict[str, Any]] = [{"size": 0, "items": []} for _ in range(n_parts)]
    for subdir in sorted_subdirs:
        min_bin = min(bins, key=lambda b: b["size"])
        min_bin["items"].append(subdir)
        min_bin["size"] += dir_sizes[subdir]
    for i, b in enumerate(bins, start=1):
        group_name = f"group_{i}"
        group_path = current_dir / group_name
        group_path.mkdir(exist_ok=True)
        print(f"\n--- {group_name} (Total Size: {b['size'] / (1024 * 1024):.2f} MB) ---")
        for subdir in b["items"]:
            dest_path = group_path / subdir.name
            print(f"Moving '{subdir.name}' -> '{group_name}/'")
            shutil.move(str(subdir), str(dest_path))
    print("\nFolderization complete successfully!")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Group top-level subdirectories into N parts by similar size.")
    parser.add_argument("-n", "--parts", type=int, default=3, help="Number of parts/groups to create (default: 3)")
    args = parser.parse_args()
    folderize_directories(args.parts)
