#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement cleanhash.py, a CLI tool that strips trailing hash (comment) lines from text files of various config/script extensions, in place, reporting a total.

## Interface
Shebang `#!/data/data/com.termux/files/usr/bin/env python`, `from __future__ import annotations`; stdlib pathlib/sys plus device-side helper libs: `from dh import should_skip` (predicate over file paths returning True when the path should be excluded, e.g. ignored or binary paths) and `from fastwalk import walk_files` — `walk_files(root)` recursively yields file paths under root.

Constant `EXT`: set of extensions to process: .zsh, .fish, .csh, .ksh, .yaml, .yml, .toml, .ps1, .psm1, .awk, .sed, .gnuplot, .cfg, .conf, .ini, .gitignore, .dockerignore, .editorconfig, .env, .flake8, .pylintrc.

Functions:
- `get_files(root_dir)` — generator of walk_files paths that should_skip rejects and whose suffix is in EXT.
- `strip_comments(line)` — returns (cleaned line, number of comments removed). Lines starting with a hash-bang pass through untouched. Otherwise scan for the first hash character outside single and double quotes (quote state toggles on unpaired quote characters); when found, return the text before it with trailing whitespace stripped plus a newline, counted as 1; when not found return the line unchanged, counted 0.
- `process_file(path) -> int` — read UTF-8 with line ends kept, clean each line, and rewrite the file only when at least one comment was removed, printing `<cwd-relative path>: removed <n> comments`; return the removed count. Any exception prints `Failed <path>: <e>` and returns 0; never raises.
- `main()` — arguments from sys.argv[1:]: each file argument is processed directly; each directory argument is walked via get_files; no arguments means process get_files over the cwd. Finally print `<total> comments removed`.

## Behavior
Entry: main guard `raise SystemExit(main())`.
"""

from __future__ import annotations
from pathlib import Path
import sys

from dh import should_skip
from fastwalk import walk_files


EXT = {
    ".zsh",
    ".fish",
    ".csh",
    ".ksh",
    ".yaml",
    ".yml",
    ".toml",
    ".ps1",
    ".psm1",
    ".awk",
    ".sed",
    ".gnuplot",
    ".cfg",
    ".conf",
    ".ini",
    ".gitignore",
    ".dockerignore",
    ".editorconfig",
    ".env",
    ".flake8",
    ".pylintrc",
}


def get_files(root_dir):
    for p in walk_files(root_dir):
        if should_skip(p):
            continue
        if p.suffix in EXT:
            yield p


def strip_comments(line):
    if line.startswith("#!"):
        return (line, 0)
    in_single_quote = False
    in_double_quote = False
    for i, char in enumerate(line):
        if char == "'" and (not in_double_quote):
            in_single_quote = not in_single_quote
        elif char == '"' and (not in_single_quote):
            in_double_quote = not in_double_quote
        elif char == "#" and (not in_single_quote) and (not in_double_quote):
            return (line[:i].rstrip() + "\n", 1)
    return (line, 0)


def process_file(path) -> int:
    try:
        rel_path = path.relative_to(Path.cwd().resolve())
        lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
        cleaned_lines = []
        total_removed = 0
        for line in lines:
            cleaned, count = strip_comments(line)
            cleaned_lines.append(cleaned)
            total_removed += count
        if total_removed > 0:
            path.write_text("".join(cleaned_lines))
            print(f"{rel_path}: removed {total_removed} comments")
            return total_removed
        return 0
    except Exception as e:
        print(f"Failed {path}: {e}")
        return 0


def main():
    cwd = Path.cwd()
    args = sys.argv[1:]
    total = 0
    if args:
        for arg in args:
            p = Path(arg)
            if p.is_file():
                total += process_file(p)
            elif p.is_dir():
                for pth in get_files(p):
                    total += process_file(pth)
    else:
        for f in get_files(cwd):
            total += process_file(f)
    print(f"{total} comments removed")


if __name__ == "__main__":
    raise SystemExit(main())
