#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Convert a pip freeze listing into a JSON package-to-version map.

## Goal
Reads a freeze file (default pip.freeze), extracts pinned name==version pairs, writes them as a JSON object (default packages.json), and reports how many packages were saved. No CLI arguments; the defaults are the contract when run as a script.

## Interface
- freeze_to_json(input_file: str = "pip.freeze", output_file: str = "packages.json") -> None: parse input_file, dump output_file, print the summary.
Entry: the main guard calls freeze_to_json() using both defaults.

## Behavior
- Read input_file UTF-8 line by line; strip each line.
- Only lines containing "==" are considered: split on the first "==" into pkg (left side, verbatim, not normalized) and ver (right side, verbatim); packages[pkg] = ver. Repeated package names keep the last occurrence.
- Lines without "==", including comments and option lines, are silently skipped.
- Write json.dump(packages, indent=4) to output_file opened UTF-8 (ensure_ascii at its default); no trailing newline is added.
- Print "Saved {N} packages to {output_file}" with N the dict length.
- A missing input file raises an unhandled traceback.

## Constraints
- stdlib only: json, pathlib.
- shebang "#!/data/data/com.termux/files/usr/bin/env python"; "from __future__ import annotations".
"""

from __future__ import annotations
import json
from pathlib import Path


def freeze_to_json(input_file: str = "pip.freeze", output_file: str = "packages.json") -> None:
    packages = {}
    with Path(input_file).open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if "==" in line:
                pkg, ver = line.split("==", 1)
                packages[pkg] = ver
    with Path(output_file).open("w", encoding="utf-8") as f:
        json.dump(packages, f, indent=4)
    print(f"Saved {len(packages)} packages to {output_file}")


if __name__ == "__main__":
    freeze_to_json()
