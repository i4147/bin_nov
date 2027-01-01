#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Python source re-wrapper that reflows docstrings and comments to a narrow width, guarding every write with a backup file and an AST parse check.

## Goal
A conservative formatter for a single Python file on Termux. It backs the file up as <name>.bak, rewraps triple-quoted docstring blocks and trailing comments to a 35-column width, drops type-comment and shebang lines, validates the result with ast.parse, and only then overwrites the original.

## Interface
- format_python_file(path: Path) -> None.
- From dh: DOC_TH1 and DOC_TH2 — the two docstring delimiter constants, that is, the three-double-quote and three-single-quote tokens; code must use exactly those token characters.
- No argparse: the entry point reads sys.argv directly. With exactly one argument it formats that file; otherwise it prints "Usage: python format_python.py <path>" and exits 1.

## Behavior & Invariants
- Missing input: "Error: File not found at <path>" on stderr, return with no side effects.
- Backup first: the untouched original is written to a sibling file named like the original plus ".bak"; failure to create the backup prints an error to stderr and aborts before any formatting.
- Line rules:
  - any line whose stripped text contains "# type:" is removed;
  - shebang lines are removed;
  - a line beginning (after stripping) with either triple-quote delimiter opens a docstring block; the block closes at the first later line whose stripped form ends with the same delimiter and is longer than the delimiter itself;
  - a closed block is rewrapped with textwrap.fill at width 35, initial indent equal to the delimiter, subsequent indent equal to the delimiter padded with spaces so wrapped lines align, break_long_words False and break_on_hyphens False; the closing delimiter is re-appended when the fill result lost it;
  - lines inside an open block are accumulated verbatim; a file ending inside an unterminated block emits the collected lines unchanged;
  - all other lines: text before the first # character is kept verbatim; the comment text is rewrapped at width 35 under the code line's original indentation with a "# " prefix on each wrapped line, and the first wrapped line is appended after the code part; lines without a # pass through unchanged.
- Validation: the joined result must parse with ast.parse. On success the input file is overwritten and "Successfully formatted <path>. Backup created at <backup>" is printed. On SyntaxError the candidate is written to "temporary.py" in the current directory, the abort reason and the AST error go to stderr, the original is restored by moving the backup over the file, and the restore is announced. temporary.py deliberately remains as a diagnostic artifact.

## Constraints
- Shebang: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations.
- Stdlib: ast, pathlib, sys, textwrap. External: dh.DOC_TH1 and dh.DOC_TH2 as described. No argparse; no other third-party modules.
"""

from __future__ import annotations
import ast
from pathlib import Path
import sys
import textwrap

from dh import DOC_TH1, DOC_TH2


def format_python_file(path: Path) -> None:
    if not path.exists():
        print(f"Error: File not found at {path}", file=sys.stderr)
        return
    content = ""
    backup_path = path.with_name(path.name + ".bak")
    try:
        with path.open("r", encoding="utf-8") as f_in, backup_path.open("w", encoding="utf-8") as f_bak:
            content = f_in.read()
            f_bak.write(content)
    except OSError as e:
        print(f"Error creating backup file {backup_path.name}: {e}", file=sys.stderr)
        return
    formatted_lines = []
    lines = content.splitlines()
    in_multiline_string = False
    current_multiline_string_lines = []
    string_type = ""
    for _i, line in enumerate(lines):
        stripped_line = line.strip()
        if "# type:" in stripped_line:
            continue
        if stripped_line.startswith("#!"):
            continue
        if stripped_line.startswith((DOC_TH1, DOC_TH2)):
            if not in_multiline_string:
                in_multiline_string = True
                string_type = stripped_line[:3]
                current_multiline_string_lines = [line]
            else:
                current_multiline_string_lines.append(line)
                if line.strip().endswith(string_type) and len(line.strip()) > len(string_type):
                    in_multiline_string = False
                    processed_string = "\n".join(current_multiline_string_lines)
                    content_to_wrap = processed_string[len(string_type) : -len(string_type)]
                    wrapped_content = textwrap.fill(
                        content_to_wrap,
                        width=35,
                        initial_indent=string_type,
                        subsequent_indent=string_type + " " * (len(string_type) - 1),
                        break_long_words=False,
                        break_on_hyphens=False,
                    )
                    if not wrapped_content.endswith(string_type):
                        wrapped_content += string_type
                    formatted_lines.append(wrapped_content)
                    current_multiline_string_lines = []
                    string_type = ""
            continue
        if in_multiline_string:
            current_multiline_string_lines.append(line)
            if line.strip().endswith(string_type) and len(line.strip()) > len(string_type):
                in_multiline_string = False
                processed_string = "\n".join(current_multiline_string_lines)
                content_to_wrap = processed_string[len(string_type) : -len(string_type)]
                wrapped_content = textwrap.fill(
                    content_to_wrap,
                    width=35,
                    initial_indent=string_type,
                    subsequent_indent=string_type + " " * (len(string_type) - 1),
                    break_long_words=False,
                    break_on_hyphens=False,
                )
                if not wrapped_content.endswith(string_type):
                    wrapped_content += string_type
                formatted_lines.append(wrapped_content)
                current_multiline_string_lines = []
                string_type = ""
            continue
        comment_index = line.find("#")
        if comment_index != -1:
            code_part = line[:comment_index]
            comment_part = line[comment_index:].strip()
            if comment_part:
                comment_indent = " " * (len(line) - len(line.lstrip()))
                comment_content = comment_part[1:].strip()
                wrapped_comment = textwrap.fill(
                    comment_content,
                    width=35,
                    initial_indent=comment_indent + "# ",
                    subsequent_indent=comment_indent + "# ",
                    break_long_words=False,
                    break_on_hyphens=False,
                )
                formatted_lines.append(code_part + wrapped_comment[len(comment_indent + "# ") :])
            else:
                formatted_lines.append(line)
        else:
            formatted_lines.append(line)
    if in_multiline_string:
        formatted_lines.extend(current_multiline_string_lines)
    final_formatted_content = "\n".join(formatted_lines)
    try:
        ast.parse(final_formatted_content)
        try:
            Path(path).write_text(final_formatted_content, encoding="utf-8")
            print(f"Successfully formatted {path}. Backup created at {backup_path}")
        except OSError as e:
            print(f"Error writing formatted content to {path}: {e}", file=sys.stderr)
    except SyntaxError as e:
        temp_file = Path("temporary.py")
        temp_file.write_text(final_formatted_content, encoding="utf-8")
        print(f"Error: Formatted code is not parsable by AST. Aborting write operation for {path}.", file=sys.stderr)
        print(f"AST Syntax Error: {e}", file=sys.stderr)
        Path(backup_path).replace(path)
        print(f"Restored {path} from backup.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python format_python.py <path>")
        sys.exit(1)
    file_to_format = Path(sys.argv[1])
    format_python_file(file_to_format)
