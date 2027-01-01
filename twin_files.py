#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Delete .txt files that have a same-named .json sibling; dry run by default, -w to really delete.

## Interface
- def remove_second_if_first_exists(root: Path, dry_run: bool = True) -> None.
- argparse: description "Remove .txt files if a .json file with the same name exists."; one flag -w/--write with action store_true and help "Actually delete files (default is dry run)."; no positional arguments.
Entry: remove_second_if_first_exists(Path.cwd(), dry_run=not args.write). Exit 0.

## Behavior
- For every *.json directly in root (top-level glob, not recursive): the counterpart is the same path with suffix .txt. When the counterpart exists, print "[MATCH] {json}  ->  {txt}" and count it as checked.
- Dry run (default): print "[DRY RUN] Would remove {txt}"; nothing is deleted.
- Write mode: unlink the .txt and print "[REMOVED] {txt}", counting it; a failed removal prints "[ERROR] Could not remove {txt}: {e}" and the run continues.
- Summary always printed at the end: a line "--- Summary ---", then "Checked: {n}", then in write mode "Removed: {removed}" or in dry-run mode "Dry run only. No files removed.".

## Constraints
; from __future__ import annotations; stdlib argparse, pathlib only. The function must remain importable with an explicit root and dry_run flag.
"""

from __future__ import annotations
import argparse
from pathlib import Path


def remove_second_if_first_exists(root: Path, dry_run: bool = True) -> None:
    removed = 0
    checked = 0
    for json_path in root.glob("*.json"):
        checked += 1
        txt_path = json_path.with_suffix(".txt")
        if txt_path.exists():
            print(f"[MATCH] {json_path}  ->  {txt_path}")
            if not dry_run:
                try:
                    txt_path.unlink()
                    print(f"[REMOVED] {txt_path}")
                    removed += 1
                except Exception as e:
                    print(f"[ERROR] Could not remove {txt_path}: {e}")
            else:
                print(f"[DRY RUN] Would remove {txt_path}")
    print("\n--- Summary ---")
    print(f"Checked: {checked}")
    print(f"Removed: {removed}" if not dry_run else "Dry run only. No files removed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Remove .txt files if a .json file with the same name exists.")
    parser.add_argument("-w", "--write", action="store_true", help="Actually delete files (default is dry run).")
    args = parser.parse_args()
    cwd = Path.cwd()
    remove_second_if_first_exists(cwd, dry_run=not args.write)
