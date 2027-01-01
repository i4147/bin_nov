#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a CLI that converts SQL INSERT dump files into newline-delimited JSON files, scanning statements out of large inputs with a streaming character scanner and converting files in parallel worker processes.

## Goal

Termux CLI. Inputs: SQL files or directories (default: current directory, recursively, files with a .sql suffix case-insensitively). Output: one .jsonl file per input, written either beside each source or into --output-dir; each INSERT INTO statement becomes one JSON object per row tuple.

## Interface

Constants: READ_CHUNK_BYTES 1048576; DEFAULT_ENCODING "utf-8". Regex behavior: INSERT_START_RE (verbose, case-insensitive) matches INSERT (optionally IGNORE) INTO followed by a table name and optional parenthesized column list and then VALUES; table and column tokens may be backtick-quoted (with doubled backticks), double-quote-quoted (with doubled quotes), square-bracket-quoted, or bare word/dollar/dotted names. IDENTIFIER_RE recognizes one such quoted or plain identifier. INTEGER_RE matches optionally signed digit runs; FLOAT_RE matches optionally signed decimals and exponent forms.

Dataclasses (frozen, slots): Job(source: Path, destination: Path, overwrite: bool); Result(source: Path, destination: Path, rows: int = 0, error: str | None = None).

Functions (signatures per digest): rglob (scandir walker: no symlinks followed, heavy directories skipped, fnmatchcase on names); parse_args() -> argparse.Namespace; discover_sql_files(inputs) -> sorted list of unique resolved .sql paths (a file input lacking the .sql suffix, or a missing or inaccessible input, logs a warning and is skipped; OSError while inspecting logs a warning); output_path_for(source, output_dir) -> Path: stem plus .jsonl beside the source when output_dir is None, otherwise output_dir / stem + "_" + 8 lowercase hex digits derived from the parent directory path (built-in string hash masked to 32 bits) + .jsonl — because Python randomizes string hashing this suffix is stable within a run but may differ between interpreter runs; normalize_identifier(token) strips whitespace, unquotes backtick/double-quote/bracket forms (un-doubling embedded quotes), and returns the token unchanged when it matches nothing; split_top_level(text, separator=",") splits on separators that sit outside quotes and parentheses, treating a backslash inside a single-quoted span as escaping the next character and honoring doubled quotes, and strips each part; parse_columns(column_group) strips the outer parentheses, splits and normalizes, returning None for an absent or empty group; decode_sql_string(value) unquotes a single-quoted literal, un-doubles quotes, and replaces the MySQL backslash escape sequences for backslash, NUL, backspace, newline, carriage return, tab, ctrl-Z, quote and double-quote; parse_value(token) maps NULL to None, TRUE/FALSE to booleans, single-quoted tokens to decoded strings, integer and float matches to int and float (falling back to the raw token when conversion fails), else the stripped token; iter_insert_statements(path, encoding, chunk_bytes=READ_CHUNK_BYTES) yields candidate statements using a codecs incremental decoder with errors="replace", a per-character scanner tracking single/double/backtick quote state across chunk boundaries, treating a semicolon outside quotes as the statement end, and yielding a statement only when INSERT_START_RE matches (the decoded tail is flushed at end of input); extract_tuples(values_text) yields the inner text of each top-level parenthesized group, quote-aware and honoring backslash escapes inside single quotes; rows_from_statement(statement) yields one dict per tuple: table is the last dotted component of the matched table name, normalized; with no column list the row is {"_table": table, "_values": [values]}, otherwise {"_table": table} plus each column mapped to the value at its index (None when values run short) plus "_extra_values" (list) when values outnumber columns; convert_file(job, encoding, strict) -> Result; worker(payload) = convert_file applied to the tuple; main() -> int.

CLI: positionals inputs nargs="*" type=Path; -o/--output-dir type=Path; -O/--overwrite store_true; -e/--encoding default utf-8; -s/--strict store_true. __main__ calls multiprocessing.freeze_support() then exits with main()'s code.

## Behavior & Invariants

