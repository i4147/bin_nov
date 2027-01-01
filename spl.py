#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement text_toolkit.py, a Termux subcommand-driven CLI that splits and merges text files six ways (character chunks, equal line parts, delimiter pieces, per-letter buckets, part-file reassembly, and directory merging).

## Goal
Provide one tool, prog name text_toolkit.py, that on Android/Termux splits large text files into parts whose names carry numeric suffixes, and reassembles them later. It never follows symlinks when walking, skips binary and empty files, and falls back to stdlib behavior when optional third-party packages are absent. It consolidates several older one-off scripts (range splitter, chunker, sentence splitter, line splitter, delimiter splitter, letter bucketizer, part merger, text merger) behind one argparse parser with subcommands.

## Interface
Module API (all public):
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: os.scandir-based recursive match, skips symlinks and skip_dirs (default _RGLIB_SKIP_DIRS: VCS, cache, venv, node_modules, build/dist/target, IDE dirs), silently returns empty on OSError, delegates patterns containing a slash to Path.rglob.
- setup_logging() -> None: remove default logger handlers and add a stderr sink at INFO with format "level: message".
- is_binary(path: Path) -> bool: use binaryornot.check.is_binary when installed; else read the first 1024 bytes and treat a NUL byte as binary; unreadable means not binary.
- read_text(path, encoding="utf-8", errors="ignore") -> Optional[str]: read text; on UnicodeDecodeError retry latin-1; on OSError return None.
- ensure_dir(path: Path) -> None: mkdir parents exist_ok.
- collect_files(inputs, recursive=True, extensions=None) -> list[Path]: empty inputs means cwd; files kept if extensions is None or their lowercased suffix minus dot is in the set; directories walked via rglob (recursive) or glob (not); dedupe preserving order.
- random_filename(ext="txt") -> str: 32-char uuid4 hex dot ext (dot txt when ext empty).
- _find_boundary(segment, order) -> Optional[int]: for each kind in order return the last sentence-boundary end (punctuation dot/exclamation/question followed by whitespace), else last whitespace-run end, else position after the final newline; None if none.
- _apply_strip(part, mode) -> str: rstrip for right, lstrip for left, strip for both, unchanged otherwise.
- split_text_range(text, min_chars, max_chars, boundary_order, strip_mode) -> list[str]; split_text_target_window(text, target, window, max_chars, boundary_order, strip_mode) -> list[str]; split_text_sentences(text, max_chars, tokenizer, strip_mode) -> list[str] (see Behavior).
- SplitCharsConfig dataclass: algorithm, min_chars, max_chars, boundary_order, strip_mode, target, window, tokenizer, output_dir, output_same_dir, pad_width, recursive, extensions.
- process_split_chars_file(path: Path, config: SplitCharsConfig) -> tuple[Path, int].
- cmd_split_chars / cmd_split_lines / cmd_split_delimiter / cmd_split_by_letter / cmd_merge_parts / cmd_merge_text, each taking argparse.Namespace and returning int.
- collect_part_files(paths) -> list[Path]; should_skip(path: Path) -> bool (dotfile or directory).
- build_parser() -> argparse.ArgumentParser; main(argv: Optional[Sequence[str]] = None) -> int.
Regex constants: PART_RE matches stem dot part digits; SENTENCE_RE matches sentence punctuation followed by whitespace; WHITESPACE_RE matches whitespace runs; WORD_RE matches non-whitespace runs with trailing whitespace, dotall.
CLI contract, prog text_toolkit.py, required subcommand (dest command):
- split-chars: inputs nargs * (default cwd); -o/--output default split_output; --output-same-dir flag; --no-recursive flag; --min-chars int 4900; --max-chars int 4990; --algorithm choice range/target-window/sentences default range; --target int 5000; --window int 500; --boundary-order string default sentence,whitespace (comma separated kinds: sentence, whitespace, newline); --strip choice none/left/right/both default right; --tokenizer choice nltk/regex/words default nltk; --pad-width int 3 (0 disables zero padding); --jobs int default cpu_count; --extensions nargs + (lowercased, dot stripped).
- split-lines: positional path, positional n int.
- split-delimiter: positional path, positional delimiter; -o/--output-dir (in-place when omitted); --prefix-delimiter flag; --suffix-delimiter flag; --strip default both.
- split-by-letter: positional path; -o/--output-dir default output.
- merge-parts: paths nargs *.
- merge-text: -e/--extensions nargs +; -c/--group flag.
Exit codes: 0 success; 1 for operational failures listed below; argparse errors exit 2; main prints help and returns 1 if no func attribute is set.

