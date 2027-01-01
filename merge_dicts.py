#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a JSON dictionary converter and merger for word-translation files that normalizes and deduplicates translations, sorts output by word, and refuses to overwrite existing output targets.

## Goal
Three modes: one input without -o rewrites that file in place; one input with -o converts into a new file; two or more inputs merge into -o (default merged.json). Input JSON is an object mapping words to either a translation string or a list of translations; output is always {"word": [translation, ...]} sorted by word. Result lines go to stderr; exit 0 on success.

## Interface
- _CHAR_MAP translation table and normalize(text: str) -> str comparison key: map the Arabic yeh and alef maksura to the Persian yeh, the Arabic kaf to the Persian kaf, turn the zero-width non-joiner into a space for comparison only, drop RLM/LRM marks, Arabic diacritics, and the superscript alef; collapse whitespace runs to single spaces and strip; casefold.
- load_translations(path: Path) -> dict[str, list[str]]: JSON object required (ValueError "{path}: top-level JSON value must be an object"); string values become single-item lists; list values keep only string items; any other value type raises ValueError "{path}: value for key {key!r} must be a string or list of strings".
- merge(*dicts) -> dict[str, list[str]]: concatenate translations per word in first-seen order, drop translations whose normalized key is empty or already seen (keep the first occurrence), return a dict sorted by casefolded key.
- check_target_available(target: Path) -> None: raise SystemExit "error: refusing to overwrite existing file: {t}" plus an indented hint line when the target exists.
- write_json_atomic(path: Path, data: dict, *, indent: int = 2, ensure_ascii: bool = False) -> None: dh.atomic_write with format="json", passing indent and ensure_ascii through.
- main(argv: list[str] | None = None) -> int.

CLI: positional files (nargs +, type Path); -o/--output Path default None; -i/--indent int default 2; -e/--ensure-ascii store_true.

## Behavior & Invariants
- Single-file mode: missing input -> parser.error "input file not found: {src}". Without -o the in-place rewrite is the only permitted overwrite; with -o the target must not exist. Stderr message "Converted {src} -> {target}: {words} words ({pairs} translations)" where the in-place target is shown as "{src} (in place)".
- Merge mode: output defaults to merged.json and must not exist; additionally refuse with SystemExit "error: output file {o} is also an input file" when the resolved output equals any input file. Stderr message "Wrote {n} words ({pairs} translations) from {k} files to {out}".
- The same word across files merges into one combined, deduplicated translation list; word counts and translation totals in messages come from the merged result.