- Rows are serialized with json.dumps(ensure_ascii=False, separators=(",", ":"), allow_nan=False) plus a newline; serialization failures (for example an infinity produced by float parsing) count as malformed INSERT data: in strict mode the exception propagates into the Result error, otherwise a "Skipping malformed INSERT in <file>" warning is logged and that statement is dropped.
- An existing destination is skipped with Result error "output exists (use --overwrite)" unless --overwrite.
- Each file's lines are accumulated and written in a single atomic_write(destination, text, trailing_newline=False) — there is never a partial output file. Any other exception becomes a Result error of the form "ExceptionType: message".
- Execution: a Pool of MAX_WORKERS (from dh) processes consumes jobs through imap_unordered with chunksize = max(1, min(32, len(jobs) // (MAX_WORKERS * 4) or 1)); per-file errors are logged, successes print a progress line; a final summary counts files, rows and failures. Exit 1 when any file failed, 0 otherwise; no .sql files found logs an error and exits 2.

## Known Issues

main() passes printf-style templates to print() for the progress and summary lines, so the literal percent placeholders are printed next to the values; the intended output interpolates them, giving lines of the form "source -> destination (N rows)" and "Completed: X file(s), Y row(s), Z failure(s).". Also note the statement scanner closes its quote state on a backslash-escaped quote (unlike split_top_level and extract_tuples, which honor escapes); both behaviors are as specified.

## Spec Gaps

None beyond the above; the --encoding option is applied to the incremental decoder only.
"""

from __future__ import annotations
import argparse
import codecs
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from fnmatch import fnmatchcase
import json
from multiprocessing import Pool, freeze_support
import os
from pathlib import Path
import re
from typing import TYPE_CHECKING, Any

from dh import MAX_WORKERS, atomic_write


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


READ_CHUNK_BYTES: int = 1024 * 1024
DEFAULT_ENCODING: str = "utf-8"
INSERT_START_RE = re.compile(
    r"""
    \bINSERT\s+(?:IGNORE\s+)?INTO\s+
    (?P<table>
        (?:`(?:``|[^`])*`|"(?:""|[^"])*"|\[[^\]]+\]|[\w$.]+)
        (?:\s*\.\s*(?:`(?:``|[^`])*`|"(?:""|[^"])*"|\[[^\]]+\]|[\w$]+))?
    )
    \s*
    (?P<columns>
        \(
            (?:
                `(?:``|[^`])*` |
                "(?:""|[^"])*" |
                \[[^\]]+\] |
                [^()]
            )*
        \)
    )?
    \s+VALUES\s*
    """,
    re.IGNORECASE | re.VERBOSE,
)
IDENTIFIER_RE = re.compile(
    r"""
    ^\s*
    (?:
        `(?P<backtick>(?:``|[^`])*)` |
        "(?P<doublequote>(?:""|[^"])*)" |
        \[(?P<bracket>[^\]]+)\] |
        (?P<plain>[\w$]+)
    )
    \s*$
    """,
    re.VERBOSE,
)
INTEGER_RE = re.compile(r"^[+-]?\d+$")
FLOAT_RE = re.compile(r"^[+-]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][+-]?\d+)?$")


@dataclass(frozen=True, slots=True)
class Job:
    source: Path
    destination: Path
    overwrite: bool


@dataclass(frozen=True, slots=True)
class Result:
    source: Path
    destination: Path
    rows: int = 0
    error: str | None = None


def parse_args() -> argparse.Namespace:

    parser = argparse.ArgumentParser(
        description=("Convert SQL INSERT dump files to streaming newline-delimited JSON using eight worker processes.")
    )
    parser.add_argument(
        "inputs", nargs="*", type=Path, help="SQL files or directories. Defaults to the current directory recursively."
    )
    parser.add_argument(
        "-o",
        "--output-dir",
        type=Path,
        help=("Directory for generated .jsonl files. By default, output is written beside each source SQL file."),
    )
    parser.add_argument(
        "-O", "--overwrite", action="store_true", help="Replace an existing output file instead of skipping it."
    )
    parser.add_argument(
        "-e", "--encoding", default=DEFAULT_ENCODING, help=f"Input encoding, default: {DEFAULT_ENCODING}."
    )
    parser.add_argument("-s", "--strict", action="store_true", help="Fail a file when malformed INSERT data is found.")
    return parser.parse_args()


def discover_sql_files(inputs: Sequence[Path]) -> list[Path]:

    from loguru import logger

    roots = list(inputs) if inputs else [Path.cwd()]
    discovered: set[Path] = set()
    for root in roots:
        try:
            if root.is_file():
                if root.suffix.lower() == ".sql":
                    discovered.add(root.resolve())
                else:
                    logger.warning("Skipping non-SQL file: {}", root)
            elif root.is_dir():
                for path in rglob(root, "*"):
                    try:
                        if path.is_file() and path.suffix.lower() == ".sql":
                            discovered.add(path.resolve())
                    except OSError as exc:
                        logger.warning("Cannot inspect {}: {}", path, exc)
            else:
                logger.warning("Input does not exist or is inaccessible: {}", root)
        except OSError as exc:
            logger.warning("Cannot inspect input {}: {}", root, exc)
    return sorted(discovered)


def output_path_for(source: Path, output_dir: Path | None) -> Path:
    filename = f"{source.stem}.jsonl"
    if output_dir is None:
        return source.with_name(filename)
    suffix = f"{source.stem}_{abs(hash(str(source.parent))) & 0xFFFFFFFF:08x}.jsonl"
    return output_dir / suffix


def normalize_identifier(token: str) -> str:
    token = token.strip()
    match = IDENTIFIER_RE.match(token)
    if not match:
        return token
    groups = match.groupdict()
    if groups["backtick"] is not None:
        return groups["backtick"].replace("``", "`")
    if groups["doublequote"] is not None:
        return groups["doublequote"].replace('""', '"')
    if groups["bracket"] is not None:
        return groups["bracket"]
    return groups["plain"] or token


def split_top_level(text: str, separator: str = ",") -> list[str]:
    result: list[str] = []
    start = 0
    depth = 0
    quote: str | None = None
    i = 0
    while i < len(text):
        char = text[i]
        if quote is not None:
            if char == "\\" and quote == "'" and i + 1 < len(text):
                i += 2
                continue
            if char == quote:
                if i + 1 < len(text) and text[i + 1] == quote:
                    i += 2
                    continue
                quote = None
            i += 1
            continue
        if char in ("'", '"', "`"):
            quote = char
        elif char == "(":
            depth += 1
        elif char == ")" and depth > 0:
            depth -= 1
        elif char == separator and depth == 0:
            result.append(text[start:i].strip())
            start = i + 1
        i += 1
    result.append(text[start:].strip())
    return result


def parse_columns(column_group: str | None) -> list[str] | None:
    if column_group is None:
        return None
    content = column_group.strip()[1:-1]
    columns = [normalize_identifier(column) for column in split_top_level(content) if column.strip()]
    return columns or None


def decode_sql_string(value: str) -> str:
    content = value[1:-1].replace("''", "'")
    replacements = {
        r"\\": "\\",
        r"\0": "\0",
        r"\b": "\b",
        r"\n": "\n",
        r"\r": "\r",
        r"\t": "\t",
        r"\Z": "\x1a",
        r"\'": "'",
        r"\"": '"',
    }
    for escaped, replacement in replacements.items():
        content = content.replace(escaped, replacement)
    return content


def parse_value(token: str) -> Any:
    value = token.strip()
    upper = value.upper()
    if upper == "NULL":
        return None
    if upper == "TRUE":
        return True
    if upper == "FALSE":
        return False
    if len(value) >= 2 and value[0] == "'" and value[-1] == "'":
        return decode_sql_string(value)
    if INTEGER_RE.fullmatch(value):
        try:
            return int(value)
        except ValueError:
            return value
    if FLOAT_RE.fullmatch(value):
        try:
            return float(value)
        except ValueError:
            return value
    return value


def iter_insert_statements(path: Path, encoding: str, chunk_bytes: int = READ_CHUNK_BYTES) -> Iterator[str]:

    decoder = codecs.getincrementaldecoder(encoding)(errors="replace")
    statement: list[str] = []
    quote: str | None = None
    with path.open("rb") as handle:
        while chunk := handle.read(chunk_bytes):
            text = decoder.decode(chunk)
            for char in text:
                statement.append(char)
                if quote is not None:
                    if char == quote:
                        quote = None
                    elif char == "\\" and quote == "'":
                        pass
                    continue
                if char in ("'", '"', "`"):
                    quote = char
                elif char == ";":
                    sql = "".join(statement)
                    statement.clear()
                    if INSERT_START_RE.search(sql):
                        yield sql
        tail = decoder.decode(b"", final=True)
        if tail:
            statement.append(tail)
    remaining = "".join(statement)
    if INSERT_START_RE.search(remaining):
        yield remaining


def extract_tuples(values_text: str) -> Iterator[str]:
    depth = 0
    quote: str | None = None
    start: int | None = None
    i = 0
    while i < len(values_text):
        char = values_text[i]
        if quote is not None:
            if char == "\\" and quote == "'" and i + 1 < len(values_text):
                i += 2
                continue
            if char == quote:
                if i + 1 < len(values_text) and values_text[i + 1] == quote:
                    i += 2
                    continue
                quote = None
            i += 1
            continue
        if char in ("'", '"', "`"):
            quote = char
        elif char == "(":
            if depth == 0:
                start = i + 1
            depth += 1
        elif char == ")" and depth:
            depth -= 1
            if depth == 0 and start is not None:
                yield values_text[start:i]
                start = None
        i += 1


def rows_from_statement(statement: str) -> Iterator[dict[str, Any]]:
    match = INSERT_START_RE.search(statement)
    if match is None:
        return
    table = normalize_identifier(match.group("table").split(".")[-1])
    columns = parse_columns(match.group("columns"))
    values_text = statement[match.end() :]
    for tuple_text in extract_tuples(values_text):
        values = [parse_value(item) for item in split_top_level(tuple_text)]
        if columns is None:
            row: dict[str, Any] = {"_table": table, "_values": values}
        else:
            row = {"_table": table}
            row.update({column: values[index] if index < len(values) else None for index, column in enumerate(columns)})
            if len(values) > len(columns):
                row["_extra_values"] = values[len(columns) :]
        yield row


def convert_file(job: Job, encoding: str, strict: bool) -> Result:

    from loguru import logger

    source = job.source
    destination = job.destination
    try:
        if destination.exists() and not job.overwrite:
            return Result(source, destination, error="output exists (use --overwrite)")
        lines: list[str] = []
        for statement in iter_insert_statements(source, encoding):
            try:
                for row in rows_from_statement(statement):
                    lines.append(json.dumps(row, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n")
            except (ValueError, TypeError) as exc:
                if strict:
                    raise
                logger.warning("Skipping malformed INSERT in {}: {}", source, exc)
        atomic_write(destination, "".join(lines), trailing_newline=False)
        return Result(source, destination, rows=len(lines))
    except Exception as exc:
        return Result(source, destination, error=f"{type(exc).__name__}: {exc}")


def worker(payload: tuple[Job, str, bool]) -> Result:
    return convert_file(*payload)


def main() -> int:

    from loguru import logger

    args = parse_args()
    files = discover_sql_files(args.inputs)
    if not files:
        logger.error("No .sql files found.")
        return 2
    output_dir = args.output_dir.resolve() if args.output_dir else None
    jobs = [
        Job(source=source, destination=output_path_for(source, output_dir), overwrite=args.overwrite)
        for source in files
    ]
    payloads = ((job, args.encoding, args.strict) for job in jobs)
    chunksize = max(1, min(32, len(jobs) // (MAX_WORKERS * 4) or 1))
    failures = 0
    total_rows = 0
    with Pool(processes=MAX_WORKERS) as pool:
        for result in pool.imap_unordered(worker, payloads, chunksize=chunksize):
            if result.error is not None:
                failures += 1
                logger.error("{}: {}", result.source, result.error)
            else:
                total_rows += result.rows
                print("%s -> %s (%d rows)", result.source, result.destination, result.rows)
    print("Completed: %d file(s), %d row(s), %d failure(s).", len(files), total_rows, failures)
    return 1 if failures else 0


if __name__ == "__main__":
    freeze_support()
    raise SystemExit(main())
