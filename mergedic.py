#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a dictionary merger that combines same-direction JSON translation dicts (English-keyed or Persian-keyed), writes a merged JSON under a random name, and deletes the consumed inputs.

## Goal
Merge .json files (command-line args, or every .json in the cwd when none are given) into one object mapping each key to a list of unique translations in first-seen order. Files whose key language disagrees with the first accepted file's direction are skipped. Output is a fresh randomly named .json file; afterwards all input files are deleted.

## Interface
- ENGLISH_RE: compiled regex accepting strings that start with an ASCII letter and contain only ASCII letters, spaces, hyphens, apostrophes and dots.
- looks_english(text: str) -> bool.
- load_json(path: Path) -> dict: UTF-8 json.load; a non-object raises ValueError "{path} does not contain a JSON object (dict).".
- detect_direction(data: dict, path: Path) -> str: an empty dict raises ValueError "{path} is empty."; an English-key ratio >= 0.9 returns "en", <= 0.1 returns "fa"; otherwise a ValueError naming the mixed key counts and refusing the ambiguous file.
- unique_path(base: Path) -> Path: base when free, else "{stem}_{i}{suffix}" for i = 1, 2, ... .
- discover_inputs() -> list[Path]: the sorted .json glob of the cwd.
- collect_inputs(argv: list[str]) -> list[Path]: no args means discover (log an error and exit 1 when none, plus "No CLI args provided — merging {n} .json file(s) from cwd."); otherwise every argument must be an existing file, else log "File not found: {path}" and exit 1.
- normalize_value(value) -> list: lists are copied, anything else wrapped in a one-element list.
- main() -> None, exit 0 on success.

## Behavior & Invariants
- Direction is committed by the first direction-detectable file ("Detected direction '{d}' from {name}."); later files with a different direction are logged and skipped; files failing load or detection are skipped with logged reasons.
- Merge: per accepted file, per key, each normalized translation is appended unless already present.
- Nothing merged: log "Nothing to merge — no valid input files." and exit 1.
- Output: dh.get_random_filename() plus ".json", guarded by unique_path, written with json.dump(ensure_ascii=False, indent=2).
- Reporting: a success log with the merged-file count (inputs minus skipped), the direction, the output path and the unique-key count; when any key holds multiple translations, print "{n} key(s) have multiple translations.".
- Cleanup: every input path, including skipped ones, is unlinked best-effort (OSError logged), then a success log "Removed {n} input file(s).".

## Known Issues
- An origin map (key to first file) was recorded but never read; it may be omitted.

## Constraints
- ; no __future__ import. stdlib: collections.defaultdict, json, pathlib, re, sys.
- Third-party: dh.get_random_filename() -> random basename string without extension, collision-resistant; loguru (lazy imports; methods error, success, debug).
- Entry: raise SystemExit(main()).
"""

from collections import defaultdict
import json
from pathlib import Path
import re
import sys

from dh import get_random_filename


ENGLISH_RE = re.compile(r"^[A-Za-z][A-Za-z\s\-'.]*$")


def looks_english(text: str) -> bool:
    return bool(ENGLISH_RE.match(text))


def load_json(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise ValueError(f"{path} does not contain a JSON object (dict).")
    return data


def detect_direction(data: dict, path: Path) -> str:
    if not data:
        raise ValueError(f"{path} is empty.")

    en_count = sum(1 for k in data if looks_english(k))
    total = len(data)
    ratio = en_count / total

    if ratio >= 0.9:
        return "en"
    if ratio <= 0.1:
        return "fa"
    raise ValueError(
        f"{path} has mixed key languages ({en_count}/{total} English-looking keys). Refusing to merge ambiguous file."
    )


def unique_path(base: Path) -> Path:
    if not base.exists():
        return base
    stem = base.stem
    suffix = base.suffix
    i = 1
    while True:
        candidate = base.with_name(f"{stem}_{i}{suffix}")
        if not candidate.exists():
            return candidate
        i += 1


def discover_inputs() -> list[Path]:
    return sorted(Path.cwd().glob("*.json"))


def collect_inputs(argv: list[str]) -> list[Path]:
    from loguru import logger

    if not argv:
        paths = discover_inputs()
        if not paths:
            logger.error("No .json files found in the current directory.")
            sys.exit(1)
        print(f"No CLI args provided — merging {len(paths)} .json file(s) from cwd.")
        return paths

    paths = []
    for arg in argv:
        path = Path(arg)
        if not path.is_file():
            logger.error(f"File not found: {path}")
            sys.exit(1)
        paths.append(path)
    return paths


def normalize_value(value) -> list:
    if isinstance(value, list):
        return list(value)
    return [value]


def main():
    from loguru import logger

    input_paths = collect_inputs(sys.argv[1:])

    merged: dict[str, list] = defaultdict(list)
    origin: dict[str, Path] = {}
    direction: str | None = None
    direction_source: Path | None = None
    skipped: list[tuple[Path, str]] = []

    for path in input_paths:
        data = load_json(path)

        try:
            file_dir = detect_direction(data, path)
        except ValueError as e:
            logger.error(str(e))
            skipped.append((path, str(e)))
            continue

        if direction is None:
            direction = file_dir
            direction_source = path
            print(f"Detected direction '{direction}' from {path.name}.")
        elif file_dir != direction:
            msg = (
                f"{path.name} looks like a '{file_dir}' dict but we already "
                f"committed to '{direction}' (from {direction_source.name}). Skipping."
            )
            logger.error(msg)
            skipped.append((path, msg))
            continue

        for key, value in data.items():
            for translation in normalize_value(value):
                if translation not in merged[key]:
                    merged[key].append(translation)
            if key not in origin:
                origin[key] = path

    if not merged:
        logger.error("Nothing to merge — no valid input files.")
        sys.exit(1)

    merged = dict(merged)

    output_filename = get_random_filename() + ".json"
    output_path = unique_path(Path(output_filename))

    with output_path.open("w", encoding="utf-8") as f:
        json.dump(merged, f, ensure_ascii=False, indent=2)

    merged_files = len(input_paths) - len(skipped)
    logger.success(
        f"Merged {merged_files} file(s) (direction: {direction}) → {output_path} ({len(merged)} unique keys)"
    )

    multi = sum(1 for v in merged.values() if len(v) > 1)
    if multi:
        print(f"{multi} key(s) have multiple translations.")

    for path in input_paths:
        try:
            path.unlink()
            logger.debug(f"Deleted input file: {path}")
        except OSError as e:
            logger.error(f"Failed to delete {path}: {e}")

    logger.success(f"Removed {len(input_paths)} input file(s).")


if __name__ == "__main__":
    raise SystemExit(main())
