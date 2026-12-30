#!/data/data/com.termux/files/usr/bin/env python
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
