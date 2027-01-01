#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Find LICENSE-style files under the current tree and blank them (destructive).

## Goal
Scans the current directory recursively for license documents (stem starting with "license", extension .md/.txt/.rst or none), prints each match, then truncates every matched file to empty. Intended for stripping license files out of vendored projects. No arguments or flags.

## Interface
- EXT: module constant, the accepted extension list [".md", ".txt", ".rst"]; extensions are compared lowercase.
- find_license_files() -> None: performs the scan, report, and truncation.
Entry: the main guard calls find_license_files(); exit status 0.

## Behavior
- Enumerate files with dh.get_files(".") (recursive).
- Skip symlinks; only regular files are considered.
- A file matches when its name-without-extension, lowercased, starts with "license" AND its extension, lowercased, is in EXT or the file has no extension at all.
- Print "{stem} {ext}" for each match as it is found (stem from dh.get_fname, extension from dh.get_ext; a missing extension prints as an empty second field).
- After the scan print "Found {N} license files" with N the number of matches, then write an empty string (UTF-8) to each matched path, destroying its content. Match order follows get_files.

## Constraints
- stdlib: pathlib. External: dh.get_files(root) -> recursive list of Path objects; dh.get_fname(path) -> filename without its extension; dh.get_ext(path) -> extension including the leading dot, empty string when absent.
- shebang "#!/data/data/com.termux/files/usr/bin/env python"; "from __future__ import annotations".
"""

from __future__ import annotations
from pathlib import Path

import dh


EXT = [".md", ".txt", ".rst"]


def find_license_files() -> None:
    lf = []
    allfiles = dh.get_files(".")
    for file in allfiles:
        if Path(file).is_symlink():
            continue
        if Path(file).is_file():
            fn = str(dh.get_fname(file))
            ext = str(dh.get_ext(file))
            if fn.lower().startswith("license") and (ext.lower() in EXT or not ext):
                print(fn, ext)
                lf.append(file)
    print(f"Found {len(lf)} license files")
    for path in lf:
        Path(path).write_text("", encoding="utf-8")


if __name__ == "__main__":
    find_license_files()
