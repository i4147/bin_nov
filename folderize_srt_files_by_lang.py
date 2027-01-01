#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a subtitle organizer that detects each .srt file's language with pycld2 on its cleaned subtitle text and moves the file into a per-language subfolder.

## Goal

Scan a directory recursively for .srt files, classify each file's language from its subtitle text (timing lines and numbering removed) using the CLD2 compact language detector, then move every classified file into a folder named "{language_name}_{language_code}" (lowercased) inside the scanned directory. Termux/Android CLI script; importable.

## Interface

- _RGLIB_SKIP_DIRS: set of heavy directory names (VCS dirs, caches, venvs, node_modules, site-packages, build/dist/target, editor dirs) skipped while scanning.
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: scandir-based recursive fnmatch matcher; skips symlinks and skip_dirs; silently tolerates unreadable directories; patterns containing a slash delegate to pathlib rglob; the root itself is never returned.
- get_srt_files(directory: Path) -> list[Path]: recursive rglob "*.srt" below the directory (subdirectories included).
- detect_language(file_path: Path) -> tuple[str, str] | None: imports pycld2 lazily (imported as cld2). Read the file as UTF-8, keep only lines that are non-blank, not purely digits (sequence numbers), and do not contain "-->" (timing lines), joined back with newlines. An empty result returns None. Run cld2.detect on the joined text, which yields (is_reliable, text_bytes_found, details); no details or an empty first tuple returns None; otherwise details[0] is a quadruple (language_name, language_code, percent, score) and the first two elements are taken. A language code of "un" or a lowercase name of "unknown" returns None. Success returns (language_name, language_code). Any exception prints "  Warning: Error reading {file_path.name}: {exception}" and returns None; the function never raises.
- organize_subtitles(directory: Path = Path.cwd()) -> None: print "Scanning directory: {directory.absolute()}" with a decorative marker; no .srt files prints "No .srt files found in the directory." (with marker) and returns; otherwise "Found {n} SRT file(s)" and a 70-character "=" rule. Per file: "Processing: {file name}" header, then either a check-marked "   Detected language: {lang_name} ({lang_code})" or "   Could not detect language" (warning marker). Group classified files under folder name "{lang_name}_{lang_code}".lower(). After the scan print a closing rule, a "Creating folders and moving files..." banner, then per folder in sorted key order: mkdir(exist_ok=True) inside the scanned directory, print the folder name uppercased with its file count, and rename each file into the folder printing "   {file name}" with an arrow marker; count total moves. Finish with "Complete! Moved {total} file(s) into {n} language folder(s).". Entry point under the main guard: organize_subtitles(); no exit code (always 0).

## Behavior & Invariants

- One CLD2 detection per file over the whole cleaned text (no batching, no multiprocessing).
- Only classified files are moved; undetectable files stay in place.
- Moves are plain renames within the tree; an existing destination file is overwritten.
- Detection failures, unknown-language results, and read errors are equivalent: the file is skipped with a warning, never a crash.

## Constraints

- Shebang: #!/data/data/com.termux/files/usr/bin/env python. This module does NOT use `from __future__ import annotations`.
- Stdlib: fnmatch, os, pathlib. Third-party: pycld2 (imported lazily as cld2; cld2.detect(text) returning the triple described above).
- Console output uses decorative emoji/markdown-style prefixes (magnifier, chart, folder, arrow, check, warning markers) and 70-character "=" rules as described.

## Known Issues

- The default parameter of organize_subtitles is Path.cwd() evaluated at import time. The correct behavior is resolving the current directory at call time (e.g. default None, substituted inside the function).
"""

from fnmatch import fnmatchcase
import os
from pathlib import Path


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


def get_srt_files(directory: Path) -> list[Path]:
    return list(rglob(directory, "*.srt"))


def detect_language(file_path: Path):
    import pycld2 as cld2

    try:
        with open(file_path, "r", encoding="utf-8") as f:
            content = f.read()

        lines = content.split("\n")
        subtitle_text = "\n".join(line for line in lines if line.strip() and not line.isdigit() and "-->" not in line)

        if not subtitle_text.strip():
            return None

        _is_reliable, _text_bytes_found, details = cld2.detect(subtitle_text)

        if not details or not details[0]:
            return None

        # details[0] = (language_name, language_code, percent, score)
        lang_name, lang_code, _percent, _score = details[0]

        if lang_code == "un" or lang_name.lower() == "unknown":
            return None

        return lang_name, lang_code

    except Exception as e:
        print(f"  ⚠ Error reading {file_path.name}: {e}")

    return None


def organize_subtitles(directory: Path = Path.cwd()) -> None:
    print(f"🔍 Scanning directory: {directory.absolute()}\n")

    srt_files = get_srt_files(directory)

    if not srt_files:
        print("❌ No .srt files found in the directory.")
        return

    print(f"📊 Found {len(srt_files)} SRT file(s)\n")
    print("=" * 70)

    language_folders = {}

    for file_path in srt_files:
        print(f"\n📄 Processing: {file_path.name}")

        result = detect_language(file_path)

        if result:
            lang_name, lang_code = result
            print(f"   ✓ Detected language: {lang_name} ({lang_code})")

            folder_name = f"{lang_name}_{lang_code}".lower()

            if folder_name not in language_folders:
                language_folders[folder_name] = []

            language_folders[folder_name].append(file_path)
        else:
            print(f"   ⚠ Could not detect language")

    print("\n" + "=" * 70)
    print(f"\n📁 Creating folders and moving files...\n")

    total_moved = 0

    for folder_name, files in sorted(language_folders.items()):
        folder_path = directory / folder_name
        folder_path.mkdir(exist_ok=True)

        print(f"📂 {folder_name.upper()} ({len(files)} file(s))")

        for file_path in files:
            new_path = folder_path / file_path.name
            file_path.rename(new_path)
            print(f"   ➜ {file_path.name}")
            total_moved += 1

    print(f"\n✅ Complete! Moved {total_moved} file(s) into {len(language_folders)} language folder(s).")


if __name__ == "__main__":
    organize_subtitles()
