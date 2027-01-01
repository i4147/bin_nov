#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Clean .dist-info RECORD files in the current directory, dropping references to dist-info files outside a fixed allowlist.

## Interface
- ALLOWED_DIST_INFO_FILES = {"METADATA", "RECORD", "WHEEL", "entry_points.txt", "top_level.txt"} (module constant).
- def clean_records(): perform the scan.
- def main(): calls clean_records. Entry: raise SystemExit(main()).

## Behavior
- For every *.dist-info directory directly in the current directory that contains a RECORD file: read it (default encoding), split into lines, and filter.
- Each line's first comma-separated field is an installed path. Blank lines are dropped. When any part of the path ends with .dist-info and the file name is not in the allowlist, the line is dropped and "Removed dist-info reference: {path}" is printed; every other line is kept.
- Rewrite the RECORD as the kept lines joined by newlines, plus a trailing newline only when at least one line was kept (a fully emptied RECORD has no trailing newline), then print "record file in {parent dir name} cleaned.".
- dist-info directories without a RECORD are ignored; no other files are touched. Exit 0.

## Constraints
; from __future__ import annotations; stdlib pathlib only.
"""

from __future__ import annotations
from pathlib import Path


ALLOWED_DIST_INFO_FILES = {"METADATA", "RECORD", "WHEEL", "entry_points.txt", "top_level.txt"}


def clean_records():
    for dist_info in Path(".").glob("*.dist-info"):
        record_file = dist_info / "RECORD"
        if record_file.exists():
            lines = record_file.read_text().splitlines()
            filtered = []
            for line in lines:
                if not line.strip():
                    continue
                parts = line.split(",")
                path = parts[0]
                path_obj = Path(path)
                is_in_dist_info = any(part.endswith(".dist-info") for part in path_obj.parts)
                if is_in_dist_info and path_obj.name not in ALLOWED_DIST_INFO_FILES:
                    print(f"Removed dist-info reference: {path}")
                    continue
                filtered.append(line)
            record_file.write_text("\n".join(filtered) + ("\n" if filtered else ""))
            print(f"record file in {record_file.parent.name} cleaned.")


def main():
    clean_records()


if __name__ == "__main__":
    raise SystemExit(main())
