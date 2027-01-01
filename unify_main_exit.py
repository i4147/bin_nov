#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement an in-place rewriter that converts sys.exit(main()) or bare main() calls inside main-guard blocks into raise SystemExit(main()) across given files or recursively under directories.

## Interface
- rglob(root, pattern="*", skip_dirs=None) -> list of Path: scandir walk matching fnmatchcase; never follows symlinks; skips _RGLIB_SKIP_DIRS (default skip set: .git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle); slash patterns delegate to Path.rglob; matching directories included.
- find_main_blocks(content: str) -> list of (start, end, block_text): regex locates every main-guard header (the phrase if __name__ == "__main__" with single or double quotes and flexible whitespace); a block spans from the header to just before the next non-blank line whose indentation is less than or equal to the header's (blank lines inside are kept); end = start + len(block_text).
- replace_in_block(block: str) -> str: body indent taken from the first non-blank body line; empty body -> unchanged; per body line the first matching pattern wins, preserving indentation and any trailing comment: "sys.exit(main())" alone or with a trailing comment becomes "raise SystemExit(main())"; a bare "main()" alone or with a trailing comment likewise becomes "raise SystemExit(main())".
- process_file(filepath: Path) -> bool: read utf-8 (UnicodeDecodeError or IOError -> "Error reading {path}: {e}" to stderr, False); no main block -> False; replacements applied in reverse block order to preserve offsets; on success write utf-8, print "Modified: {filepath}", True; write IOError -> "Error writing {filepath}: {e}" to stderr, False.
- main().

## CLI contract (no argparse)
Positional arguments are files or directories. Fewer than 2 argv entries -> two usage lines to stderr ("Usage: python script.py <file_or_directory> [file_or_directory ...]" and an example line "python script.py .  # Process all Python files in current directory"), exit 1. File arguments kept only when the suffix is .py; directories are walked with rglob "*.py"; nonexistent paths warn "Warning: {path} does not exist" to stderr. No files found -> "No Python files found to process." and exit 0. Summary afterwards (always exit 0): a newline then "Done. Modified {n} file(s) out of {total} processed.".

## Behavior & Invariants
- Rewriting is unconditional (no dry-run flag); each modified file is written immediately after processing.
- Only statements inside main-guard blocks are touched; sys.exit(main()) or main() occurrences elsewhere are left alone.
- Reads and writes are strict utf-8; nested guard blocks each get their own replacement pass.

