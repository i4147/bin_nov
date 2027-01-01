#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a converter that turns a Python package METADATA file into a Jupyter notebook, parsing the metadata header into fields and splitting the body into markdown and fenced-code cells.

## Goal
Read a METADATA-style file: parse the RFC-style header of key: value lines, then convert everything after the header into notebook cells — prose becomes markdown cells and fenced code blocks (languages python, shell, bash, sh, or py) become code cells. Output is {safe_package_name}.ipynb with nbformat 4.4 and a leading title cell. Exit 0 on success; exit 1 for usage or missing-file errors.

## Interface
- parse_metadata_section(lines) -> (metadata dict, end_line): header lines are non-indented key: value pairs stored in the dict with current_key tracking; keys in the exclusion list (Author, Author-Email, Maintainer, Maintainer-Email, Home-Page, Download-URL, Project-URL, Requires-Dist, Provides-Extra, Dynamic, Classifier, Keywords, License, License-Expression) are skipped and reset continuation tracking; an indented line appends a space plus its stripped text to the current key when that key is storable and already present; a blank line or a line without a colon ends the header with end_line set to that index; otherwise end_line advances past each consumed line.
- find_section_boundaries(content, start_pos=0) -> list of (kind, text) pairs: split the content into ("markdown", text) and ("code", text) segments; a code fence is a triple-backtick block whose info string is one of python, shell, bash, sh, or py followed by whitespace and a newline, matched dot-all up to the closing fence; fence bodies and the markdown between fences are stripped; trailing markdown after the last fence is captured; empty segments are dropped.
- convert_metadata_to_notebook(metadata_path) -> str (the output path): Name defaults to "unknown_package" and Version to "0.0.0"; every name character that is not a word character or a hyphen becomes an underscore for the output file name. The notebook skeleton has kernelspec python3 and a language_info block (codemirror_mode ipython version 3, file_extension .py, mimetype text/x-python, nbconvert_exporter python, pygments_lexer ipython3, version string 3.8.0), nbformat 4, nbformat_minor 4. Cells: first a markdown title "# {Name} v{Version}" followed by a blank line and "Converted from METADATA file"; then one cell per section — markdown cells hold a one-element source list, code cells add execution_count None, empty metadata, and empty outputs. JSON is dumped with indent=1 and ensure_ascii=False. Prints "Package: {name} v{version}", "Notebook created: {path}", "Total cells: {count}".
- main() -> None.

## CLI contract
Manual sys.argv parsing, no argparse: with no argument print a usage block ("python metadata_to_notebook.py <METADATA_file>" plus a note that output is saved as the package name .ipynb) and sys.exit(1); a missing input prints "Error: File '{path}' not found" and exits 1. Entry: raise SystemExit(main()).

## Constraints
; from __future__ import annotations; stdlib only: json, pathlib, re, sys.
"""

from __future__ import annotations
import json
from pathlib import Path
import re
import sys


def parse_metadata_section(lines):
    metadata = {}
    current_key = None
    end_line = 0
    for i, line in enumerate(lines):
        line_stripped = line.strip()
        if line.startswith((" ", "\t")):
            if (
                current_key
                and current_key
                not in ["Requires-Dist", "Provides-Extra", "Dynamic", "Classifier", "Keywords", "Project-URL"]
                and current_key in metadata
            ):
                metadata[current_key] += " " + line_stripped
            continue
        if not line_stripped or ":" not in line_stripped:
            end_line = i
            break
        if ":" in line_stripped:
            key, value = line_stripped.split(":", 1)
            key = key.strip()
            value = value.strip()
            if key not in [
                "Author",
                "Author-Email",
                "Maintainer",
                "Maintainer-Email",
                "Home-Page",
                "Download-URL",
                "Project-URL",
                "Requires-Dist",
                "Provides-Extra",
                "Dynamic",
                "Classifier",
                "Keywords",
                "License",
                "License-Expression",
            ]:
                metadata[key] = value
                current_key = key
            else:
                current_key = None
        else:
            current_key = None
        end_line = i + 1
    return metadata, end_line


def find_section_boundaries(content, start_pos=0):
    sections = []
    pos = start_pos
    code_pattern = re.compile(r"```(python|shell|bash|sh|py)\s*\n(.*?)```", re.DOTALL)
    while pos < len(content):
        code_match = code_pattern.search(content, pos)
        if code_match:
            if code_match.start() > pos:
                md_text = content[pos : code_match.start()].strip()
                if md_text:
                    sections.append(("markdown", md_text))
            code_text = code_match.group(2).strip()
            sections.append(("code", code_text))
            pos = code_match.end()
        else:
            remaining = content[pos:].strip()
            if remaining:
                sections.append(("markdown", remaining))
            break
    return sections


def convert_metadata_to_notebook(metadata_path):
    with open(metadata_path, "r", encoding="utf-8") as f:
        content = f.read()
    lines = content.split("\n")
    metadata, content_start = parse_metadata_section(lines)
    pkg_name = metadata.get("Name", "unknown_package")
    pkg_version = metadata.get("Version", "0.0.0")
    safe_pkg_name = re.sub(r"[^\w\-_]", "_", pkg_name)
    output_path = f"{safe_pkg_name}.ipynb"
    remaining_content = "\n".join(lines[content_start:])
    sections = find_section_boundaries(remaining_content)
    notebook = {
        "cells": [],
        "metadata": {
            "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
            "language_info": {
                "codemirror_mode": {"name": "ipython", "version": 3},
                "file_extension": ".py",
                "mimetype": "text/x-python",
                "name": "python",
                "nbconvert_exporter": "python",
                "pygments_lexer": "ipython3",
                "version": "3.8.0",
            },
        },
        "nbformat": 4,
        "nbformat_minor": 4,
    }
    title_content = f"# {pkg_name} v{pkg_version}\n\nConverted from METADATA file"
    title_cell = {"cell_type": "markdown", "metadata": {}, "source": [title_content]}
    notebook["cells"].append(title_cell)
    for cell_type, content in sections:
        if cell_type == "markdown":
            cell = {"cell_type": "markdown", "metadata": {}, "source": [content]}
        else:
            cell = {"cell_type": "code", "execution_count": None, "metadata": {}, "outputs": [], "source": [content]}
        notebook["cells"].append(cell)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(notebook, f, indent=1, ensure_ascii=False)
    print(f"Package: {pkg_name} v{pkg_version}")
    print(f"Notebook created: {output_path}")
    print(f"Total cells: {len(notebook['cells'])}")
    return output_path


def main():
    if len(sys.argv) < 2:
        print("Usage: python metadata_to_notebook.py <METADATA_file>")
        print("Output will be saved as <package_name>.ipynb")
        sys.exit(1)
    input_file = Path(sys.argv[1])
    if not input_file.exists():
        print(f"Error: File '{input_file}' not found")
        sys.exit(1)
    convert_metadata_to_notebook(input_file)


if __name__ == "__main__":
    raise SystemExit(main())
