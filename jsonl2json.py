#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement jsonl2json, a stdlib-only Termux CLI that converts JSON Lines (.jsonl/.ndjson) files into JSON array documents, streaming record by record with atomic output replacement, parallel conversion in a fixed pool of 8 workers, and optional pretty-printing and lenient malformed-line handling.

## Goal
Convert each input file into a .json file containing an array of the parsed records. Inputs may be files or directories (default: the current directory, scanned recursively); directory inputs preserve their relative structure under an optional output directory. Per-file conversion streams both input and output so memory stays constant, and the destination is replaced atomically so no partial file survives a crash.

## Interface
CLI (argparse):
- Positional `inputs` (nargs "*", type Path): JSONL/NDJSON files and/or directories; no inputs means the current directory recursively.
- `-o` / `--output-dir` (type Path, default None): write converted files below this directory; without it outputs are written beside each source.
- `--indent` (int, default None): pretty-print with this indentation level.
- `--ensure-ascii` (store_true): escape non-ASCII characters in the generated JSON.
- `--skip-invalid` (store_true): skip malformed non-empty lines instead of failing the file.
- `--overwrite` (store_true): replace an existing output .json file.
- Exit codes: 2 when --indent is negative (stderr "error: --indent must be zero or greater"); 1 when any file failed; 0 otherwise.

Constants: `WORKERS` = 8 (fixed pool size); `JSONL_SUFFIXES` = {".jsonl", ".ndjson"} (suffix match is case-insensitive); `_RGLIB_SKIP_DIRS` = the standard heavy-directory set used as rglob's default.

Functions:
- `rglob(root, pattern="*", skip_dirs=None) -> list[Path]`: os.scandir-based recursive fnmatch matcher, never following symlinks, pruning skip_dirs; delegates to pathlib for patterns containing a slash.
- `parse_args() -> argparse.Namespace`.
- `is_jsonl_file(path: Path) -> bool`: regular file with a recognized lowercased suffix.
- `iter_jsonl_files(inputs: Iterable[Path]) -> Iterator[Path]`: resolve(strict=True) each input (missing or inaccessible inputs print a stderr warning and are skipped); a file yields itself once per resolved path; a directory yields each contained .jsonl/.ndjson file (resolved, deduplicated); anything else warns "skipping unsupported input".
- `destination_for(source: Path, *, output_dir: Path | None, input_roots: tuple[Path, ...]) -> Path`: output name is the source stem with .json suffix. Without output_dir: beside the source. With output_dir: among the directory roots that contain the source pick the deepest (most path parts) and place the output under output_dir plus that relative parent; if no root matches, output_dir / output_name.
- `encode_record(value: object, *, indent: int | None, ensure_ascii: bool) -> str`: json.dumps with the given ensure_ascii and indent; separators compact (comma/colon) only when indent is None.
- `convert_one(job: Job) -> Result`: convert one file (see Behavior).
- `main() -> int`.

Dataclasses (both frozen with slots): `Job` fields in order source: Path, destination: Path, indent: int or None, ensure_ascii: bool, skip_invalid: bool, overwrite: bool. `Result` fields in order source: Path, destination: Path, records_written: int, blank_lines: int, invalid_lines: int, error: str or None (default None).

Imports: argparse, collections.abc (Iterable, Iterator), dataclasses, fnmatch.fnmatchcase, json, multiprocessing, os, pathlib, sys, tempfile. Stdlib only.