## Constraints
Stdlib: fnmatch.fnmatchcase, os, pathlib, re, sys, typing (List, Tuple). No third-party modules. Shebang only; no __future__ import in source.
"""

from fnmatch import fnmatchcase
import os
from pathlib import Path
import re
import sys
from typing import List, Tuple


_RGLIB_SKIP_DIRS = {
    ".git",
    ".hg",
    ".svn",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".tox",
    ".nox",
    ".venv",
    "venv",
    "env",
    ".env",
    "node_modules",
    "site-packages",
    "dist",
    "build",
    "target",
    ".idea",
    ".vscode",
    ".cache",
    "__pypackages__",
    ".gradle",
}


def rglob(root, pattern="*", skip_dirs=None):
    """Path.rglob replacement built on os.scandir.

    Recursively matches `pattern` (fnmatch syntax) below `root`, skipping
    symlinked files and directories and common heavy directories (.git,
    __pycache__, node_modules, venvs, caches, ...). Never follows symlinks.
    """
    if skip_dirs is None:
        skip_dirs = _RGLIB_SKIP_DIRS
    root = Path(root)
    if "/" in pattern:
        # slashed patterns: delegate to pathlib (rare; equivalent semantics)
        return root.rglob(pattern)
    out = []

    def _walk(base):
        try:
            with os.scandir(base) as it:
                entries = list(it)
        except OSError:
            return
        for entry in entries:
            if entry.is_symlink():
                continue
            if entry.is_dir(follow_symlinks=False) and entry.name not in skip_dirs:
                _walk(entry.path)
            if fnmatchcase(entry.name, pattern):
                out.append(Path(entry.path))

    _walk(str(root))
    return out


def find_main_blocks(content: str) -> List[Tuple[int, int, str]]:
    """
    Find all if __name__ == "__main__": blocks in the content.
    Returns list of (start_pos, end_pos, block_text) tuples.
    """
    pattern = r'(if\s+__name__\s*==\s*["\']__main__["\']\s*:)'
    matches = list(re.finditer(pattern, content))

    blocks = []
    for match in matches:
        start = match.start()
        # Find the end of the block (next line with same or less indentation, or EOF)
        lines = content[start:].split("\n")
        block_lines = [lines[0]]

        # Get the indentation of the if statement
        if_indent = len(lines[0]) - len(lines[0].lstrip())

        for line in lines[1:]:
            if line.strip():  # Non-empty line
                line_indent = len(line) - len(line.lstrip())
                if line_indent <= if_indent:
                    break
            block_lines.append(line)

        block_text = "\n".join(block_lines)
        end = start + len(block_text)
        blocks.append((start, end, block_text))

    return blocks


def replace_in_block(block: str) -> str:
    """
    Replace sys.exit(main()) or main() with raise SystemExit(main())
    within the given block.
    """
    lines = block.split("\n")
    if_line = lines[0]
    body_lines = lines[1:]

    # Determine the indentation of the body
    body_indent = None
    for line in body_lines:
        if line.strip():
            body_indent = len(line) - len(line.lstrip())
            break

    if body_indent is None:
        return block  # Empty block

    # Patterns to match
    # sys.exit(main()) with optional whitespace
    # sys.exit(main()) with trailing comment
    # main() alone
    # main() with trailing comment
    patterns = [
        (r"^(\s*)sys\.exit\s*\(\s*main\s*\(\s*\)\s*\)\s*$", r"\1raise SystemExit(main())"),
        (r"^(\s*)sys\.exit\s*\(\s*main\s*\(\s*\)\s*\)(\s*#.*)$", r"\1raise SystemExit(main())\2"),
        (r"^(\s*)main\s*\(\s*\)\s*$", r"\1raise SystemExit(main())"),
        (r"^(\s*)main\s*\(\s*\)(\s*#.*)$", r"\1raise SystemExit(main())\2"),
    ]

    modified = False
    new_body_lines = []

    for line in body_lines:
        new_line = line
        for pattern, replacement in patterns:
            new_line = re.sub(pattern, replacement, new_line)
            if new_line != line:
                modified = True
                break
        new_body_lines.append(new_line)

    if modified:
        return "\n".join([if_line] + new_body_lines)
    return block


def process_file(filepath: Path) -> bool:
    """
    Process a single Python file.
    Returns True if the file was modified, False otherwise.
    """
    try:
        content = filepath.read_text(encoding="utf-8")
    except (UnicodeDecodeError, IOError) as e:
        print(f"Error reading {filepath}: {e}", file=sys.stderr)
        return False

    blocks = find_main_blocks(content)
    if not blocks:
        return False

    modified_content = content
    modified = False

    # Process blocks in reverse order to preserve positions
    for start, end, block in reversed(blocks):
        new_block = replace_in_block(block)
        if new_block != block:
            modified_content = modified_content[:start] + new_block + modified_content[end:]
            modified = True

    if modified:
        try:
            filepath.write_text(modified_content, encoding="utf-8")
            print(f"Modified: {filepath}")
            return True
        except IOError as e:
            print(f"Error writing {filepath}: {e}", file=sys.stderr)
            return False

    return False


def main():
    """Main entry point."""
    if len(sys.argv) < 2:
        print("Usage: python script.py <file_or_directory> [file_or_directory ...]", file=sys.stderr)
        print("       python script.py .  # Process all Python files in current directory", file=sys.stderr)
        sys.exit(1)

    paths = [Path(arg) for arg in sys.argv[1:]]

    files_to_process = []
    for path in paths:
        if path.is_file():
            if path.suffix == ".py":
                files_to_process.append(path)
        elif path.is_dir():
            files_to_process.extend(rglob(path, "*.py"))
        else:
            print(f"Warning: {path} does not exist", file=sys.stderr)

    if not files_to_process:
        print("No Python files found to process.")
        return

    modified_count = 0
    for filepath in files_to_process:
        if process_file(filepath):
            modified_count += 1

    print(f"\nDone. Modified {modified_count} file(s) out of {len(files_to_process)} processed.")


if __name__ == "__main__":
    raise SystemExit(main())
