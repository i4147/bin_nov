#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement rmpyc_entries.py, a Termux script that prunes junk lines from installed distributions' RECORD manifests.

## Goal
For every *.dist-info directory in the active site-packages, remove bytecode-cache and license-related entries from its RECORD file so those files are no longer tracked.

## Interface
- clean_record_file(record_path: Path) -> None: read UTF-8 and splitlines; drop any line containing ".pyc"; drop lines containing "licenses" (case-sensitive); drop lines containing "license.md" or "license.txt" case-insensitively; rewrite the file UTF-8 with the remaining lines joined by newlines plus one trailing newline; print "{record file name} in {parent directory name} cleaned".
- remove_pyc_entries() -> None: site_packages = Path(sysconfig.get_paths()["purelib"]); for each *.dist-info directory there, if its RECORD file exists, clean it.
- "__main__": run remove_pyc_entries() then print "Removed .pyc references from all RECORD files."
- ; from __future__ import annotations; stdlib pathlib and sysconfig only.

## Behavior
Lines are only dropped, never reordered; an empty result leaves a file containing just a newline. Dist-info directories without a RECORD are skipped silently. Takes no arguments and always operates on the interpreter's own environment.
"""

from __future__ import annotations
from pathlib import Path
import sysconfig


def clean_record_file(record_path: Path) -> None:
    lines = record_path.read_text(encoding="utf-8").splitlines()
    cleaned = [line for line in lines if ".pyc" not in line]
    cleaned = [line for line in cleaned if "licenses" not in line]
    cleaned = [line for line in cleaned if "license.md" not in line.lower()]
    cleaned = [line for line in cleaned if "license.txt" not in line.lower()]
    record_path.write_text("\n".join(cleaned) + "\n", encoding="utf-8")
    print(f"{record_path.name} in {record_path.parent.name} cleaned")


def remove_pyc_entries() -> None:
    site_packages = Path(sysconfig.get_paths()["purelib"])
    for dist_info in site_packages.glob("*.dist-info"):
        record = dist_info / "RECORD"
        if record.exists():
            clean_record_file(record)


if __name__ == "__main__":
    remove_pyc_entries()
    print("Removed .pyc references from all RECORD files.")
