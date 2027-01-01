#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement ans2proj.py, a Termux CLI tool that rebuilds a project tree from a Markdown answer file.

## Goal
Input: a Markdown file in which each "## `relative/path`" heading starts a section containing a fenced code block that is the file content. Output: those files recreated under an output directory (default: current working directory). Usage: python ans2proj.py SOURCE.md [OUTPUT_DIR]. Exit codes: 0 success, 1 read failure or zero sections or partial write failure, 2 wrong usage.

## Interface
- HEADER_RE = compiled regex: a line that is exactly "##", whitespace, a backtick-quoted path, optional whitespace, end of line (MULTILINE). OPEN_FENCE_RE: an opening fence (three backticks plus rest of line plus newline). CLOSE_FENCE_RE: MULTILINE line containing only a closing fence (three backticks, optional spaces/tabs, optional carriage return) at line end.
- extract_sections(text: str) -> list[tuple[str, str]]: returns (relative_path, content) pairs in document order.
- write_file(root: Path, rel: str, content: str) -> bool.
- main() -> int. Entry: raise SystemExit(main()) under the main guard.

## Behavior and Invariants
extract_sections: for each header match, the section body runs to the next header or end of text. Content is taken from after the first opening fence up to the first closing fence, with one trailing newline removed. If no opening fence: log a warning naming the path and skip the section. If no closing fence: use everything after the opening fence, rstrip newlines, and log a warning that partial content is saved; for the final section also log that it is the last section in the file.
write_file: mkdir parents of root/rel recursively, write content atomically via dh.atomic_write, log "wrote {target}" at info level, return True; on OSError log the error and return False.
main: fewer than 2 argv items logs usage and returns 2. Unreadable source returns 1. Zero sections found logs a warning and returns 1. After writing, log "created {ok}/{total} files under {root}".

## Constraints
; from __future__ import annotations. Stdlib: pathlib, re, sys. Third-party: dh.atomic_write(target, text) writes a file atomically; loguru logger (info/warning/error methods, imported lazily inside functions). Importing logger inside the functions is fine as long as behavior is identical.
"""

from __future__ import annotations
from pathlib import Path
import re
import sys

from dh import atomic_write


HEADER_RE: re.Pattern[str] = re.compile(r"^##\s+`([^`]+)`\s*$", re.MULTILINE)
OPEN_FENCE_RE: re.Pattern[str] = re.compile(r"```[^\n]*\n")
CLOSE_FENCE_RE: re.Pattern[str] = re.compile(r"(?m)^```[ \t]*\r?$")


def extract_sections(text: str) -> list[tuple[str, str]]:

    from loguru import logger

    headers = list(HEADER_RE.finditer(text))
    sections: list[tuple[str, str]] = []
    for i, match in enumerate(headers):
        rel = match.group(1)
        start = match.end()
        end = headers[i + 1].start() if i + 1 < len(headers) else len(text)
        body = text[start:end]
        open_match = OPEN_FENCE_RE.search(body)
        if not open_match:
            logger.warning(f"{rel}: no opening code fence found, skipping")
            continue
        rest = body[open_match.end() :]
        close_match = CLOSE_FENCE_RE.search(rest)
        if close_match:
            content = rest[: close_match.start()]
            content = content.removesuffix("\n")
        else:
            content = rest.rstrip("\n")
            logger.warning(f"{rel}: missing closing fence, saving partial content")
        if i + 1 == len(headers) and not close_match:
            logger.warning(f"{rel}: last section in file, saving what exists")
        sections.append((rel, content))
    return sections


def write_file(root: Path, rel: str, content: str) -> bool:

    from loguru import logger

    target = root / rel
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        atomic_write(target, content)
        logger.info(f"wrote {target}")
        return True
    except OSError as exc:
        logger.error(f"failed to write {target}: {exc}")
        return False


def main() -> int:

    from loguru import logger

    if len(sys.argv) < 2:
        logger.error("usage: script.py <source.md> [output_dir]")
        return 2
    src = Path(sys.argv[1])
    root = Path(sys.argv[2]) if len(sys.argv) > 2 else Path.cwd()
    try:
        text = src.read_text()
    except OSError as exc:
        logger.error(f"failed to read {src}: {exc}")
        return 1
    sections = extract_sections(text)
    if not sections:
        logger.warning(f"no sections found in {src}")
        return 1
    ok = 0
    for rel, content in sections:
        if write_file(root, rel, content):
            ok += 1
    logger.info(f"created {ok}/{len(sections)} files under {root}")
    return 0 if ok == len(sections) else 1


if __name__ == "__main__":
    raise SystemExit(main())
