#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Persian text normalizer that rewrites Arabic-script variants to their Persian equivalents in place across given files or directory trees, parallelized across CPU cores.

## Goal
Normalize UTF-8 text files: map Arabic character variants to Persian forms, strip Arabic diacritics plus invisible and bidirectional control characters, and convert Arabic-Indic digits to Persian digits. Files are overwritten only when their content changed; changed paths are printed. CLI arguments are files or directories (default "."); Termux.

## Interface
- _RGLIB_SKIP_DIRS: the standard prune set: .git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle.
- rglob(root, pattern="*", skip_dirs=None): scandir-based recursive fnmatch walker; never follows or returns symlinks; prunes skip dirs; silent on unreadable dirs; slashed patterns delegate to Path.rglob.
- CHAR_MAP: str.maketrans table implementing: alef with hamza above, below and wasla folded to plain alef; standalone hamza removed; teh marbuta to heh; Arabic kaf to keheh; Arabic yeh, alef maksura and the Pashto/Uyghur yeh variants to Farsi yeh; heh variants (including heh with yeh above and heh doachashmee) to heh; waw with hamza to waw; tatweel removed; Arabic-Indic digits zero through nine mapped to Persian digits zero through nine.
- INVISIBLE_AND_DIACRITICS_RE: compiled pattern removing tashkeel (U+064B through U+065F), superscript alef (U+0670), zero-width and directional marks (U+200B through U+200F), bidi overrides (U+202A through U+202E), bidi isolates (U+2066 through U+2069), the BOM (U+FEFF) and the soft hyphen (U+00AD).
- normalize_text(text: str) -> str: translate through CHAR_MAP, then remove matched characters.
- process_file(filepath: Path) -> str | None: read UTF-8 (UnicodeDecodeError, PermissionError and OSError return None); when normalization changed the text, write back UTF-8 and return "Updated: {filepath}"; otherwise None.
- iter_files(targets: list[str]) -> Iterator[Path]: existing files yield directly; directories yield rglob results excluding any path with a dot-prefixed component relative to the root (hidden files and everything under hidden directories); missing targets print "Warning: '{path}' not found." to stderr.
- main() -> None, exit 0; no files means a silent return.

## Behavior & Invariants
- Processing uses a ProcessPoolExecutor with executor.map(process_file, files, chunksize=16); every non-None result is printed.
- Only files whose content actually changed are rewritten and reported.

## Constraints
- ; no __future__ import. stdlib: fnmatch, os, pathlib, re, sys, typing; concurrent.futures.ProcessPoolExecutor imported lazily in main. No third-party deps.
- Entry: raise SystemExit(main()).
"""

from fnmatch import fnmatchcase
import os
from pathlib import Path
import re
import sys
from typing import Iterator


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


# Character replacement mapping
# Requested rules
# U+0626 -> U+06CC
# U+0622 -> U+0627
# U+0621 (Remove Hamza)
# U+0629 -> U+0647
# U+0643 -> U+06A9
# U+064A -> U+06CC
# Common extra Arabic/Persian variants not on standard keyboards
# Alef with Hamza above -> Alef
# Alef with Hamza below -> Alef
# Alef Wasla -> Alef
# Waw with Hamza above -> Waw
# Alef Maksura -> Farsi Yeh
# Pashto/Uyghur Yeh -> Farsi Yeh
# Pashto Yeh -> Farsi Yeh
# Heh with Yeh above -> Heh
# Ae -> Heh
# Heh Doachashmee -> Heh
# Kashida / Tatweel -> Remove
# Arabic/Extended-Arabic digits to Persian digits
CHAR_MAP = str.maketrans({
    "ئ": "ی",
    "آ": "ا",
    "ء": "",
    "ة": "ه",
    "ك": "ک",
    "ي": "ی",
    "أ": "ا",
    "إ": "ا",
    "ٱ": "ا",
    "ؤ": "و",
    "ى": "ی",
    "ې": "ی",
    "ۍ": "ی",
    "ۀ": "ه",
    "ە": "ه",
    "ھ": "ه",
    "ـ": "",
    "٠": "۰",
    "١": "۱",
    "٢": "۲",
    "٣": "۳",
    "٤": "۴",
    "٥": "۵",
    "٦": "۶",
    "٧": "۷",
    "٨": "۸",
    "٩": "۹",
})

# Regex to strip Arabic diacritics (Tashkeel) and invisible formatting characters
INVISIBLE_AND_DIACRITICS_RE = re.compile(r"[\u064B-\u065F\u0670\u200B-\u200F\u202A-\u202E\u2066-\u2069\uFEFF\u00AD]")


def normalize_text(text: str) -> str:
    return INVISIBLE_AND_DIACRITICS_RE.sub("", text.translate(CHAR_MAP))


def process_file(filepath: Path) -> str | None:
    try:
        original = filepath.read_text(encoding="utf-8")
    except (UnicodeDecodeError, PermissionError, OSError):
        return None

    normalized = normalize_text(original)

    if normalized != original:
        filepath.write_text(normalized, encoding="utf-8")
        return f"Updated: {filepath}"

    return None


def iter_files(targets: list[str]) -> Iterator[Path]:
    paths = [Path(t) for t in targets] if targets else [Path(".")]

    for path in paths:
        if path.is_file():
            yield path
        elif path.is_dir():
            for item in rglob(path, "*"):
                # Skip hidden files and anything inside hidden directories (e.g., .git)
                if any(part.startswith(".") for part in item.relative_to(path).parts):
                    continue
                if item.is_file():
                    yield item
        else:
            print(f"Warning: '{path}' not found.", file=sys.stderr)


def main() -> None:

    from concurrent.futures import ProcessPoolExecutor

    files = list(iter_files(sys.argv[1:]))
    if not files:
        return

    # Distribute file processing across available CPU cores
    with ProcessPoolExecutor() as executor:
        for result in executor.map(process_file, files, chunksize=16):
            if result:
                print(result)


if __name__ == "__main__":
    raise SystemExit(main())
