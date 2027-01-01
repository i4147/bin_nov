#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement rmlic.py, a bulk license/copyright-block remover that deletes configured text patterns from all non-binary files under the current directory.

## Interface
Shebang `#!/data/data/com.termux/files/usr/bin/env python`, `from __future__ import annotations`; stdlib pathlib/re plus device-side helper lib dh: `cprint(text, color, end)` (colored print, color name such as green, honoring a custom line-end), `fsz(n)` (human-readable size formatter), `get_nobinary(root)` (list of non-binary file paths under root), `gsz(path)` (byte size of a path).

Constants: `LIC_FILE` = Path("/sdcard/lic"); `MIN_BLANK_LINES` = 3; `NUM_WORKERS` = 8.

Functions:
- `load_patterns(lic_path: Path) -> list[str]` — read the file UTF-8 ignoring decode errors; split into blocks at boundaries consisting of a newline followed by MIN_BLANK_LINES or more blank-line groups; strip each block and drop empties; return the list. On any error print `Error loading patterns from <path>: <e>` and return an empty list.
- `escape_for_regex(text: str) -> str` — regex-escape the text, then relax every escaped newline token so that a newline in the pattern matches with optional surrounding whitespace on both sides, letting multi-line patterns match across varying indentation.
- `remove_patterns_from_content(content: str, patterns: list[str]) -> str` — apply each escaped pattern with re.sub removing all matches, case-insensitive and multiline, sequentially over the content.
- `process_file(path: Path, patterns: list[str]) -> tuple` — read UTF-8, clean, and when the cleaned text length differs rewrite the file UTF-8, then print in green `<name> updated` separated by a pipe-ending spacer followed by the freed byte count formatted with fsz (size before via gsz minus size after). Unchanged files stay silent. Never raises.
- `main() -> None`.

## Behavior
main: missing LIC_FILE prints `Error: License file not found: /sdcard/lic` and returns; empty pattern set prints `No patterns found. Exiting.` and returns; empty file list prints `No files to process.` Otherwise process every get_nobinary file of the cwd sequentially. Entry: main guard `raise SystemExit(main())`.

## Known Issues
The source declares NUM_WORKERS but never uses it (processing is sequential) and contains a no-op pattern-truncation loop in load_patterns. Specify: process sequentially and drop the dead loop.
"""

from __future__ import annotations
from pathlib import Path
import re

from dh import cprint, fsz, get_nobinary, gsz


LIC_FILE = Path("/sdcard/lic")
MIN_BLANK_LINES = 3
NUM_WORKERS = 8


def load_patterns(lic_path: Path) -> list[str]:
    try:
        content = Path(lic_path).read_text(encoding="utf-8", errors="ignore")
        pattern_separator = "\\n(?:\\s*\\n){" + str(MIN_BLANK_LINES) + ",}"
        patterns = re.split(pattern_separator, content)
        patterns = [p.strip() for p in patterns if p.strip()]
        for pattern in patterns:
            pattern[:50].replace("\n", "\\n")
        return patterns
    except Exception as e:
        print(f"Error loading patterns from {lic_path}: {e}")
        return []


def escape_for_regex(text: str) -> str:
    escaped = re.escape(text)
    return escaped.replace("\\n", "\\s*\\n\\s*")


def remove_patterns_from_content(content: str, patterns: list[str]) -> str:
    cleaned = content
    for pattern in patterns:
        regex_pattern = escape_for_regex(pattern)
        cleaned = re.sub(regex_pattern, "", cleaned, flags=re.IGNORECASE | re.MULTILINE)
    return cleaned


def process_file(path: Path, patterns: list[str]) -> tuple:
    path = Path(path)
    path = Path(path)
    before = gsz(path)
    original_content = path.read_text(encoding="utf-8")
    cleaned_content = remove_patterns_from_content(original_content, patterns)
    if len(cleaned_content) != len(original_content):
        path.write_text(cleaned_content, encoding="utf-8")
        cprint(f"{path.name} updated", "green", end=" | ")
        ds = before - gsz(path)
        cprint(f"{fsz(ds)}")
        del before, ds, cleaned_content, original_content, path


def main() -> None:
    if not LIC_FILE.exists():
        print(f"Error: License file not found: {LIC_FILE}")
        return
    patterns = load_patterns(LIC_FILE)
    if not patterns:
        print("No patterns found. Exiting.")
        return
    print()
    cwd = Path.cwd()
    all_files = get_nobinary(cwd)
    if not all_files:
        print("No files to process.")
        return
    for f in all_files:
        process_file(f, patterns)


if __name__ == "__main__":
    raise SystemExit(main())