## Behavior and Invariants
split-chars: collect files, error log "No text files found to process" and return 1 when none; print the found count; build the config (boundary order split on commas, whitespace stripped, empties dropped). Per file: skip binary files (print "Skipping binary file: ..."), skip empty or whitespace-only text ("Skipping empty file: ..."), dispatch to the chosen algorithm; unknown algorithm raises ValueError. Output directory is the source file's parent with --output-same-dir else config.output_dir, created if needed; parts are written as stem_INDEX suffix with zero-padded index when pad_width > 0, UTF-8, and the count is printed as "Split NAME into N parts". Files with no parts print "No parts generated for: ...". jobs > 1 uses a ProcessPoolExecutor of that size and sums results as they complete, logging per-file failures without aborting; jobs <= 1 processes serially. Ends printing "Processing complete: X files split into Y parts", return 0.
range algorithm: validates min_chars >= 0 and max_chars > 0 (ValueError otherwise) and swaps them if reversed; repeatedly cuts a window from position plus min_chars to position plus max_chars, cuts at the last boundary found in that window per boundary_order, else at the hard max; a cut that does not advance falls back to position plus max_chars; the final remainder is emitted when within max_chars; empty stripped parts are dropped.
target-window algorithm: desired cut is position plus target; search the window desired minus window through desired plus window for the last boundary, else fall back to the nearest space or newline at or before desired; clamp the cut to position plus max_chars, and to at least position plus target when it would not advance; remainder handling as in range.
sentences algorithm: nltk sent_tokenize when tokenizer is nltk and nltk is installed; the words tokenizer uses WORD_RE findall; otherwise split after sentence punctuation followed by whitespace. Greedily pack sentences up to max_chars; oversize sentences are split by words, and single words longer than max_chars are hard-cut into max_chars slices; parts stripped per strip_mode (only when not none) and empties dropped.
split-lines: n must be positive, file must exist and not be binary, text read as strict UTF-8 (failures print to stderr and return 1). Split into n nearly equal slices of lines keeping line endings; the last part absorbs the remainder; part names zero-padded to the width of n; each written next to the source and printed as "Created: ...".
split-delimiter: empty delimiter, missing file, or unreadable file return 1 with stderr messages. Without -o the file is rewritten in place: every piece is stripped per mode and each line becomes piece, delimiter, newline. With -o each piece i goes to out_dir/stem_i suffix, optionally wrapped with the delimiter on the prefix and/or suffix, plus a trailing newline; each output path is printed.
split-by-letter: missing file returns 1. Create output dir and 26 writers named a.txt through z.txt; stream lines, skip blank-leading lines, route each line by its first character lowercased; always close all writers.
merge-parts: gather files whose names match stem dot part digits under the given paths (cwd when none); return 1 with "No .part files found" when none; group by resolved parent plus stem prefix, sort numerically, and concatenate in binary using 1 MiB reads into parent/prefix; print each output path.
merge-text: operate strictly on the current working directory's direct files (skip dotfiles and directories); apply the extension filter when given; skip binary files and files whose text is missing or whitespace-only; with nothing valid print "No files to merge." and return 0. Single output: a random uuid filename with the common extension when exactly one suffix is present and -e was omitted, else txt; write a "# File: relative-path" header before each file's text, append a newline when the text lacks one; print the merged count, byte count, and path. Group mode: create merged/ and write one random-named file per extension with the same header format.

## Constraints
Stdlib modules: argparse, dataclasses, fnmatch, os, pathlib, re, string, sys, typing, uuid, plus function-local concurrent.futures and multiprocessing imports. Optional third parties with fallbacks as described: binaryornot (binary sniff), nltk (sentence tokenizer), loguru (logging). . No future annotations import. Keep the scandir walk, the 1 MiB binary copy chunking, the dataclass config passed to workers, and keep all progress prints on stdout with operational errors on stderr. Everything streams or reads whole files in memory only when splitting text; part merging must stay binary-safe (no decoding).

