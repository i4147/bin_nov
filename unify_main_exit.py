#!/data/data/com.termux/files/usr/bin/env python
"""
Script to replace sys.exit(main()) or main() with raise SystemExit(main())
under if __name__ == "__main__": blocks in Python files.
"""

import re
import sys
from pathlib import Path
from typing import List, Tuple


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
    patterns = [
        # sys.exit(main()) with optional whitespace
        (r"^(\s*)sys\.exit\s*\(\s*main\s*\(\s*\)\s*\)\s*$", r"\1raise SystemExit(main())"),
        # sys.exit(main()) with trailing comment
        (r"^(\s*)sys\.exit\s*\(\s*main\s*\(\s*\)\s*\)(\s*#.*)$", r"\1raise SystemExit(main())\2"),
        # main() alone
        (r"^(\s*)main\s*\(\s*\)\s*$", r"\1raise SystemExit(main())"),
        # main() with trailing comment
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
            files_to_process.extend(path.rglob("*.py"))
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