## Behavior and Invariants
- Per-file conversion (convert_one): an existing destination without --overwrite is an error result "destination exists (use --overwrite): <path>" with zero counters. Otherwise create the destination's parent, then mkstemp in that parent with prefix "." + destination name and suffix ".tmp"; open the temp via its fd for UTF-8 text with newline translation disabled (newline set to the LF character) and the source with encoding utf-8-sig (BOM tolerated) and universal newlines. Write an opening bracket; for each line: blank lines increment blank_lines and are skipped; otherwise parse the stripped line with json.loads — on JSONDecodeError either skip (skip_invalid, incrementing invalid_lines) or raise ValueError formatted "<source>:<line number>: invalid JSON: <decoder message>". Each valid record is written after a comma when not first and after a newline when indenting, encoded via encode_record; with indentation a newline is written before the closing bracket; the array closes with a bracket followed by a newline; the output is flushed and fsynced before os.replace onto the destination. On success return the counters with no error. OSError, UnicodeError and ValueError become error results carrying str(exc); the temp file is always unlinked when it still exists. Empty input produces the valid array document with no records.
- Scheduling and deduplication: main builds a lazy Job generator that resolves each destination, skips (with stderr warning "skipping <source>; output collision at <destination>") any destination already produced by this run, and yields jobs consumed by mp.Pool(WORKERS).imap_unordered(convert_one, ..., chunksize=1). The main process validates --indent (>= 0) before starting.
- Output shape: each generated .json file is exactly one JSON array document. Records are pretty-printed when --indent is given (each record starting on its own line) and compact otherwise.
- Reporting: per result, "OK      <source> -> <destination> (N records[, skipped invalid lines: M])" on stdout or "FAILED  <source> -> <destination>" plus an indented error line on stderr; a final stderr summary "Finished: N file(s), N record(s), N invalid line(s) skipped, N failure(s).".
- Shebang `#!/data/data/com.termux/files/usr/bin/env python`, `from __future__ import annotations`, stdlib only, main guard with multiprocessing freeze_support() before raising SystemExit(main()).
"""

from __future__ import annotations
import argparse
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from fnmatch import fnmatchcase
import json
import multiprocessing as mp
import os
from pathlib import Path
import sys
import tempfile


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


WORKERS = 8
JSONL_SUFFIXES = {".jsonl", ".ndjson"}


@dataclass(frozen=True, slots=True)
class Job:
    source: Path
    destination: Path
    indent: int | None
    ensure_ascii: bool
    skip_invalid: bool
    overwrite: bool


@dataclass(frozen=True, slots=True)
class Result:
    source: Path
    destination: Path
    records_written: int
    blank_lines: int
    invalid_lines: int
    error: str | None = None


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Convert JSONL/NDJSON files to JSON arrays, streaming one record at a time. "
            "With no paths, recursively process JSONL files below the current directory."
        )
    )
    parser.add_argument("inputs", nargs="*", type=Path, help="Input JSONL/NDJSON files and/or directories.")
    parser.add_argument(
        "-o",
        "--output-dir",
        type=Path,
        help=(
            "Write converted files below this directory. Directory inputs preserve their "
            "relative structure. Defaults to writing beside each source file."
        ),
    )
    parser.add_argument("--indent", type=int, default=None, help="Pretty-print JSON using this indentation level.")
    parser.add_argument(
        "--ensure-ascii", action="store_true", help="Escape non-ASCII characters in the generated JSON."
    )
    parser.add_argument(
        "--skip-invalid",
        action="store_true",
        help="Skip malformed non-empty JSONL lines instead of failing the entire file.",
    )
    parser.add_argument("--overwrite", action="store_true", help="Replace an existing output .json file.")
    return parser.parse_args()


def is_jsonl_file(path: Path) -> bool:
    return path.is_file() and path.suffix.lower() in JSONL_SUFFIXES


def iter_jsonl_files(inputs: Iterable[Path]) -> Iterator[Path]:
    seen: set[Path] = set()

    for input_path in inputs:
        try:
            path = input_path.resolve(strict=True)
        except FileNotFoundError:
            print(f"warning: input does not exist: {input_path}", file=sys.stderr)
            continue
        except OSError as exc:
            print(f"warning: cannot access {input_path}: {exc}", file=sys.stderr)
            continue

        if is_jsonl_file(path):
            if path not in seen:
                seen.add(path)
                yield path
            continue

        if path.is_dir():
            try:
                candidates = rglob(path, "*")
                for candidate in candidates:
                    if not is_jsonl_file(candidate):
                        continue

                    resolved = candidate.resolve()
                    if resolved not in seen:
                        seen.add(resolved)
                        yield resolved
            except OSError as exc:
                print(f"warning: cannot traverse {path}: {exc}", file=sys.stderr)
            continue

        print(f"warning: skipping unsupported input (expected file or directory): {path}", file=sys.stderr)


def destination_for(source: Path, *, output_dir: Path | None, input_roots: tuple[Path, ...]) -> Path:
    output_name = source.with_suffix(".json").name

    if output_dir is None:
        return source.with_name(output_name)

    matching_roots: list[Path] = []
    for root in input_roots:
        if root.is_dir():
            try:
                source.relative_to(root)
            except ValueError:
                continue
            matching_roots.append(root)

    if matching_roots:
        root = max(matching_roots, key=lambda item: len(item.parts))
        relative_parent = source.relative_to(root).parent
        return output_dir / relative_parent / output_name

    return output_dir / output_name


def encode_record(value: object, *, indent: int | None, ensure_ascii: bool) -> str:
    return json.dumps(
        value, ensure_ascii=ensure_ascii, indent=indent, separators=None if indent is not None else (",", ":")
    )


def convert_one(job: Job) -> Result:
    source = job.source
    destination = job.destination

    if destination.exists() and not job.overwrite:
        return Result(
            source=source,
            destination=destination,
            records_written=0,
            blank_lines=0,
            invalid_lines=0,
            error=f"destination exists (use --overwrite): {destination}",
        )

    temp_path: Path | None = None
    records_written = 0
    blank_lines = 0
    invalid_lines = 0

    try:
        destination.parent.mkdir(parents=True, exist_ok=True)

        file_descriptor, temp_name = tempfile.mkstemp(
            prefix=f".{destination.name}.", suffix=".tmp", dir=destination.parent, text=True
        )
        temp_path = Path(temp_name)

        with (
            os.fdopen(file_descriptor, "w", encoding="utf-8", newline="\n") as output,
            source.open("r", encoding="utf-8-sig", newline=None) as input_file,
        ):
            output.write("[")

            for line_number, line in enumerate(input_file, start=1):
                stripped = line.strip()
                if not stripped:
                    blank_lines += 1
                    continue

                try:
                    record = json.loads(stripped)
                except json.JSONDecodeError as exc:
                    if job.skip_invalid:
                        invalid_lines += 1
                        continue

                    raise ValueError(f"{source}:{line_number}: invalid JSON: {exc.msg}") from exc

                if records_written:
                    output.write(",")

                if job.indent is not None:
                    output.write("\n")

                output.write(encode_record(record, indent=job.indent, ensure_ascii=job.ensure_ascii))
                records_written += 1

            if job.indent is not None and records_written:
                output.write("\n")

            output.write("]\n")
            output.flush()
            os.fsync(output.fileno())

        os.replace(temp_path, destination)
        temp_path = None

        return Result(
            source=source,
            destination=destination,
            records_written=records_written,
            blank_lines=blank_lines,
            invalid_lines=invalid_lines,
        )

    except (OSError, UnicodeError, ValueError) as exc:
        return Result(
            source=source,
            destination=destination,
            records_written=records_written,
            blank_lines=blank_lines,
            invalid_lines=invalid_lines,
            error=str(exc),
        )

    finally:
        if temp_path is not None:
            try:
                temp_path.unlink(missing_ok=True)
            except OSError:
                pass


def main() -> int:
    args = parse_args()

    if args.indent is not None and args.indent < 0:
        print("error: --indent must be zero or greater", file=sys.stderr)
        return 2

    raw_inputs = args.inputs if args.inputs else [Path.cwd()]

    resolved_roots: list[Path] = []
    for item in raw_inputs:
        try:
            resolved_roots.append(item.resolve(strict=True))
        except (FileNotFoundError, OSError):
            pass

    input_roots = tuple(resolved_roots)
    sources = iter_jsonl_files(raw_inputs)

    def jobs() -> Iterator[Job]:
        destinations: set[Path] = set()

        for source in sources:
            destination = destination_for(source, output_dir=args.output_dir, input_roots=input_roots).resolve()

            if destination in destinations:
                print(f"warning: skipping {source}; output collision at {destination}", file=sys.stderr)
                continue

            destinations.add(destination)
            yield Job(
                source=source,
                destination=destination,
                indent=args.indent,
                ensure_ascii=args.ensure_ascii,
                skip_invalid=args.skip_invalid,
                overwrite=args.overwrite,
            )

    completed = 0
    failed = 0
    records = 0
    skipped_invalid = 0

    with mp.Pool(processes=WORKERS) as pool:
        for result in pool.imap_unordered(convert_one, jobs(), chunksize=1):
            completed += 1
            records += result.records_written
            skipped_invalid += result.invalid_lines

            if result.error:
                failed += 1
                print(f"FAILED  {result.source} -> {result.destination}\n        {result.error}", file=sys.stderr)
            else:
                suffix = f", skipped invalid lines: {result.invalid_lines}" if result.invalid_lines else ""
                print(f"OK      {result.source} -> {result.destination} ({result.records_written} records{suffix})")

    print(
        f"\nFinished: {completed} file(s), {records} record(s), "
        f"{skipped_invalid} invalid line(s) skipped, {failed} failure(s).",
        file=sys.stderr,
    )
    return 1 if failed else 0


if __name__ == "__main__":
    mp.freeze_support()
    raise SystemExit(main())
