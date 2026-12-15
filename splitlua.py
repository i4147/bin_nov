#!/data/data/com.termux/files/usr/bin/env python
"""
Split a combined Lua plugin spec file into individual files.

Each section is delimited by a top-level comment line of the form:
    -- <filename>.lua

The content of each section is written to a file named after that header
(e.g. `-- Comment.lua` -> `Comment.lua`).

Usage:
    python split_lua.py <input_file> [output_dir]
"""

from __future__ import annotations

import os
import re
import sys

# Matches lines like "-- Comment.lua" or "-- debug.new" (the ".lua" is optional)
HEADER_RE = re.compile(r"^--\s+(\S+?\.lua)\s*$")
# Fallback header (e.g. "-- debug.new") for sections whose header lacks ".lua"
HEADER_RE_FALLBACK = re.compile(r"^--\s+(\S+)\s*$")


def split_file(input_path: str, output_dir: str | None = None):

    if output_dir is None:
        output_dir = os.path.dirname(os.path.abspath(input_path)) or "."
    os.makedirs(output_dir, exist_ok=True)

    with open(input_path, "r", encoding="utf-8") as f:
        lines = f.readlines()

    sections = []  # list of (name, [lines])
    current_name = None
    current_lines = []

    for line in lines:
        m = HEADER_RE.match(line)
        if not m:
            # Only treat a fallback header as a section start when the next
            # non-empty content looks like a Lua return statement or it
            # contains no whitespace inside the name.
            m2 = HEADER_RE_FALLBACK.match(line)
            if m2 and " " not in m2.group(1).strip():
                candidate = m2.group(1).strip()
                # Ensure we are not treating an indented/inner comment as a header.
                # A real header ends with ".lua" OR is followed by a blank/return line.
                if candidate.endswith(".lua"):
                    m = m2
                else:
                    # Look ahead for the next non-blank line
                    for nxt in lines[lines.index(line) + 1 :]:
                        if nxt.strip():
                            if nxt.lstrip().startswith("return") or nxt.lstrip().startswith("{"):
                                m = m2
                            break

        if m:
            # Save previous section
            if current_name is not None:
                sections.append((current_name, current_lines))
            current_name = m.group(1).strip()
            if not current_name.endswith(".lua"):
                current_name += ".lua"
            current_lines = []
        else:
            if current_name is not None:
                current_lines.append(line)

    if current_name is not None:
        sections.append((current_name, current_lines))

    written = []
    for name, body in sections:
        # Strip leading/trailing blank lines but preserve interior formatting
        while body and not body[0].strip():
            body.pop(0)
        while body and not body[-1].strip():
            body.pop()

        # Derive a filename for the header comment
        stem = os.path.splitext(name)[0]
        out_path = os.path.join(output_dir, stem + ".lua")

        # Write out the file. The original header comment is dropped
        # (it was only a section marker in the combined file).
        content = "".join(body)
        if not content.endswith("\n"):
            content += "\n"
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(content)
        written.append(out_path)

    return written


def main() -> None:

    if len(sys.argv) < 2:
        print(f"Usage: {sys.argv[0]} <input_file> [output_dir]", file=sys.stderr)
        sys.exit(1)

    input_path = sys.argv[1]
    output_dir = sys.argv[2] if len(sys.argv) > 2 else None

    written = split_file(input_path, output_dir)
    for path in written:
        print(path)


if __name__ == "__main__":
    raise SystemExit(main())