## Constraints
Stdlib argparse, json, pathlib, re, sys, typing. External dh.atomic_write (crash-safe write with JSON formatting).  and from __future__ import annotations required. Entrypoint raises SystemExit(main()).
"""

from __future__ import annotations
import argparse
import json
from pathlib import Path
import re
import sys
from typing import TYPE_CHECKING

from dh import atomic_write


# --- normalization -------------------------------------------------------

# Arabic/Persian look-alike characters -> canonical Persian form
# Arabic yeh      -> Persian yeh
# alef maksura    -> Persian yeh
# Arabic kaf      -> Persian kaf
# ZWNJ -> space (for comparison only)
# RLM
# LRM
# Arabic diacritics (fathatan)
_CHAR_MAP = str.maketrans({
    "ي": "ی",
    "ى": "ی",
    "ك": "ک",
    "\u200c": " ",
    "\u200f": "",
    "\u200e": "",
    "\u064b": "",
    "\u064c": "",
    "\u064d": "",
    "\u064e": "",
    "\u064f": "",
    "\u0650": "",
    "\u0651": "",
    "\u0652": "",
    "\u0670": "",
})

_WS_RE = re.compile(r"\s+")


def normalize(text: str) -> str:
    """Return a comparison key for a translation."""
    text = text.translate(_CHAR_MAP)
    text = _WS_RE.sub(" ", text).strip()
    return text.casefold()


# --- loading -------------------------------------------------------------


def load_translations(path: Path) -> dict[str, list[str]]:
    """Load a JSON file and normalize every value to a list of strings."""

    with path.open("r", encoding="utf-8") as f:
        raw = json.load(f)

    if not isinstance(raw, dict):
        msg = f"{path}: top-level JSON value must be an object"
        raise ValueError(msg)

    out: dict[str, list[str]] = {}
    for key, value in raw.items():
        if isinstance(value, str):
            out[key] = [value]
        elif isinstance(value, list):
            out[key] = [v for v in value if isinstance(v, str)]
        else:
            msg = f"{path}: value for key {key!r} must be a string or list of strings"
            raise ValueError(msg)
    return out


# --- merging / deduplication --------------------------------------------


def merge(*dicts: dict[str, list[str]]) -> dict[str, list[str]]:
    """
    Merge any number of {word: [translations]} mappings.

    For each word, concatenate all candidate translations and dedupe
    by their normalized form (keeping the first occurrence).
    """
    merged_raw: dict[str, list[str]] = {}
    for d in dicts:
        for word, translations in d.items():
            merged_raw.setdefault(word, []).extend(translations)

    merged: dict[str, list[str]] = {}
    for word, translations in merged_raw.items():
        seen: set[str] = set()
        unique: list[str] = []
        for t in translations:
            key = normalize(t)
            if key and key not in seen:
                seen.add(key)
                unique.append(t)
        merged[word] = unique

    # sort by key for stable, reviewable output
    return dict(sorted(merged.items(), key=lambda kv: kv[0].casefold()))


# --- output guards -------------------------------------------------------


def check_target_available(target: Path) -> None:
    """Refuse to proceed if `target` already exists on disk."""
    if target.exists():
        msg = (
            f"error: refusing to overwrite existing file: {target}\n"
            f"       remove it first, or pick a different name with -o"
        )
        raise SystemExit(msg)


# --- writing -------------------------------------------------------------


def write_json_atomic(path: Path, data: dict, *, indent: int = 2, ensure_ascii: bool = False) -> None:
    """Write JSON to `path` via ``dh.atomic_write``, so a crash can't corrupt the target."""

    atomic_write(path, data, format="json", indent=indent, ensure_ascii=ensure_ascii)


# --- CLI -----------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:

    parser = argparse.ArgumentParser(
        description="Convert (one file) or merge (two+ files) "
        "word/translation JSON files. Refuses to overwrite "
        "an existing -o target."
    )
    parser.add_argument("files", nargs="+", type=Path, help="one file (converted) or two+ files (merged)")
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        help="output file. In single-file mode defaults to "
        "in-place rewrite of the input; in merge mode "
        "defaults to 'merged.json'. Must not already exist.",
    )
    parser.add_argument("-i", "--indent", type=int, default=2, help="JSON indentation (default: 2)")
    parser.add_argument("-e", "--ensure-ascii", action="store_true", help="escape non-ASCII characters in output")
    args = parser.parse_args(argv)

    write_kwargs = dict(indent=args.indent, ensure_ascii=args.ensure_ascii)

    # ---- single-file mode ---------------------------------------------
    if len(args.files) == 1:
        src = args.files[0]
        if not src.is_file():
            parser.error(f"input file not found: {src}")

        if args.output is None:
            # in-place conversion: overwriting src is the whole point
            data = merge(load_translations(src))
            write_json_atomic(src, data, **write_kwargs)
            target_desc = f"{src} (in place)"
        else:
            # explicit output: must not clobber anything
            check_target_available(args.output)
            data = merge(load_translations(src))
            write_json_atomic(args.output, data, **write_kwargs)
            target_desc = str(args.output)

        total_pairs = sum(len(v) for v in data.values())
        print(f"Converted {src} -> {target_desc}: {len(data)} words ({total_pairs} translations)", file=sys.stderr)
        return 0

    # ---- merge mode ----------------------------------------------------
    output = args.output or Path("merged.json")
    check_target_available(output)

    # extra safety: refuse if the target collides with any input
    output_resolved = output.resolve()
    for p in args.files:
        if p.is_file() and p.resolve() == output_resolved:
            msg = f"error: output file {output} is also an input file"
            raise SystemExit(msg)

    loaded = [load_translations(p) for p in args.files]
    result = merge(*loaded)
    write_json_atomic(output, result, **write_kwargs)

    total_pairs = sum(len(v) for v in result.values())
    print(
        f"Wrote {len(result)} words ({total_pairs} translations) from {len(args.files)} files to {output}",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
