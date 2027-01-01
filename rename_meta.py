#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Harvest package metadata files into a fixed collection directory, named from their Name and Version fields.

## Goal
Find files named METADATA or with a .metadata suffix under the current directory, read their package name and version from fixed line positions, and copy each into /data/data/com.termux/files/home/tmp/metadata as {name}-{version}.metadata or {name}.metadata, avoiding clobbering.

## Interface
- OUT_PATH = Path("/data/data/com.termux/files/home/tmp/metadata") (module constant).
- process_file(path: Path) -> bool | None: nonexistent path returns False. Read utf-8; line 2 (index 1) supplies the name and line 3 (index 2) the version: when the lowercased stripped line starts with "name:" or "version:", the remainder is the value. Both present: target OUT_PATH/{name}-{version}.metadata, cprint green "{outfn} created.". Name only: target {name}.metadata, cprint yellow. Neither: cprint cyan "no data{path}" then prompt the terminal with input("what u wanna do?"). When the target exists, dh.unique_path(target) supplies a non-colliding path before writing the full original content.
- main() -> None: via dh.get_files(cwd), process only files whose name is METADATA or suffix is .metadata. Entry: raise SystemExit(main()).

## Behavior & Invariants
- The copy preserves the original content byte-for-byte as text; the source file is never modified or deleted.
- dh helpers used: get_files(root) (recursive file list), unique_path(path) (first non-existing variant), cprint(text, color=...).

## Constraints
Stdlib: __future__ annotations, pathlib. Third-party: dh only. Termux shebang.

## Known Issues
Source indexed lines 1 and 2 unconditionally, crashing (IndexError) on files with fewer than three lines; correct behavior treats short files as having no name or version data (the cyan no-data branch).
"""

from __future__ import annotations
from pathlib import Path

from dh import cprint, get_files, unique_path


OUT_PATH = Path("/data/data/com.termux/files/home/tmp/metadata")


def process_file(path: Path) -> bool | None:
    pkgname = ""
    path = Path(path)
    pkgversion = ""
    if not path.exists():
        return False
    content = path.read_text(encoding="utf-8")
    lines = content.splitlines()
    line1 = lines[1]
    line2 = lines[2]
    striped1 = line1.lower().strip()
    striped2 = line2.lower().strip()
    if striped1.startswith("name:"):
        pkgname = striped1.replace("name:", "").lstrip()
    if striped2.startswith("version:"):
        pkgversion = striped2.replace("version:", "").lstrip()
    if pkgversion and pkgname:
        outfn = Path(pkgname + "-" + pkgversion + ".metadata")
        outpath = OUT_PATH / outfn
        if outpath.exists():
            outpath = unique_path(outpath)
        outpath.write_text(content, encoding="utf-8")
        cprint(f"{outfn} created.", "green")
    elif pkgname and (not pkgversion):
        outfn = Path(pkgname + ".metadata")
        outpath = OUT_PATH / outfn
        content = path.read_text(encoding="utf-8")
        if outpath.exists():
            outpath = unique_path(outpath)
        content = path.read_text(encoding="utf-8")
        outpath.write_text(content, encoding="utf-8")
        cprint(f"{outfn} created.", color="yellow")
    elif not pkgname and (not pkgversion):
        cprint(f"no data{path}", color="cyan")
        input("what u wanna do?")
    return None


def main() -> None:
    cwd = Path.cwd()
    for path in get_files(cwd):
        if path.is_file() and (path.name == "METADATA" or path.suffix == ".metadata"):
            process_file(path)


if __name__ == "__main__":
    raise SystemExit(main())
