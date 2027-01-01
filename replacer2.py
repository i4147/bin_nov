#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Replace an exact text snippet in every .py file of the current directory, interpreting escape sequences in the arguments.

## Interface
- replace_in_file(path: Path, old_text: str, new_text: str) -> bool: reads the file utf-8; when old_text is absent returns False without writing; otherwise replaces every occurrence and rewrites the file, returning True. Any exception prints "Error processing {path}: {e}" and returns False (never raises).
- main() -> None. Entry: raise SystemExit(main()).

## Behavior & Invariants
- CLI: exactly two positional arguments, old_text then new_text. Wrong count prints the usage block "python replacer.py <old_text> <new_text>" plus an example with embedded newline escape sequences and exits 1.
- Both arguments are passed through .encode().decode("unicode_escape") so shell-supplied sequences like backslash-n and backslash-t become real newline and tab characters before matching.
- Targets: non-recursive glob "*.py" of the current directory. None found prints "No Python files found in current directory." and exits 0.
- Progress output: "Found {n} Python file(s)", the repr of the old and new text, a 40-dash separator; per file either "✓ Modified: {file}" or "  Skipped: {file} (no match)"; then a separator and "Done! Modified {n} file(s)." Exit code 0.

## Constraints
Stdlib only: __future__ annotations, pathlib, sys. Termux shebang.

## Known Issues
The source had a stray underscore statement at module level after the main guard, raising NameError (exit code 1) after every successful run; the fixed module omits it. Entry line also double-wrapped main in SystemExit; fixed entry exits 0 on success.
"""

from __future__ import annotations
from pathlib import Path
import sys


def replace_in_file(path: Path, old_text: str, new_text: str) -> bool:
    try:
        with open(path, encoding="utf-8") as f:
            content = f.read()
        if old_text not in content:
            return False
        new_content = content.replace(old_text, new_text)
        with open(path, "w", encoding="utf-8") as f:
            f.write(new_content)
        return True
    except Exception as e:
        print(f"Error processing {path}: {e}")
        return False


def main() -> None:
    if len(sys.argv) != 3:
        print("Usage: python replacer.py <old_text> <new_text>")
        print("\nExample:")
        print('python replacer.py "    try:\\n    path=Path(path)" "    path=Path(path)\\n    try:"')
        sys.exit(1)
    old_text = sys.argv[1]
    new_text = sys.argv[2]
    old_text = old_text.encode().decode("unicode_escape")
    new_text = new_text.encode().decode("unicode_escape")
    cwd = Path(".")
    py_files = list(cwd.glob("*.py"))
    if not py_files:
        print("No Python files found in current directory.")
        sys.exit(0)
    print(f"Found {len(py_files)} Python file(s)")
    print(f"Replacing: {old_text!r}")
    print(f"With:      {new_text!r}")
    print("-" * 40)
    modified_count = 0
    for py_file in py_files:
        if replace_in_file(py_file, old_text, new_text):
            print(f"✓ Modified: {py_file}")
            modified_count += 1
        else:
            print(f"  Skipped: {py_file} (no match)")
    print("-" * 40)
    print(f"Done! Modified {modified_count} file(s).")


if __name__ == "__main__":
    raise SystemExit(main())
_
