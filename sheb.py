#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement sheb.py, a tool that walks the current directory tree and normalizes Python file shebangs to the Termux interpreter line.

## Goal
Every Python file found under the cwd gets a shebang of the Termux env python form: files that already start with a shebang have it replaced; Python files lacking one get it inserted; nothing else is touched.

## Interface
- TARGET_SHEBANG = the string "#!/data/data/com.termux/files/usr/bin/env python" (module constant).
- is_python_file(path) -> bool: selector for candidate files.
- process_file(path) -> None: rewrites one file in place.
- traverse_directory(directory: Path) -> None: recursive driver.
Script entry: traverse_directory(Path.cwd()) directly under the main guard.

## Behavior and Invariants
- is_python_file: false for empty files and paths ending in __init__.py; true for .py suffixes; otherwise open as UTF-8 and inspect: a first line that is a shebang mentioning python makes it Python; else the first non-empty, non-comment line starting with import, from, class, or def makes it Python; otherwise false. OSError or UnicodeDecodeError yields false.
- process_file: open read-write UTF-8; if the first line starts with a shebang, replace it with TARGET_SHEBANG plus a newline, inserting a blank line after it when the following line is non-empty. Without a shebang, insert TARGET_SHEBANG and a blank line at the top only when any line starts with import, from, def, or class. Seek to zero, write back, truncate, and print <relative path> updated.
- After writing, chmod the file to mode 755 when the bin directory name appears among its path components.
- traverse_directory: os.walk the tree, skip symlinks, process each file that is_python_file accepts.

## Constraints
Shebang: Termux env python; from __future__ import annotations first. Stdlib only: os, pathlib. No argparse; operate on the cwd.

## Spec Gaps
None material; the source contains harmless no-op statements (a discarded Path construction and a duplicated shebang check) that the behavior above intentionally omits.
"""

from __future__ import annotations
import os
from pathlib import Path


TARGET_SHEBANG = "#!/data/data/com.termux/files/usr/bin/env python"


def is_python_file(path) -> bool:
    if Path(path).stat().st_size == 0 or path.endswith("__init__.py"):
        return False
    if path.endswith(".py"):
        return True
    try:
        with Path(path).open(encoding="utf-8") as f:
            first_line = f.readline().strip()
            if first_line.startswith("#!") and "python" in first_line:
                return True
            if first_line.startswith("#!") and "python" in first_line:
                return True
            f.seek(0)
            for line in f:
                line = line.strip()
                if line and not line.startswith("#"):
                    return line.startswith(("import ", "from ", "class ", "def "))
            return False
    except (OSError, UnicodeDecodeError):
        return False


def process_file(path) -> None:
    Path(path)
    with Path(path).open("r+", encoding="utf-8") as f:
        lines = f.readlines()
        if not lines:
            return
        if lines and lines[0].startswith("#!"):
            lines[0] = TARGET_SHEBANG + "\n"
            if len(lines) > 1 and lines[1].strip():
                lines.insert(1, "\n")
        else:
            has_python_code = any(line.strip().startswith(("import ", "from ", "def ", "class ")) for line in lines)
            if has_python_code:
                lines.insert(0, TARGET_SHEBANG + "\n")
                lines.insert(1, "\n")
        f.seek(0)
        f.writelines(lines)
        f.truncate()
        print(f"{os.path.relpath(path)} updated.")
    if "bin" in path.split(os.sep):
        Path(path).chmod(0o755)


def traverse_directory(directory: Path) -> None:
    for root, _, files in os.walk(directory):
        for filename in files:
            path = os.path.join(root, filename)
            if Path(path).is_symlink():
                continue
            if is_python_file(path):
                process_file(path)


if __name__ == "__main__":
    traverse_directory(Path.cwd())
