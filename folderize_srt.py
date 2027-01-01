#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a subtitle organizer that detects the language of each .srt file in the current directory by majority vote over its subtitle lines and moves each file into a per-language subfolder.

## Goal

Scan a directory for .srt files, classify the natural language of each file using the lingua language detector running in a pool of worker processes, pick the most-voted language per file, then move each file into a folder named "{language_name}_{iso_code}" (lowercased) inside the scanned directory. Termux/Android CLI script; importable.

## Interface

Constants: BATCH_SIZE = 8 (subtitle lines per detection batch); _detector (per-process global, None until worker initialization).

- _init_worker(): worker initializer; builds the global _detector as lingua's LanguageDetectorBuilder.from_all_languages().build() so each pool process constructs the detector exactly once.
- _detect_batch(lines: list[str]) -> list[tuple[str, str | None, str | None]]: for each line, run _detector.detect_language_of; on success return (line, language.name, language.iso_code_639_1.name); on no detection or any exception return (line, None, None).
- get_srt_files(directory: Path) -> list[Path]: non-recursive glob "*.srt" directly inside directory.
- detect_language_majority_vote(file_path: Path, pool: Pool) -> tuple[str, str] | None: read the file as UTF-8; skip blank lines, subtitle timing lines (containing "-->"), and pure digit lines (sequence numbers); remaining stripped lines are the text corpus. No text lines returns None silently. Split into BATCH_SIZE chunks and classify them with pool.map(_detect_batch, ...). Count votes per language name (Counter) and record each name's ISO code. Print one progress line per detected line: spaces, "Line {n}: {lang} - " then the line quoted in double quotes (first 50 characters, with "..." appended when the line was truncated) (n counts all processed text lines, detected or not). Then print a statistics block: a decorative header, "      Total lines processed: {n}", "      Lines skipped: {skipped}", "      Language votes:", and per language in descending vote order "         {lang}: {count} votes ({pct:.1f}%)" where pct is relative to total processed lines. Return (most_common_name, most_common_iso). UTF-8 or IO errors print "  Warning: Error reading {file_path.name}: {e}" and return None.
- organize_subtitles(directory: Path = Path.cwd()) -> None: full pipeline. Prints the absolute scanned directory, "No .srt files found in the directory." and returns when there are none, otherwise the file count, "Using {cpu_count()} worker processes (batch size = {BATCH_SIZE})", and an 80-character separator. Per file: name header, dashed separator, detection (then "FINAL RESULT: {name} ({iso})" or "Could not detect language"), separator. Detected files are grouped under folder name "{lang_name}_{lang_code}".lower(). After detection completes, print a move-phase banner; for each folder in sorted key order: mkdir(exist_ok=True) inside the scanned directory, print the folder name uppercased with its file count, and Path.rename each file into it, printing each moved filename; finally "Complete! Moved {total} file(s) into {n} language folder(s).". Entry point under the main guard: organize_subtitles(); no exit code (always 0).

## Behavior & Invariants

- Detection runs in a multiprocessing Pool whose initializer builds the lingua detector once per process; batches (not single lines) cross the process boundary.
- Only subtitle text lines vote; timing and numbering lines never influence the result.
- Files with no detectable language are left in place; the move phase only touches classified files.
- Moves are plain renames within the same directory tree; an existing destination file is overwritten.

## Constraints

- Shebang: #!/data/data/com.termux/files/usr/bin/env python. No __future__ import in this module.
- Stdlib: collections (Counter), multiprocessing (Pool, cpu_count), pathlib. Third-party: lingua-language-detector (imported lazily inside the worker initializer: LanguageDetectorBuilder.from_all_languages().build(), .detect_language_of(text) returning a Language object with .name and .iso_code_639_1.name, or None).
- Console output uses decorative emoji/markdown-style prefixes (checkmark, chart, folder markers) and 80-character "=" / dash separator rules as described.

## Known Issues

- The default parameter of organize_subtitles is Path.cwd() evaluated at import time. The correct behavior is resolving the current directory at call time (e.g. default None, substituted inside the function).
"""

from collections import Counter
from multiprocessing import Pool, cpu_count
from pathlib import Path


BATCH_SIZE = 8
_detector = None


def _init_worker():
    from lingua import LanguageDetectorBuilder

    global _detector
    _detector = LanguageDetectorBuilder.from_all_languages().build()


def _detect_batch(lines: list[str]):
    out = []
    for line in lines:
        try:
            d = _detector.detect_language_of(line)
            if d:
                out.append((line, d.name, d.iso_code_639_1.name))
            else:
                out.append((line, None, None))
        except Exception:
            out.append((line, None, None))
    return out


def get_srt_files(directory: Path) -> list[Path]:
    return list(directory.glob("*.srt"))


def detect_language_majority_vote(file_path: Path, pool: Pool):
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            raw_lines = f.readlines()

        text_lines = []
        skipped_count = 0
        for line in raw_lines:
            s = line.strip()
            if not s or "-->" in s or s.isdigit():
                skipped_count += 1
                continue
            text_lines.append(s)

        if not text_lines:
            return None

        batches = [text_lines[i : i + BATCH_SIZE] for i in range(0, len(text_lines), BATCH_SIZE)]

        batch_results = pool.map(_detect_batch, batches)

        line_count = 0
        lang_counter = Counter()
        iso_lookup = {}
        for batch in batch_results:
            for line, name, iso in batch:
                line_count += 1
                if name:
                    lang_counter[name] += 1
                    iso_lookup[name] = iso
                    print(f'      Line {line_count}: {name} - "{line[:50]}{"..." if len(line) > 50 else ""}"')

        if lang_counter:
            most_common_name, _ = lang_counter.most_common(1)[0]
            most_common_iso = iso_lookup[most_common_name]

            print(f"\n   📊 Statistics:")
            print(f"      Total lines processed: {line_count}")
            print(f"      Lines skipped: {skipped_count}")
            print(f"      Language votes:")
            for lang_name, count in lang_counter.most_common():
                pct = (count / line_count) * 100
                print(f"         {lang_name}: {count} votes ({pct:.1f}%)")

            return (most_common_name, most_common_iso)

    except Exception as e:
        print(f"  ⚠ Error reading {file_path.name}: {e}")

    return None


def organize_subtitles(directory: Path = Path.cwd()) -> None:
    print(f"🔍 Scanning directory: {directory.absolute()}\n")

    srt_files = get_srt_files(directory)

    if not srt_files:
        print("❌ No .srt files found in the directory.")
        return

    print(f"📊 Found {len(srt_files)} SRT file(s)")
    print(f"⚙️  Using {cpu_count()} worker processes (batch size = {BATCH_SIZE})\n")
    print("=" * 80)

    language_folders = {}

    with Pool(initializer=_init_worker) as pool:
        for file_path in srt_files:
            print(f"\n📄 Processing: {file_path.name}")
            print("─" * 80)

            detected = detect_language_majority_vote(file_path, pool)

            if detected:
                lang_name, lang_code = detected
                print(f"\n   ✅ FINAL RESULT: {lang_name} ({lang_code})")

                folder_name = f"{lang_name}_{lang_code}".lower()
                language_folders.setdefault(folder_name, []).append(file_path)
            else:
                print(f"\n   ⚠ Could not detect language")

            print("=" * 80)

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
