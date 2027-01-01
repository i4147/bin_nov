#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a filename translator that finds files with non-ASCII names, machine-translates the stems to English with a worker pool, and renames them deepest-first with collision-safe targets.

## Goal
Walk a directory (default ".") with fastwalk.walk_files, gather unique file names containing non-ASCII characters, translate each stem via deep_translator's GoogleTranslator (source auto, target en) using an 8-worker multiprocessing Pool dispatched in one of four styles, then rename files deepest-first, using dh.unique_path when a target already exists. Progress via tqdm, logging via loguru.

## Interface
Constants: DIRECTORY = "."; POOL_WORKERS = 8; POOL_METHODS = ("map", "starmap", "imap_unordered", "apply_async"); NamePair is the TypeAlias tuple[str, str]. NON_ENGLISH_PATTERN: a compiled regex matching any character outside the ASCII range 0x00 through 0x7F.
- is_english(text: str) -> bool: no non-ASCII match.
- translate_name(name: str) -> NamePair: split stem and suffix; English stems map to themselves; GoogleTranslator(source="auto", target="en").translate(stem); an empty result or any exception (logged at debug level as "Translation failed for '{stem}': {exc}") maps to itself. Returns (original, translated plus suffix).
- _translate_name_tuple(item: tuple[str]) -> NamePair: unwrap the one-element tuple for the map-style dispatches.
- _run_pool(names: Sequence[str], method: str) -> list[NamePair]: multiprocessing.pool.Pool(POOL_WORKERS); "map", "starmap", and "imap_unordered" dispatch over (name,) tuples (starmap calls translate_name directly, the others via _translate_name_tuple); "apply_async" submits translate_name per name and collects every result; an unknown method raises ValueError.
- _build_translation_map(paths, pool_method) -> dict[str, str]: unique sorted names containing any non-ASCII character; an empty set returns an empty dict; otherwise translate through _run_pool wrapped in tqdm (desc "Translating filenames") and build the mapping.
- rename_files(directory: Path, pool_method: str) -> None: a missing or non-directory target logs error "Not a directory: {directory}" and returns; no files logs info "No files found."; an empty map logs info "No non-English filenames found."; the rename pass iterates paths sorted by number of parts descending, skips unchanged mappings, renames to dh.unique_path(path.with_name(new_name)), and logs info "Renamed: {old} -> {new}" or error "Error renaming {name}: {exc}" on OSError.
- parse_args() -> argparse.Namespace (description is the module docstring); main() -> int, always 0. Entry: raise SystemExit(main()).

## CLI contract
--directory (default DIRECTORY): the directory to scan and rename. --pool-method (choices POOL_METHODS, default "map"): the multiprocessing pool dispatch style.

## Constraints
; from __future__ import annotations. Stdlib: argparse, collections.abc (Sequence), pathlib, re, typing (Final, TypeAlias), multiprocessing.pool (lazy). Third-party exactly: dh (unique_path), fastwalk (walk_files(root_str) yielding recursive path strings), deep_translator (GoogleTranslator), loguru, tqdm; all lazy-imported inside the functions that use them.
"""

from __future__ import annotations
import argparse
from collections.abc import Sequence
from pathlib import Path
import re
from typing import Final, TypeAlias

from dh import unique_path  # type: ignore[import-untyped]
from fastwalk import walk_files  # type: ignore[import-untyped]


DIRECTORY: Final[str] = "."
POOL_WORKERS: Final[int] = 8
POOL_METHODS: Final[tuple[str, ...]] = ("map", "starmap", "imap_unordered", "apply_async")

NON_ENGLISH_PATTERN: Final[re.Pattern[str]] = re.compile(r"[^\x00-\x7F]")

NamePair: TypeAlias = tuple[str, str]


def is_english(text: str) -> bool:
    return NON_ENGLISH_PATTERN.search(text) is None


def translate_name(name: str) -> NamePair:
    from deep_translator import GoogleTranslator  # type: ignore[import-untyped]
    from loguru import logger

    path = Path(name)
    stem = path.stem
    suffix = path.suffix

    if is_english(stem):
        return (name, name)

    try:
        translated = GoogleTranslator(source="auto", target="en").translate(stem)
        if not translated:
            return (name, name)
        return (name, translated + suffix)
    except Exception as exc:  # noqa: BLE001
        logger.debug(f"Translation failed for '{stem}': {exc}")
        return (name, name)


def _translate_name_tuple(item: tuple[str]) -> NamePair:
    return translate_name(item[0])


def _run_pool(names: Sequence[str], method: str) -> list[NamePair]:
    from multiprocessing.pool import AsyncResult, Pool

    with Pool(processes=POOL_WORKERS) as pool:
        if method == "map":
            return pool.map(_translate_name_tuple, [(name,) for name in names])

        if method == "starmap":
            return pool.starmap(translate_name, [(name,) for name in names])

        if method == "imap_unordered":
            return list(pool.imap_unordered(_translate_name_tuple, [(n,) for n in names]))

        if method == "apply_async":
            async_results: list[AsyncResult[NamePair]] = [pool.apply_async(translate_name, (name,)) for name in names]
            return [result.get() for result in async_results]

    raise ValueError(f"Unsupported pool method: {method}")


def _build_translation_map(paths: Sequence[Path], pool_method: str) -> dict[str, str]:
    from tqdm import tqdm

    unique_names: list[str] = sorted({path.name for path in paths if not is_english(path.name)})
    if not unique_names:
        return {}

    translation_map: dict[str, str] = {}
    for original, translated in tqdm(
        _run_pool(unique_names, pool_method), total=len(unique_names), desc="Translating filenames"
    ):
        translation_map[original] = translated
    return translation_map


def rename_files(directory: Path, pool_method: str) -> None:
    from loguru import logger

    if not directory.exists() or not directory.is_dir():
        logger.error(f"Not a directory: {directory}")
        return

    paths: list[Path] = [Path(p) for p in walk_files(str(directory))]
    if not paths:
        logger.info("No files found.")
        return

    translation_map = _build_translation_map(paths, pool_method)
    if not translation_map:
        logger.info("No non-English filenames found.")
        return

    for path in sorted(paths, key=lambda p: len(p.parts), reverse=True):
        new_name = translation_map.get(path.name)
        if new_name is None or new_name == path.name:
            continue

        new_path = unique_path(path.with_name(new_name))
        try:
            path.rename(new_path)
            logger.info(f"Renamed: {path.name} -> {new_path.name}")
        except OSError as exc:
            logger.error(f"Error renaming {path.name}: {exc}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", default=DIRECTORY, help="Directory to scan and rename.")
    parser.add_argument(
        "--pool-method", choices=POOL_METHODS, default="map", help="Multiprocessing pool method to use for translation."
    )
    return parser.parse_args()


def main() -> int:
    args: argparse.Namespace = parse_args()
    pool_method: str = args.pool_method
    directory: Path = Path(args.directory)

    rename_files(directory, pool_method)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
