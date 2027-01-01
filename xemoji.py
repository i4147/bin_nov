#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement xemoji.py, a Termux CLI that collects the emoji used by files of the current directory into emojis.json.

## Goal
Scan every file under the current directory (UTF-8 text only, 20 MB size limit), find emoji sequences with one regex, and write a sorted JSON mapping of codepoint keys to glyphs.

## Interface
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: os.scandir-based recursive fnmatch walk; never follows symlinks; skips the fixed set of VCS/cache/venv/node_modules/build dirs; slashed patterns delegate to Path.rglob.
- scan_file(path: Path) -> dict[str, str]: keys are space-joined "U+XXXX" codepoint identifiers (uppercase hex, at least four digits) of each matched emoji sequence; values are the glyphs.
- main() -> None; entry under the main guard via raise SystemExit(main()).

## Behavior & Invariants
- The emoji pattern matches either a base pictographic character (the blocks U+2600-26FF, U+2700-27BF, U+1F000-1F0FF, U+2190-21FF, U+2300-23FF, U+25A0-25FF, U+2500-257F, U+2B00-2BFF, U+1F300-1F5FF, U+1F600-1F64F, U+1F680-1F6FF, U+1F700-1F7FF, U+1F780-1F7FF, U+1F800-1F8FF, U+1F900-1F9FF, U+1FA00-1FAFF) optionally followed by a variation selector (U+FE0E or U+FE0F) and a skin tone modifier (U+1F3FB-U+1F3FF), then zero or more ZWJ-joined repetitions of that unit (ZWJ is U+200D); or exactly two adjacent regional indicators (U+1F1E6-U+1F1FF).
- Files larger than 20 times 1024 times 1024 bytes are skipped; unreadable or non-UTF-8 files (OSError, UnicodeDecodeError) yield an empty result silently.
- The output file emojis.json in the current directory is excluded from scanning.
- Scanning runs in a multiprocessing Pool with imap_unordered; partial dicts merge into one.
- Output: atomic_write(out_path, json.dumps(found, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8"), then print "Found <N> unique emojis. Wrote to <path>".

## Constraints
Termux shebang; from __future__ import annotations; stdlib (fnmatch, json, os, pathlib, re, typing, multiprocessing imported in main); third-party: dh.atomic_write(path, text, encoding=...) which writes the file atomically via a temp file and rename.
"""

from __future__ import annotations
from fnmatch import fnmatchcase
import json
import os
from pathlib import Path
import re
from typing import TYPE_CHECKING

from dh import atomic_write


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


_BASE: str = (
    "\U0001f300-\U0001f5ff"
    "\U0001f600-\U0001f64f"
    "\U0001f680-\U0001f6ff"
    "\U0001f700-\U0001f77f"
    "\U0001f780-\U0001f7ff"
    "\U0001f800-\U0001f8ff"
    "\U0001f900-\U0001f9ff"
    "\U0001fa00-\U0001faff"
    "\U00002600-\U000026ff"
    "\U00002700-\U000027bf"
    "\U0001f000-\U0001f0ff"
    "\U00002b00-\U00002bff"
    "\U00002190-\U000021ff"
    "\U00002300-\U000023ff"
    "\U000025a0-\U000025ff"
    "\U00002500-\U0000257f"
)
_VS: str = "\ufe0e\ufe0f"
_SKIN: str = "\U0001f3fb-\U0001f3ff"
_ZWJ: str = "\u200d"
_RI: str = "\U0001f1e6-\U0001f1ff"
EMOJI_RE = re.compile(
    f"(?:[{_BASE}][{_VS}]?[{_SKIN}]?(?:{_ZWJ}[{_BASE}][{_VS}]?[{_SKIN}]?)*|[{_RI}]{{2}})", flags=re.UNICODE
)


def scan_file(path: Path) -> dict[str, str]:
    try:
        if path.stat().st_size > 20 * 1024 * 1024:
            return {}
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return {}
    result: dict[str, str] = {}
    for match in EMOJI_RE.finditer(text):
        emoji = match.group(0)
        key = " ".join(f"U+{ord(ch):04X}" for ch in emoji)
        result[key] = emoji
    return result


def main() -> None:

    from multiprocessing import Pool

    here = Path.cwd()
    out_path = here / "emojis.json"
    out_resolved = out_path.resolve()
    paths = [p for p in rglob(here, "*") if p.is_file() and p.resolve() != out_resolved]
    found: dict[str, str] = {}
    with Pool() as pool:
        for partial in pool.imap_unordered(scan_file, paths):
            found.update(partial)
    atomic_write(out_path, json.dumps(found, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    print(f"Found {len(found)} unique emojis. Wrote to {out_path}")


if __name__ == "__main__":
    raise SystemExit(main())
