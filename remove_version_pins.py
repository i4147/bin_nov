#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement remove_version_pins.py, a tool that rewrites a requirements.txt in place with all version specifiers removed, keeping package names, extras and environment markers.

## Interface
- Module constant REQ_RE: compiled regex anchored at line start matching optional leading whitespace, then the package name (first character alphanumeric, then alphanumerics, dots, underscores and hyphens, PEP 508 style), then an optional bracketed extras group.
- def strip_version(line: str) -> str: return the requirement with version specifiers removed. No match: the line unchanged. Match: the name plus the extras group if present; when a semicolon appears in the remainder, append " ;" followed by the marker text stripped (preserving markers such as python_version conditions); otherwise nothing more.
- def main() -> None; wrapped in raise SystemExit(main()).

## Behavior and invariants
CLI: exactly one argument, else exit via SystemExit carrying the message "usage: SCRIPTNAME <requirements.txt>". Read the file as UTF-8 and process it with splitlines: blank lines and lines whose stripped form starts with # are copied through untouched; every other line goes through strip_version. Join with newlines plus one final trailing newline and write atomically via dh.atomic_write (temp file then replace). Print "Rewrote PATH (N lines)".

## Constraints
Shebang "#!/data/data/com.termux/files/usr/bin/env python"; from __future__ import annotations; stdlib pathlib, re, sys; dh.atomic_write as the only dh helper.

## Spec Gaps
Continuation lines and URL/direct requirements get the same name-based treatment as normal lines; no special handling is specified. Whether a missing input file should fail loudly is unspecified (natural exception).
"""

from __future__ import annotations
from pathlib import Path
import re
import sys

from dh import atomic_write


# Package name (PEP 508 style) + optional extras, e.g. "lxml[html_clean]"
REQ_RE = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)(\[[^\]]*\])?")


def strip_version(line: str) -> str:
    """Return the requirement line with any version specifiers removed."""
    m = REQ_RE.match(line)
    if not m:
        return line

    requirement = m.group(1) + (m.group(2) or "")

    # Preserve an environment marker (e.g. `; python_version < "3.8"`), if any.
    rest = line[m.end() :]
    marker = ""
    if ";" in rest:
        marker = " ;" + rest.split(";", 1)[1].strip()

    return requirement + marker


def main() -> None:

    if len(sys.argv) != 2:
        sys.exit(f"usage: {Path(sys.argv[0]).name} <requirements.txt>")

    path = Path(sys.argv[1])
    text = path.read_text(encoding="utf-8")

    out_lines = []
    for line in text.splitlines():
        stripped = line.strip()
        # Keep blank lines and comments untouched
        if not stripped or stripped.startswith("#"):
            out_lines.append(line)
        else:
            out_lines.append(strip_version(line))

    atomic_write(path, "\n".join(out_lines) + "\n", encoding="utf-8")
    print(f"Rewrote {path} ({len(out_lines)} lines)")


if __name__ == "__main__":
    raise SystemExit(main())
