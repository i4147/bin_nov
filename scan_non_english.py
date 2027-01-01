#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a Unicode script scanner that reports Arabic/Persian, Chinese, Japanese, and Korean text in files and inside archives, streaming hits to the console and writing a JSON report.

## Interface
Constants:
- ARABIC_PERSIAN_RANGES: [(0x0600,0x06FF), (0x0750,0x077F), (0x08A0,0x08FF), (0xFB50,0xFDFF), (0xFE70,0xFEFF)].
- CJK_RANGES: [(0x4E00,0x9FFF), (0x3400,0x4DBF)].
- HIRAGANA_RANGE: (0x3040,0x309F); KATAKANA_RANGE: (0x30A0,0x30FF).
- HANGUL_RANGES: [(0xAC00,0xD7AF), (0x1100,0x11FF), (0x3130,0x318F)].
- REPORT_NAME = "non_english_report.json".
- MAX_MEMBER_SCAN = 64 * 1024 * 1024.

Functions:
- _in_ranges(code: int, ranges: list[tuple[int, int]]) -> bool.
- detect_scripts(text: str) -> set[str]: returns any of "Arabic/Persian", "Japanese", "Korean", "Chinese"; stops early once all four are found.
- extract_sample(text: str, max_chars: int = 80) -> str: the first up-to-80 characters belonging to any target script, kept in order.
- process_entry(entry: Entry) -> dict | None: a report dict with keys path (string), in_archive (bool), scripts (sorted list), and sample.
- main() -> None.

External contracts:
- fswalk: walk(root, WalkOptions(writable=False)) yields Entry objects for regular files and archive members (zip/whl/jar, tar, compressed tar, and gz/bz2/xz singles), recursing into nested archives; symlinks and .git directories are skipped. Entry exposes .path (members use ! separators), .is_member (bool), .size (int, possibly falsy), and .open() as a readable context manager. WalkOptions takes writability as its first positional argument.
- binaryornot.helpers.is_binary_string(bytes) -> bool, imported lazily inside process_entry.

## Behavior & Invariants
- Archive members larger than MAX_MEMBER_SCAN are skipped with "[skip] <path>: too large (<n> bytes)" on stderr.
- The first 1024 bytes are read and tested with is_binary_string; binary content is skipped silently. Otherwise the remainder is read and the whole buffer decoded as UTF-8 with errors replaced; only the presence of target code points matters.
- Unreadable entries (OSError, broken archive members, CRC failures) print "[error] cannot read <path>: <exc>" to stderr and are skipped.
- Each hit prints an arrow line with the path, then "  scripts : <comma-space joined names>" and "  sample  : <repr of the sample>", then a blank line.
- A previous report named REPORT_NAME is skipped so the tool never rescans its own output.
- At the end the accumulated list is dumped as JSON (ensure_ascii False, indent 2) to <cwd>/non_english_report.json, followed by "Done. <N> file(s) contained target-script text." and "JSON report written to: <path>". The scan is strictly read-only: archives are never rewritten.