## Known Issues
- The source calls logger.remove, logger.add, and logger.error without ever importing logger; it crashes in setup_logging and cmd_split_chars. Correct behavior: import loguru logger when available and otherwise bind a minimal stdlib-logging shim exposing remove, add, and error so the tool runs stdlib-only, per the module docstring's fallback promise.
- The random module is imported but never used; it may be dropped.
- The nargs + --extensions option means at least one value is required when used; with no extension filter all text files are eligible.
"""

import argparse
from dataclasses import dataclass
from fnmatch import fnmatchcase
import os
from pathlib import Path
import random
import re
import string
import sys
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple
import uuid

from loguru import logger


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


try:
    from binaryornot.check import is_binary as _is_binary
except ImportError:
    _is_binary = None

try:
    from nltk.tokenize import sent_tokenize as _sent_tokenize
except ImportError:
    _sent_tokenize = None

PART_RE = re.compile(r"^(?P<prefix>.+)\.part(?P<num>\d+)$")
SENTENCE_RE = re.compile(r"[.!?]\s+")
WHITESPACE_RE = re.compile(r"\s+")
WORD_RE = re.compile(r"\S+\s*", re.DOTALL)


def setup_logging() -> None:
    logger.remove()
    logger.add(sys.stderr, level="INFO", format="{level}: {message}")


def is_binary(path: Path) -> bool:
    if _is_binary is not None:
        return _is_binary(str(path))
    try:
        chunk = path.read_bytes()[:1024]
    except OSError:
        return False
    return b"\x00" in chunk


def read_text(path: Path, encoding: str = "utf-8", errors: str = "ignore") -> Optional[str]:
    try:
        return path.read_text(encoding=encoding, errors=errors)
    except UnicodeDecodeError:
        try:
            return path.read_text(encoding="latin-1", errors=errors)
        except OSError:
            return None
    except OSError:
        return None


def ensure_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def collect_files(inputs: Sequence[Path], recursive: bool = True, extensions: Optional[set[str]] = None) -> list[Path]:
    if not inputs:
        inputs = [Path.cwd()]
    result: list[Path] = []
    for p in inputs:
        if p.is_file():
            if extensions is None or p.suffix.lower().lstrip(".") in extensions:
                result.append(p)
        elif p.is_dir():
            iterator = rglob(p, "*") if recursive else p.glob("*")
            for f in iterator:
                if f.is_file():
                    if extensions is None or f.suffix.lower().lstrip(".") in extensions:
                        result.append(f)
    return list(dict.fromkeys(result))


def random_filename(ext: str = "txt") -> str:
    return f"{uuid.uuid4().hex}.{ext}" if ext else f"{uuid.uuid4().hex}.txt"


def _find_boundary(segment: str, order: Sequence[str]) -> Optional[int]:
    for kind in order:
        if kind == "sentence":
            matches = list(SENTENCE_RE.finditer(segment))
            if matches:
                return matches[-1].end()
        elif kind == "whitespace":
            matches = list(WHITESPACE_RE.finditer(segment))
            if matches:
                return matches[-1].end()
        elif kind == "newline":
            idx = segment.rfind("\n")
            if idx >= 0:
                return idx + 1
    return None


def _apply_strip(part: str, mode: str) -> str:
    if mode == "right":
        return part.rstrip()
    if mode == "left":
        return part.lstrip()
    if mode == "both":
        return part.strip()
    return part


def split_text_range(
    text: str, min_chars: int, max_chars: int, boundary_order: Sequence[str], strip_mode: str
) -> list[str]:
    if min_chars < 0 or max_chars <= 0:
        raise ValueError("min_chars must be >= 0 and max_chars > 0")
    if min_chars > max_chars:
        min_chars, max_chars = max_chars, min_chars
    parts: list[str] = []
    pos = 0
    n = len(text)
    while pos < n:
        if n - pos <= max_chars:
            part = _apply_strip(text[pos:], strip_mode)
            if part:
                parts.append(part)
            break
        search_start = min(pos + min_chars, n)
        search_end = min(pos + max_chars, n)
        segment = text[search_start:search_end]
        rel = _find_boundary(segment, boundary_order)
        cut = search_start + rel if rel is not None else search_end
        if cut <= pos:
            cut = min(pos + max_chars, n)
        part = _apply_strip(text[pos:cut], strip_mode)
        if part:
            parts.append(part)
        pos = cut
    return parts


def split_text_target_window(
    text: str, target: int, window: int, max_chars: int, boundary_order: Sequence[str], strip_mode: str
) -> list[str]:
    parts: list[str] = []
    pos = 0
    n = len(text)
    while pos < n:
        if n - pos <= max_chars:
            part = _apply_strip(text[pos:], strip_mode)
            if part:
                parts.append(part)
            break
        desired = pos + target
        search_start = max(pos, desired - window)
        search_end = min(n, desired + window)
        segment = text[search_start:search_end]
        rel = _find_boundary(segment, boundary_order)
        if rel is not None:
            cut = search_start + rel
        else:
            cut = desired
            for i in range(min(desired, n - 1), search_start - 1, -1):
                if text[i] in " \n\t":
                    cut = i + 1
                    break
        if cut > pos + max_chars:
            cut = pos + max_chars
        if cut <= pos:
            cut = min(pos + target, n)
        part = _apply_strip(text[pos:cut], strip_mode)
        if part:
            parts.append(part)
        pos = cut
    return parts


def split_text_sentences(text: str, max_chars: int, tokenizer: str, strip_mode: str) -> list[str]:
    if tokenizer == "nltk" and _sent_tokenize is not None:
        sentences = _sent_tokenize(text)
    elif tokenizer == "words":
        sentences = WORD_RE.findall(text)
    else:
        sentences = re.split(r"(?<=[.!?])\s+", text)
    parts: list[str] = []
    current = ""
    for sent in sentences:
        if len(current) + len(sent) <= max_chars:
            current += sent
        else:
            if current:
                parts.append(current)
            if len(sent) > max_chars:
                words = WORD_RE.findall(sent)
                chunk = ""
                for w in words:
                    if len(chunk) + len(w) <= max_chars:
                        chunk += w
                    else:
                        if chunk:
                            parts.append(chunk)
                        if len(w) > max_chars:
                            for i in range(0, len(w), max_chars):
                                parts.append(w[i : i + max_chars])
                            chunk = ""
                        else:
                            chunk = w
                if chunk:
                    parts.append(chunk)
                current = ""
            else:
                current = sent
    if current:
        parts.append(current)
    if strip_mode != "none":
        parts = [_apply_strip(p, strip_mode) for p in parts]
    return [p for p in parts if p]


@dataclass
class SplitCharsConfig:
    algorithm: str
    min_chars: int
    max_chars: int
    boundary_order: list[str]
    strip_mode: str
    target: int
    window: int
    tokenizer: str
    output_dir: Path
    output_same_dir: bool
    pad_width: int
    recursive: bool
    extensions: Optional[set[str]]


def process_split_chars_file(path: Path, config: SplitCharsConfig) -> tuple[Path, int]:
    if is_binary(path):
        print(f"Skipping binary file: {path}")
        return path, 0
    text = read_text(path)
    if not text or not text.strip():
        print(f"Skipping empty file: {path}")
        return path, 0
    if config.algorithm == "range":
        parts = split_text_range(text, config.min_chars, config.max_chars, config.boundary_order, config.strip_mode)
    elif config.algorithm == "target-window":
        parts = split_text_target_window(
            text, config.target, config.window, config.max_chars, config.boundary_order, config.strip_mode
        )
    elif config.algorithm == "sentences":
        parts = split_text_sentences(text, config.max_chars, config.tokenizer, config.strip_mode)
    else:
        raise ValueError(f"Unknown algorithm: {config.algorithm}")
    if not parts:
        print(f"No parts generated for: {path}")
        return path, 0
    out_dir = path.parent if config.output_same_dir else config.output_dir
    ensure_dir(out_dir)
    stem = path.stem
    suffix = path.suffix
    for i, part in enumerate(parts, 1):
        if config.pad_width > 0:
            name = f"{stem}_{i:0{config.pad_width}d}{suffix}"
        else:
            name = f"{stem}_{i}{suffix}"
        (out_dir / name).write_text(part, encoding="utf-8")
    print(f"Split {path.name} into {len(parts)} parts")
    return path, len(parts)


def cmd_split_chars(args: argparse.Namespace) -> int:
    import concurrent.futures

    inputs = [Path(p) for p in args.inputs] if args.inputs else [Path.cwd()]
    extensions = {e.lower().lstrip(".") for e in args.extensions} if args.extensions else None
    files = collect_files(inputs, recursive=not args.no_recursive, extensions=extensions)
    if not files:
        logger.error("No text files found to process")
        return 1
    print(f"Found {len(files)} file(s) to process")
    config = SplitCharsConfig(
        algorithm=args.algorithm,
        min_chars=args.min_chars,
        max_chars=args.max_chars,
        boundary_order=[x.strip() for x in args.boundary_order.split(",") if x.strip()],
        strip_mode=args.strip,
        target=args.target,
        window=args.window,
        tokenizer=args.tokenizer,
        output_dir=Path(args.output),
        output_same_dir=args.output_same_dir,
        pad_width=args.pad_width,
        recursive=not args.no_recursive,
        extensions=extensions,
    )
    total_parts = 0
    processed = 0
    if args.jobs > 1:
        with concurrent.futures.ProcessPoolExecutor(max_workers=args.jobs) as executor:
            futures = [executor.submit(process_split_chars_file, f, config) for f in files]
            for fut in concurrent.futures.as_completed(futures):
                try:
                    _path, n = fut.result()
                    total_parts += n
                    processed += 1
                except Exception as exc:
                    logger.error("Failed to process a file: {}", exc)
    else:
        for f in files:
            _path, n = process_split_chars_file(f, config)
            total_parts += n
            processed += 1
    print(f"Processing complete: {processed} files split into {total_parts} parts")
    return 0


def cmd_split_lines(args: argparse.Namespace) -> int:
    path = Path(args.path)
    n = args.n
    if n <= 0:
        print("n must be a positive integer", file=sys.stderr)
        return 1
    if not path.is_file():
        print(f"Error: file not found: {path}", file=sys.stderr)
        return 1
    if is_binary(path):
        print(f"Error: binary file '{path}' detected. Aborting.", file=sys.stderr)
        return 1
    try:
        text = path.read_text(encoding="utf-8")
    except Exception as exc:
        print(f"Failed to read input file: {exc}", file=sys.stderr)
        return 1
    lines = text.splitlines(keepends=True)
    total = len(lines)
    width = len(str(n))
    chunk_size = total // n
    stem = path.stem
    suffix = path.suffix
    parent = path.parent
    pos = 0
    for i in range(1, n + 1):
        end = total if i == n else pos + chunk_size
        part = "".join(lines[pos:end])
        out_name = f"{stem}_{str(i).zfill(width)}{suffix}"
        out_path = parent / out_name
        out_path.write_text(part, encoding="utf-8")
        print(f"Created: {out_path}")
        pos = end
    return 0


def cmd_split_delimiter(args: argparse.Namespace) -> int:
    path = Path(args.path)
    delim = args.delimiter
    if not delim:
        print("Error: delimiter cannot be empty", file=sys.stderr)
        return 1
    if not path.is_file():
        print(f"Error: file not found: {path}", file=sys.stderr)
        return 1
    text = read_text(path)
    if text is None:
        print(f"Error: could not read {path}", file=sys.stderr)
        return 1
    if args.output_dir is None:
        parts = text.split(delim)
        out_lines = []
        for part in parts:
            part = _apply_strip(part, args.strip)
            out_lines.append(part + delim + "\n")
        path.write_text("".join(out_lines), encoding="utf-8")
        print(f"{path} updated.")
    else:
        out_dir = Path(args.output_dir)
        ensure_dir(out_dir)
        stem = path.stem
        suffix = path.suffix
        parts = text.split(delim)
        for i, part in enumerate(parts):
            part = _apply_strip(part, args.strip)
            out_path = out_dir / f"{stem}{i}{suffix}"
            content = (delim if args.prefix_delimiter else "") + part + (delim if args.suffix_delimiter else "") + "\n"
            out_path.write_text(content, encoding="utf-8")
            print(f"{out_path} created")
    return 0


def cmd_split_by_letter(args: argparse.Namespace) -> int:
    path = Path(args.path)
    if not path.is_file():
        print(f"Error: file not found: {path}", file=sys.stderr)
        return 1
    out_dir = Path(args.output_dir)
    ensure_dir(out_dir)
    handles = {letter: (out_dir / f"{letter}.txt").open("w", encoding="utf-8") for letter in string.ascii_lowercase}
    try:
        with path.open(encoding="utf-8") as f:
            for line in f:
                stripped = line.lstrip()
                if not stripped:
                    continue
                first = stripped[0].lower()
                if first in handles:
                    handles[first].write(line)
    finally:
        for handle in handles.values():
            handle.close()
    return 0


def collect_part_files(paths: Sequence[Path]) -> list[Path]:
    if not paths:
        paths = [Path.cwd()]
    result: list[Path] = []
    for p in paths:
        if p.is_dir():
            result.extend(x for x in rglob(p, "*") if x.is_file() and PART_RE.match(x.name))
        elif p.is_file() and PART_RE.match(p.name):
            result.append(p)
    return result


def cmd_merge_parts(args: argparse.Namespace) -> int:
    paths = [Path(p) for p in args.paths] if args.paths else []
    part_files = collect_part_files(paths)
    if not part_files:
        print("No .part files found")
        return 1
    groups: dict[tuple[Path, str], list[tuple[int, Path]]] = {}
    for p in part_files:
        m = PART_RE.match(p.name)
        if not m:
            continue
        key = (p.parent.resolve(), m.group("prefix"))
        groups.setdefault(key, []).append((int(m.group("num")), p))
    outputs: list[Path] = []
    for (parent, prefix), items in groups.items():
        items.sort(key=lambda x: x[0])
        out_path = parent / prefix
        with out_path.open("wb") as out:
            for _num, part in items:
                with part.open("rb") as inp:
                    while True:
                        chunk = inp.read(1048576)
                        if not chunk:
                            break
                        out.write(chunk)
        outputs.append(out_path)
    for out in outputs:
        print(out)
    return 0


def should_skip(path: Path) -> bool:
    return path.name.startswith(".") or path.is_dir()


def cmd_merge_text(args: argparse.Namespace) -> int:
    cwd = Path.cwd()
    files = [f for f in cwd.iterdir() if f.is_file() and not should_skip(f)]
    if args.extensions:
        exts = {e.lower().lstrip(".") for e in args.extensions}
        files = [f for f in files if f.suffix.lower().lstrip(".") in exts]
    valid: list[tuple[Path, str]] = []
    for f in files:
        if is_binary(f):
            continue
        text = read_text(f)
        if text is not None and text.strip():
            valid.append((f, text))
    if not valid:
        print("No files to merge.")
        return 0
    if not args.group:
        ext = "txt"
        if args.extensions is None:
            suffixes = {f.suffix.lower().lstrip(".") for f, _ in valid}
            if len(suffixes) == 1:
                ext = next(iter(suffixes)) or "txt"
        out_path = cwd / random_filename(ext)
        total_bytes = 0
        with out_path.open("w", encoding="utf-8") as out:
            for f, text in valid:
                rel = f.relative_to(cwd)
                out.write(f"# File: {rel}\n")
                out.write(text)
                if not text.endswith("\n"):
                    out.write("\n")
                total_bytes += len(text)
        print(f"Merged {len(valid)} files ({total_bytes:,} bytes) into: {out_path}")
    else:
        out_dir = cwd / "merged"
        ensure_dir(out_dir)
        groups: dict[str, list[tuple[Path, str]]] = {}
        for f, text in valid:
            ext = f.suffix.lower().lstrip(".")
            groups.setdefault(ext, []).append((f, text))
        for ext, items in groups.items():
            out_path = out_dir / (random_filename(ext) if ext else random_filename("txt"))
            total_bytes = 0
            with out_path.open("w", encoding="utf-8") as out:
                for f, text in items:
                    rel = f.relative_to(cwd)
                    out.write(f"# File: {rel}\n")
                    out.write(text)
                    if not text.endswith("\n"):
                        out.write("\n")
                    total_bytes += len(text)
            print(f"Merged {len(items)} .{ext} files ({total_bytes:,} bytes) into: {out_path}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    import multiprocessing

    parser = argparse.ArgumentParser(prog="text_toolkit.py", description="Unified text splitting and merging toolkit.")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("split-chars", help="Split text files into character-based chunks.")
    p.add_argument("inputs", nargs="*", help="Input files or directories. Default: current directory.")
    p.add_argument("-o", "--output", default="split_output", help="Output directory. Default: split_output")
    p.add_argument("--output-same-dir", action="store_true", help="Write output files next to input files.")
    p.add_argument("--no-recursive", action="store_true", help="Do not search directories recursively.")
    p.add_argument("--min-chars", type=int, default=4900, help="Minimum characters per part. Default: 4900")
    p.add_argument("--max-chars", type=int, default=4990, help="Maximum characters per part. Default: 4990")
    p.add_argument(
        "--algorithm",
        choices=["range", "target-window", "sentences"],
        default="range",
        help="Splitting algorithm. Default: range",
    )
    p.add_argument(
        "--target", type=int, default=5000, help="Target chunk size for target-window/sentences. Default: 5000"
    )
    p.add_argument("--window", type=int, default=500, help="Window size for target-window. Default: 500")
    p.add_argument(
        "--boundary-order",
        default="sentence,whitespace",
        help="Comma-separated boundary preference: sentence, whitespace, newline. Default: sentence,whitespace",
    )
    p.add_argument(
        "--strip",
        choices=["none", "left", "right", "both"],
        default="right",
        help="Strip whitespace from parts. Default: right",
    )
    p.add_argument(
        "--tokenizer",
        choices=["nltk", "regex", "words"],
        default="nltk",
        help="Tokenizer for sentences algorithm. Default: nltk",
    )
    p.add_argument(
        "--pad-width", type=int, default=3, help="Zero-pad width for part numbers. 0 disables padding. Default: 3"
    )
    p.add_argument(
        "--jobs", type=int, default=multiprocessing.cpu_count(), help="Number of parallel jobs. Default: CPU count"
    )
    p.add_argument("--extensions", nargs="+", help="Only process these extensions.")
    p.set_defaults(func=cmd_split_chars)

    p = sub.add_parser("split-lines", help="Split a text file into N approximately equal line-based parts.")
    p.add_argument("path", help="Input file.")
    p.add_argument("n", type=int, help="Number of parts.")
    p.set_defaults(func=cmd_split_lines)

    p = sub.add_parser("split-delimiter", help="Split a text file by a delimiter.")
    p.add_argument("path", help="Input file.")
    p.add_argument("delimiter", help="Delimiter string.")
    p.add_argument("-o", "--output-dir", help="Output directory. If omitted, modify file in-place.")
    p.add_argument("--prefix-delimiter", action="store_true", help="Prefix each output part with the delimiter.")
    p.add_argument("--suffix-delimiter", action="store_true", help="Suffix each output part with the delimiter.")
    p.add_argument(
        "--strip",
        choices=["none", "left", "right", "both"],
        default="both",
        help="Strip whitespace from parts. Default: both",
    )
    p.set_defaults(func=cmd_split_delimiter)

    p = sub.add_parser("split-by-letter", help="Split lines into files named by first letter.")
    p.add_argument("path", help="Input file.")
    p.add_argument("-o", "--output-dir", default="output", help="Output directory. Default: output")
    p.set_defaults(func=cmd_split_by_letter)

    p = sub.add_parser("merge-parts", help="Merge .partNNN files back into original files.")
    p.add_argument("paths", nargs="*", help="Files or directories to scan. Default: current directory.")
    p.set_defaults(func=cmd_merge_parts)

    p = sub.add_parser("merge-text", help="Merge text files in current directory.")
    p.add_argument("-e", "--extensions", nargs="+", help="File extensions to merge (e.g., py cpp js).")
    p.add_argument(
        "-c",
        "--group",
        action="store_true",
        help="Group files by extension into separate output files in 'merged' directory.",
    )
    p.set_defaults(func=cmd_merge_text)

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not hasattr(args, "func"):
        parser.print_help()
        return 1
    setup_logging()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
