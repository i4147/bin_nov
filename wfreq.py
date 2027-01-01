#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a personal-dictionary builder that harvests words from text files under the current directory in a process pool, keeps the ones pyspellchecker does not know, and merges them into ~/.personal_dict.

## Goal
Run as python wfreq.py inside the tree to act on. Words missing from the spelling dictionary are appended, sorted and one per line, to the user's personal dictionary so later spell checks accept them. The module is also importable.

## Interface
- WORD_RE: a Unicode regex matching runs of letters (word characters excluding digits and underscore), optionally joined into multi-part words by an ASCII apostrophe or the right single quotation mark U+2019 followed by more letters (so don't and French elisions match as one word).
- _TEXT_CHARS: the byte set considered textual: 0x07 through 0x0D except 0x0B, plus 0x1B, plus 0x20 through 0xFF except 0x7F.
- _OUTPUT_PATH = Path.home() / .personal_dict; SKIP_FILE_SUFFIXES: a set of binary, archive, media, font, office and lock suffixes (.pyc, .so, .zip, .png, .mp4, .pdf, .ttf, .lock and similar).
- _is_binary(file_path: Path, chunk_size: int = 1024, threshold: float = 0.30) -> bool: unreadable files count as binary; an empty chunk does not; a NUL byte does; otherwise True when the share of non-textual bytes in the first chunk exceeds the threshold.
- _extract_words(file_path: Path) -> set[str]: read UTF-8 ignoring errors; every regex match stripped of surrounding apostrophes and lowercased, kept when longer than one character; unreadable files yield whatever was collected so far.
- _process_file(file_path_str: str) -> set[str]: skip symlinks, non-files, skipped suffixes (lowercased) and binary files; otherwise extract.
- _iter_candidate_files(root: Path, skip: Path) -> Iterator[Path]: Path.walk without following symlinks; prune directories named in dh.SKIP_DIRS and symlinked directories; skip the output path itself, symlinks, non-files and skipped suffixes.
- collect_words(root_dir: Path, output_path: Path, workers: int | None = None) -> set[str]: multiprocessing Pool (workers default the CPU count, minimum 1; chunksize max(1, len(files) divided by workers times 8, floor)); imap_unordered union of the per-file sets; KeyboardInterrupt terminates and joins the pool, then re-raises.
- filter_unknown_words(words: set[str]) -> set[str]: SpellChecker().unknown(words); on any exception fall back to a per-word membership test, skipping words whose check raises.
- _load_existing(path: Path) -> set[str]: stripped non-empty lines; missing or unreadable yields empty.
- save_words(words: Iterable[str], output_path: Path) -> int: merge with the existing content, return the number added, write the sorted union newline-joined (plus a trailing newline when non-empty) through dh.atomic_write.
- main() -> int; entry raises SystemExit(main()).

## Behavior & Invariants
- The root is always the current directory; the output is _OUTPUT_PATH.
- Stage failures print to stderr ("error while collecting words: ...", "error while filtering words: ...", "error while writing output: ...") and return 1; success prints four lines: total unique words found, words not in the pyspellchecker dictionary, new words added, and the output path; returns 0.
- dh helpers: SKIP_DIRS is the standard prune set of heavy directories; atomic_write(path, text) replaces the file content atomically as UTF-8 text.

## Constraints
Shebang line: #!/data/data/com.termux/files/usr/bin/env python. Must include from __future__ import annotations. Stdlib: pathlib, re, sys, typing; multiprocessing imported lazily. Third-party: dh (SKIP_DIRS, atomic_write) and spellchecker (SpellChecker, imported lazily).
"""

from __future__ import annotations
from pathlib import Path
import re
import sys
from typing import TYPE_CHECKING, Iterable, Iterator

from dh import SKIP_DIRS, atomic_write


WORD_RE = re.compile(r"[^\W\d_]+(?:['\u2019][^\W\d_]+)*", re.UNICODE)
_TEXT_CHARS = bytes({7, 8, 9, 10, 12, 13, 27} | (set(range(0x20, 0x100)) - {0x7F}))
_OUTPUT_PATH = Path.home() / ".personal_dict"
SKIP_FILE_SUFFIXES: set[str] = {
    ".pyc",
    ".pyo",
    ".pyd",
    ".so",
    ".dylib",
    ".dll",
    ".exe",
    ".bin",
    ".o",
    ".a",
    ".lib",
    ".class",
    ".jar",
    ".war",
    ".zip",
    ".tar",
    ".gz",
    ".bz2",
    ".xz",
    ".7z",
    ".rar",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".bmp",
    ".webp",
    ".ico",
    ".tif",
    ".tiff",
    ".svg",
    ".mp3",
    ".mp4",
    ".m4a",
    ".wav",
    ".ogg",
    ".flac",
    ".avi",
    ".mkv",
    ".mov",
    ".webm",
    ".pdf",
    ".doc",
    ".docx",
    ".xls",
    ".xlsx",
    ".ppt",
    ".pptx",
    ".woff",
    ".woff2",
    ".ttf",
    ".otf",
    ".eot",
    ".lock",
}


def _is_binary(file_path: Path, chunk_size: int = 1024, threshold: float = 0.30) -> bool:
    try:
        with file_path.open("rb") as f:
            chunk = f.read(chunk_size)
    except OSError:
        return True
    if not chunk:
        return False
    if b"\x00" in chunk:
        return True
    nontext = chunk.translate(None, _TEXT_CHARS)
    return (len(nontext) / len(chunk)) > threshold


def _extract_words(file_path: Path) -> set[str]:
    words: set[str] = set()
    try:
        with file_path.open("r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                for match in WORD_RE.findall(line):
                    token = match.strip("'\u2019").lower()
                    if len(token) > 1:
                        words.add(token)
    except OSError:
        return words
    return words


def _process_file(file_path_str: str) -> set[str]:
    path = Path(file_path_str)
    try:
        if path.is_symlink() or not path.is_file():
            return set()
        if path.suffix.lower() in SKIP_FILE_SUFFIXES:
            return set()
        if _is_binary(path):
            return set()
        return _extract_words(path)
    except OSError:
        return set()


def _iter_candidate_files(root: Path, skip: Path) -> Iterator[Path]:

    for dirpath, dirnames, filenames in root.walk(follow_symlinks=False):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not (dirpath / d).is_symlink()]
        for name in filenames:
            entry = dirpath / name
            try:
                if entry == skip:
                    continue
                if entry.is_symlink() or not entry.is_file():
                    continue
                if entry.suffix.lower() in SKIP_FILE_SUFFIXES:
                    continue
            except OSError:
                continue
            yield entry


def collect_words(root_dir: Path, output_path: Path, workers: int | None = None) -> set[str]:

    import multiprocessing as mp

    all_words: set[str] = set()
    files = [str(p) for p in _iter_candidate_files(root_dir, output_path)]
    if not files:
        return all_words
    if workers is None:
        workers = max(1, mp.cpu_count() or 1)
    chunksize = max(1, len(files) // (workers * 8))
    with mp.Pool(processes=workers) as pool:
        try:
            for word_set in pool.imap_unordered(_process_file, files, chunksize=chunksize):
                all_words.update(word_set)
        except KeyboardInterrupt:
            pool.terminate()
            pool.join()
            raise
    return all_words


def filter_unknown_words(words: set[str]) -> set[str]:

    from spellchecker import SpellChecker

    spell = SpellChecker()
    try:
        return set(spell.unknown(words))
    except Exception:
        unknown: set[str] = set()
        for word in words:
            try:
                if word not in spell:
                    unknown.add(word)
            except Exception:
                continue
        return unknown


def _load_existing(path: Path) -> set[str]:
    if not path.exists():
        return set()
    try:
        with path.open("r", encoding="utf-8", errors="ignore") as f:
            return {line.strip() for line in f if line.strip()}
    except OSError:
        return set()


def save_words(words: Iterable[str], output_path: Path) -> int:

    merged = _load_existing(output_path)
    before = len(merged)
    merged.update(words)
    added = len(merged) - before
    text = "\n".join(sorted(merged))
    if text:
        text += "\n"
    atomic_write(output_path, text)
    return added


def main() -> int:

    root_dir = Path.cwd()
    output_path = _OUTPUT_PATH
    try:
        all_words = collect_words(root_dir, output_path)
    except Exception as exc:
        print(f"error while collecting words: {exc}", file=sys.stderr)
        return 1
    try:
        unknown_words = filter_unknown_words(all_words)
    except Exception as exc:
        print(f"error while filtering words: {exc}", file=sys.stderr)
        return 1
    try:
        added = save_words(unknown_words, output_path)
    except OSError as exc:
        print(f"error while writing output: {exc}", file=sys.stderr)
        return 1
    print(f"Total unique words found: {len(all_words)}")
    print(f"Words not in pyspellchecker dictionary: {len(unknown_words)}")
    print(f"New words added to dictionary: {added}")
    print(f"Saved to: {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