## Constraints
- Shebang: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations.
- Stdlib: json, pathlib, sys, typing. Third-party: fswalk and binaryornot exactly as contracted above.
"""

from __future__ import annotations
import json
from pathlib import Path
import sys
from typing import TYPE_CHECKING, Any, Iterable

from fswalk import Entry, WalkOptions, walk


# ---------------------------------------------------------------------------
# Unicode ranges for the target scripts
# ---------------------------------------------------------------------------
# Arabic
# Arabic Supplement
# Arabic Extended-A
# Arabic Presentation Forms-A
# Arabic Presentation Forms-B
ARABIC_PERSIAN_RANGES: list[tuple[int, int]] = [
    (0x0600, 0x06FF),
    (0x0750, 0x077F),
    (0x08A0, 0x08FF),
    (0xFB50, 0xFDFF),
    (0xFE70, 0xFEFF),
]

# CJK Unified Ideographs
# CJK Extension A
CJK_RANGES: list[tuple[int, int]] = [(0x4E00, 0x9FFF), (0x3400, 0x4DBF)]

HIRAGANA_RANGE: tuple[int, int] = (0x3040, 0x309F)
KATAKANA_RANGE: tuple[int, int] = (0x30A0, 0x30FF)

# Hangul Syllables
# Hangul Jamo
# Hangul Compatibility Jamo
HANGUL_RANGES: list[tuple[int, int]] = [(0xAC00, 0xD7AF), (0x1100, 0x11FF), (0x3130, 0x318F)]

REPORT_NAME: str = "non_english_report.json"
MAX_MEMBER_SCAN: int = 64 * 1024 * 1024  # skip absurdly large archive members


def _in_ranges(code: int, ranges: list[tuple[int, int]]) -> bool:
    return any(start <= code <= end for start, end in ranges)


def detect_scripts(text: str) -> set[str]:
    """Return the set of target scripts present in *text*."""
    found: set[str] = set()
    for char in text:
        code = ord(char)
        if _in_ranges(code, ARABIC_PERSIAN_RANGES):
            found.add("Arabic/Persian")
        if HIRAGANA_RANGE[0] <= code <= HIRAGANA_RANGE[1] or KATAKANA_RANGE[0] <= code <= KATAKANA_RANGE[1]:
            found.add("Japanese")
        if _in_ranges(code, HANGUL_RANGES):
            found.add("Korean")
        if _in_ranges(code, CJK_RANGES):
            found.add("Chinese")
        if len(found) == 4:
            break
    return found


def extract_sample(text: str, max_chars: int = 80) -> str:
    """Return a short sample of characters that belong to the target scripts."""
    sample: list[str] = []
    for char in text:
        code = ord(char)
        if (
            _in_ranges(code, ARABIC_PERSIAN_RANGES)
            or HIRAGANA_RANGE[0] <= code <= HIRAGANA_RANGE[1]
            or KATAKANA_RANGE[0] <= code <= KATAKANA_RANGE[1]
            or _in_ranges(code, HANGUL_RANGES)
            or _in_ranges(code, CJK_RANGES)
        ):
            sample.append(char)
            if len(sample) >= max_chars:
                break
    return "".join(sample)


# ---------------------------------------------------------------------------
# Main logic
# ---------------------------------------------------------------------------
def process_entry(entry: Entry) -> dict | None:
    """Return a report dict if the entry contains target-script text, else None."""

    from binaryornot.helpers import is_binary_string

    if entry.is_member and entry.size and entry.size > MAX_MEMBER_SCAN:
        print(f"[skip] {entry.path}: too large ({entry.size} bytes)", file=sys.stderr)
        return None
    try:
        with entry.open() as fh:
            head = fh.read(1024)
            if is_binary_string(head):
                return None
            data = head + fh.read()
    except Exception as exc:  # OSError, bad zip member, CRC error, ...
        print(f"[error] cannot read {entry.path}: {exc}", file=sys.stderr)
        return None

    # Decode leniently – we only care about the presence of certain code points
    text = data.decode("utf-8", errors="replace")

    scripts = detect_scripts(text)
    if not scripts:
        return None

    # e.g. 'a.zip!/inner.tar.gz!/x.txt'
    return {
        "path": entry.path,
        "in_archive": entry.is_member,
        "scripts": sorted(scripts),
        "sample": extract_sample(text),
    }


def main() -> None:

    root = Path.cwd()
    report: list[dict] = []

    print(f"Scanning {root} … (skipping symlinks, .git and binary files; looking inside archives)\n")

    # read-only: we only report, never rewrite archives
    opts = WalkOptions(writable=False)

    for entry in walk(root, opts):
        if entry.path == REPORT_NAME:  # don't re-scan our own previous report
            continue
        result = process_entry(entry)
        if result is None:
            continue

        print(f"→ {result['path']}")
        print(f"  scripts : {', '.join(result['scripts'])}")
        print(f"  sample  : {result['sample']!r}")
        print()

        report.append(result)

    out_path = root / REPORT_NAME
    with out_path.open("w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)

    print(f"Done. {len(report)} file(s) contained target-script text.")
    print(f"JSON report written to: {out_path}")


if __name__ == "__main__":
    raise SystemExit(main())
