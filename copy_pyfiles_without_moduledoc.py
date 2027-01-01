#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Move every top-level .py file that lacks a module docstring out of the current directory into ~/tmp/notannotated.

## Interface
- def has_module_docstring(path: Path) -> bool: read the file as UTF-8; text starting with a shebang is undocumented by definition; otherwise the file is documented only when the stripped text starts with a triple-quote token (either quote style).
- def main() -> None. Entry: raise SystemExit(main()).

## Behavior
Destination is Path.home() / "tmp" / "notannotated", created with parents. Despite the module name, files are moved (shutil.move), not copied. Iterate sorted(top-level *.py paths, reverse order); skip anything that is not a regular file. Undocumented files are moved under the same name and reported with "moved: {src} -> {dest}"; documented files stay put. A collision with an existing destination file is not special-cased (the shutil.move failure propagates). No CLI arguments; the source directory is always the current directory.

## Constraints
; from __future__ import annotations; stdlib pathlib, shutil, typing (the TYPE_CHECKING import is retained). The module keeps a docstring describing the behavior and usage, noting that files are moved rather than copied.
"""

from __future__ import annotations
from pathlib import Path
import shutil
from typing import TYPE_CHECKING


def has_module_docstring(path: Path) -> bool:
    code = path.read_text(encoding="utf-8")
    if not code.startswith("#!"):
        s = code.lstrip()
        return s.startswith(('"""', "'''"))
    else:
        return False


def main() -> None:

    source_dir = Path()
    dest_dir = Path.home() / "tmp" / "notannotated"
    dest_dir.mkdir(parents=True, exist_ok=True)
    for py_file in sorted(source_dir.glob("*.py"), reverse=True):
        if not py_file.is_file():
            continue
        if not has_module_docstring(py_file):
            dest = dest_dir / py_file.name
            shutil.move(py_file, dest)
            print(f"moved: {py_file} -> {dest}")


if __name__ == "__main__":
    raise SystemExit(main())
