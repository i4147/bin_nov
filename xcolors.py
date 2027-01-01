#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a parallel CLI color scanner (prog extract_colors) that extracts CSS hex colors (#RGB, #RGBA, #RRGGBB, #RRGGBBAA) from text files and reports them per file or as a global palette in text, JSON, JSONL, CSV, TSV, Markdown, or HTML form.

## Goal

Grep-like tool for designers and themers on Termux: walk a set of files or directories, count hex color literals, and emit a normalized palette. Uses a fork-based multiprocessing pool over files, streams results as they complete, and writes to stdout or an output file.

## Interface

CLI: prog `extract_colors`, ArgumentDefaultsHelpFormatter, argument groups color detection / file selection / output / runtime. Positional paths (nargs "*", default current directory). Flags: -d/--dedupe; -n/--no-alpha; -e/--exclude-color COLOR (append); -E/--ext EXT (comma list); -x/--exclude-ext EXT (comma list); -X/--exclude PATTERN (append); -c/--exclude-from FILE; -s/--skip-binary; -m/--max-size BYTES; -N/--no-recurse; --hidden; -f/--follow-symlinks; -i/--paths-from-stdin; -F/--format choices csv,html,json,jsonl,md,text,tsv default text; -C/--counts; -S/--swatches; -O/--sort-by choices count,files,name default name; -t/--top N; -M/--min-count N default 1; -I/--min-files N default 1; -u/--unique; -l/--colors-only (aliases -L, --no-file-ref); -a/--case choices lower,upper default lower; -p/--pretty; -U/--nul; -H/--no-header; -A/--all; -o/--output FILE; -P/--fail-empty; -T/--stats; -w/--workers N default MAX_WORKERS (imported from the dh device helper library); -D/--dry-run; -v/--verbose; -q/--quiet; -V/--version (store_true, prints `extract_colors 2.1.0` and exits 0).

Dataclasses (frozen, slots unless noted): ScanConfig(dedupe, no_alpha, rgb_only); FileResult(path, counts or None, error or None); Options holding every rendering/filter choice listed above (recurse = not no_recurse, include_empty = all); Summary(files, with_colors, total_colors, failures, unique set) with render() producing `scanned N files[(F failures)], W with colors, T occurrences, U unique colors`.

Exit codes: 0 success including nothing matched when all inputs resolved; 1 when any input path failed to resolve, the exclude file or output file cannot be opened, scanning aborts unexpectedly, or --fail-empty found no colors; 130 on KeyboardInterrupt; 2 on usage validation errors. Validation rules (each logs an error and returns 2): workers, max-size, top, min-count, min-files must be >= 0; --sort-by files requires --unique; --min-files above 1 requires --unique.

## Behavior and Invariants

- Detection: a match is a hash followed by exactly 8, 6, 4, or 3 hexadecimal digits, not followed by another hex digit (longest alternatives first). Matching ignores case; normalization lowercases. Normalization pipeline: leading hash added when missing; with --no-alpha, 4- and 8-digit forms are dropped; with --colors-only (rgb_only), 3/4-digit forms are doubled per character and everything truncates to 6 digits; otherwise with --dedupe, 3/4-digit forms double per character and an 8-digit color ending in ff drops the ff. Without dedupe the raw lowercase form is kept.
- Chunked scanning: files are read in 1 MiB binary blocks decoded as UTF-8 with errors ignored; a 9-character carry overlaps block boundaries and matches whose end falls inside the previous carry are skipped, as are matches touching a non-final block end, so tokens split across blocks are never double-counted; per-file errors become FileResult errors (exception type and message), never crashes.
- File selection: nonexistent sources log errors and count toward a missing counter. Directories list direct children when --no-recurse, otherwise os.walk (following symlinks only with -f); hidden entries are skipped unless --hidden; files not matching include extensions (-E, dot-stripped lowercased suffix) or matching excluded extensions (-x) are dropped; -X patterns containing any of the glob characters match the file name or the whole path via fnmatch, plain patterns match exact path components; -c adds patterns from a file (blank lines and #-prefixed comments ignored; unreadable file exits 1); --max-size drops larger files; --skip-binary drops files containing a NUL byte in the first 8192 bytes; stat failures log and skip. -i appends stripped non-blank stdin lines to the paths (warns when stdin is a TTY). --dry-run prints one selected path per line plus an info line and exits 0. Empty selection logs a warning and exits 0, or 1 when inputs were missing.
- Per-file mode (default): each file's counts are filtered by --min-count and excluded colors, then truncated to --top N by descending count with name tiebreak; files with no surviving colors are omitted unless --all (an empty file prints just its path in text mode); survivors are sorted by name or count. The summary tracks scanned files, files with colors, total occurrences, unique colors, failures.
- Unique mode (--unique): aggregates totals per color across all files plus a per-color file count (excluded colors removed before aggregation), applies --min-count, --min-files, and a global --top, and sorts by name, count descending, or files descending with name tiebreak; records carry (color, count, files).
- Rendering: --colors-only overrides everything with one normalized color per line (lower or upper per --case), ignoring --format with a warning. Text mode: PATH, a tab, then space-separated tokens (color, or color:count with --counts, optionally preceded by a 3-cell ANSI 24-bit background swatch, ESC sequences, text format only). JSONL: one object per line with path and a colors map. JSON: an array (indent 2 with --pretty). CSV/TSV: csv.writer with comma or tab delimiter and newline line terminator, header row `path,color[,count]` suppressed by --no-header. Markdown: pipe table with the path backtick-quoted and internal pipe characters escaped; header suppressed by --no-header. HTML: the fixed HTML head constant (monospace stylesheet, swatch class), one section per file with an h3 title and list items (swatch span plus color, count suffix with --counts), and the fixed footer. Unique-mode variants emit color/count/files rows in the same formats (HTML uses a single Palette section). --nul terminates records with a NUL byte instead of a newline in line-oriented text/jsonl output (warned as ineffective for other formats).
- Warnings for contradictory flags: --swatches with --colors-only or non-text/html formats, --pretty outside JSON, --nul outside text/jsonl/colors-only, --no-header outside csv/tsv/md, --colors-only with a non-text --format.
- Runtime: validation, file collection, then a fork-context Pool of --workers processes with imap_unordered over (path, ScanConfig) jobs using chunksize max(1, min(64, files divided by workers times 8)). Results stream to the output as they arrive (unique mode aggregates first, then emits). BrokenPipeError logs at debug and is not an error; the output is flushed and, when it is a file, closed in a finally block. --stats writes the summary line to stderr; `Done: summary` logs at info.

## Constraints

- Shebang `#!/data/data/com.termux/files/usr/bin/env python`; `from __future__ import annotations`.
- Stdlib: argparse, collections.abc, contextlib, csv, dataclasses, fnmatch, html, json, os, pathlib, re, sys, typing (Final, TextIO, TYPE_CHECKING); multiprocessing get_context and loguru imported lazily inside main/functions.
- External contracts: `dh.MAX_WORKERS` (device-side helper library) is the only dh import and supplies the default worker count; loguru logger with stderr sink, level ERROR/INFO/DEBUG per quiet/default/verbose, level-padded format, colorized only on a TTY.
- Module constants that are part of the contract: version string 2.1.0, READ_SIZE 1 MiB, BINARY_PROBE 8192, MAX_HEX_DIGITS 8, CARRY_SIZE 9, the color regex, and the frozensets FORMATS, SORT_KEYS, CASES plus the HTML head/footer constants.
- Keep the carry-based block scanning (streaming, bounded memory), the fork pool, and the streaming emission order; keep per-file exception containment.
"""

from __future__ import annotations
import argparse
from collections.abc import Iterator
import contextlib
import csv
from dataclasses import dataclass, field
import fnmatch
import html
import json
import os
from pathlib import Path
import re
import sys
from typing import TYPE_CHECKING, Final, TextIO

from dh import MAX_WORKERS


__version__: Final[str] = "2.1.0"
READ_SIZE: Final[int] = 1 << 20
BINARY_PROBE: Final[int] = 8192
MAX_HEX_DIGITS: Final[int] = 8
CARRY_SIZE: Final[int] = MAX_HEX_DIGITS + 1
COLOR_RE: Final[re.Pattern[str]] = re.compile(
    r"#(?:[0-9A-Fa-f]{8}|[0-9A-Fa-f]{6}|[0-9A-Fa-f]{4}|[0-9A-Fa-f]{3})(?![0-9A-Fa-f])"
)
FORMATS: Final[frozenset[str]] = frozenset({"text", "json", "jsonl", "csv", "tsv", "md", "html"})
SORT_KEYS: Final[frozenset[str]] = frozenset({"name", "count", "files"})
CASES: Final[frozenset[str]] = frozenset({"lower", "upper"})
HTML_HEAD: Final[str] = (
    "<!DOCTYPE html><html><head><meta charset='utf-8'><title>Colors</title>"
    "<style>"
    "body{font-family:ui-monospace,monospace;padding:1em;}"
    ".sw{display:inline-block;width:1.5em;height:1em;vertical-align:middle;"
    "border:1px solid #bbb;margin-right:0.4em;border-radius:2px;}"
    "section{margin:1em 0;}"
    "h3{font-size:1em;margin:0.3em 0;}"
    "ul{margin:0;padding-left:0;list-style:none;}"
    "li{margin:0.15em 0;}"
    "</style></head><body>"
)
HTML_FOOT: Final[str] = "</body></html>\n"


@dataclass(frozen=True, slots=True)
class ScanConfig:
    dedupe: bool
    no_alpha: bool
    rgb_only: bool


@dataclass(frozen=True, slots=True)
class FileResult:
    path: Path
    counts: dict[str, int] | None
    error: str | None


@dataclass(frozen=True, slots=True)
class Options:
    dedupe: bool
    no_alpha: bool
    extensions: frozenset[str]
    exclude_exts: frozenset[str]
    excludes: tuple[str, ...]
    skip_binary: bool
    max_size: int | None
    fmt: str
    show_counts: bool
    swatches: bool
    sort_by: str
    top: int | None
    min_count: int
    min_files: int
    include_empty: bool
    unique: bool
    colors_only: bool
    case: str
    pretty: bool
    nul: bool
    no_header: bool
    recurse: bool
    hidden: bool
    follow_symlinks: bool
    exclude_colors: frozenset[str]


@dataclass(slots=True)
class Summary:
    files: int = 0
    with_colors: int = 0
    total_colors: int = 0
    failures: int = 0
    unique: set[str] = field(default_factory=set)

    def render(self) -> str:
        fail = f" ({self.failures} failures)" if self.failures else ""
        return (
            f"scanned {self.files} files{fail}, "
            f"{self.with_colors} with colors, "
            f"{self.total_colors} occurrences, "
            f"{len(self.unique)} unique colors"
        )


def _normalize(raw: str, config: ScanConfig) -> str | None:
    if not raw.startswith("#"):
        raw = "#" + raw
    digits = raw[1:].lower()
    if config.no_alpha and len(digits) in (4, 8):
        return None
    if config.rgb_only:
        if len(digits) in (3, 4):
            digits = "".join(c + c for c in digits)
        return "#" + digits[:6]
    if not config.dedupe:
        return "#" + digits
    if len(digits) in (3, 4):
        digits = "".join(c + c for c in digits)
    if len(digits) == 8 and digits[6:] == "ff":
        digits = digits[:6]
    return "#" + digits


def _extract(path: Path, config: ScanConfig) -> dict[str, int]:
    counts: dict[str, int] = {}
    carry = ""
    with path.open("rb") as handle:
        raw = handle.read(READ_SIZE)
        while raw:
            following = handle.read(READ_SIZE)
            is_final = not following
            text = carry + raw.decode("utf-8", "ignore")
            carry_len = len(carry)
            limit = len(text)
            for match in COLOR_RE.finditer(text):
                end = match.end()
                if end < carry_len:
                    continue
                if not is_final and end == limit:
                    continue
                normalized = _normalize(match.group(0), config)
                if normalized is None:
                    continue
                counts[normalized] = counts.get(normalized, 0) + 1
            carry = text[-CARRY_SIZE:]
            raw = following
    return counts


def process_file(job: tuple[Path, ScanConfig]) -> FileResult:
    path, config = job
    try:
        return FileResult(path=path, counts=_extract(path, config), error=None)
    except Exception as exc:
        return FileResult(path=path, counts=None, error=f"{type(exc).__name__}: {exc}")


def _is_binary(path: Path) -> bool:
    with path.open("rb") as handle:
        return b"\x00" in handle.read(BINARY_PROBE)


def _is_excluded(path: Path, patterns: tuple[str, ...]) -> bool:

    if not patterns:
        return False
    parts = path.parts
    for pattern in patterns:
        if any(ch in pattern for ch in "*?["):
            if fnmatch.fnmatch(path.name, pattern) or fnmatch.fnmatch(str(path), pattern):
                return True
        elif pattern in parts:
            return True
    return False


def _matches_extensions(path: Path, extensions: frozenset[str]) -> bool:
    if not extensions:
        return True
    return path.suffix.lower().lstrip(".") in extensions


def _iter_files(source: Path, opts: Options) -> Iterator[Path]:

    from loguru import logger

    if not source.is_dir():
        yield source
        return
    if not opts.recurse:
        try:
            for entry in source.iterdir():
                if not entry.is_file():
                    continue
                if not opts.hidden and entry.name.startswith("."):
                    continue
                yield entry
        except OSError as exc:
            logger.error("Cannot list {}: {}", source, exc)
        return
    for root, dirs, files in os.walk(source, followlinks=opts.follow_symlinks):
        if not opts.hidden:
            dirs[:] = [d for d in dirs if not d.startswith(".")]
        root_path = Path(root)
        for fname in files:
            if not opts.hidden and fname.startswith("."):
                continue
            yield root_path / fname


def collect_files(sources: list[Path], opts: Options) -> list[Path]:

    from loguru import logger

    files: list[Path] = []
    for source in sources:
        for candidate in _iter_files(source, opts):
            if _is_excluded(candidate, opts.excludes):
                continue
            if not _matches_extensions(candidate, opts.extensions):
                continue
            if opts.exclude_exts and candidate.suffix.lower().lstrip(".") in opts.exclude_exts:
                continue
            try:
                if opts.max_size is not None and candidate.stat().st_size > opts.max_size:
                    continue
                if opts.skip_binary and _is_binary(candidate):
                    continue
            except OSError as exc:
                logger.error("Cannot stat {}: {}", candidate, exc)
                continue
            files.append(candidate)
    return files


def _sort_items(counts: dict[str, int], sort_by: str) -> list[tuple[str, int]]:
    if sort_by == "count":
        return sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    return sorted(counts.items(), key=lambda kv: kv[0])


def _sort_unique(counts: dict[str, int], file_counts: dict[str, int], sort_by: str) -> list[tuple[str, int]]:
    if sort_by == "count":
        return sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    if sort_by == "files":
        return sorted(counts.items(), key=lambda kv: (-file_counts[kv[0]], kv[0]))
    return sorted(counts.items(), key=lambda kv: kv[0])


def _apply_filters(counts: dict[str, int], opts: Options) -> dict[str, int]:
    filtered = {c: n for c, n in counts.items() if n >= opts.min_count and c not in opts.exclude_colors}
    if opts.top is not None and len(filtered) > opts.top:
        top = sorted(filtered.items(), key=lambda kv: (-kv[1], kv[0]))[: opts.top]
        filtered = dict(top)
    return filtered


def _swatch(color: str) -> str:
    digits = color[1:]
    if len(digits) in (3, 4):
        digits = "".join(c + c for c in digits)
    r = int(digits[0:2], 16)
    g = int(digits[2:4], 16)
    b = int(digits[4:6], 16)
    return f"\x1b[48;2;{r};{g};{b}m   \x1b[0m"


def _display(color: str, opts: Options) -> str:
    return color.upper() if opts.case == "upper" else color


def _line_end(opts: Options) -> str:
    return "\0" if opts.nul else "\n"


def _stream_records(
    results: Iterator[FileResult], opts: Options, summary: Summary
) -> Iterator[tuple[Path, list[tuple[str, int]]]]:

    from loguru import logger

    for result in results:
        if result.error is not None:
            summary.failures += 1
            logger.error("Failed to process {}: {}", result.path, result.error)
            continue
        summary.files += 1
        counts = result.counts or {}
        filtered = _apply_filters(counts, opts)
        if filtered:
            summary.with_colors += 1
            summary.total_colors += sum(filtered.values())
            summary.unique.update(filtered.keys())
        if not filtered and not opts.include_empty:
            continue
        yield result.path, _sort_items(filtered, opts.sort_by)


def _aggregate_unique(results: Iterator[FileResult], opts: Options, summary: Summary) -> list[tuple[str, int, int]]:

    from loguru import logger

    totals: dict[str, int] = {}
    file_counts: dict[str, int] = {}
    for result in results:
        if result.error is not None:
            summary.failures += 1
            logger.error("Failed to process {}: {}", result.path, result.error)
            continue
        summary.files += 1
        counts = result.counts or {}
        kept = {c: n for c, n in counts.items() if c not in opts.exclude_colors}
        if kept:
            summary.with_colors += 1
            summary.total_colors += sum(kept.values())
            summary.unique.update(kept.keys())
        for color, count in kept.items():
            totals[color] = totals.get(color, 0) + count
            file_counts[color] = file_counts.get(color, 0) + 1
    filtered = {c: n for c, n in totals.items() if n >= opts.min_count and file_counts[c] >= opts.min_files}
    if opts.top is not None and len(filtered) > opts.top:
        top = sorted(filtered.items(), key=lambda kv: (-kv[1], kv[0]))[: opts.top]
        filtered = dict(top)
    ordered = _sort_unique(filtered, file_counts, opts.sort_by)
    return [(color, count, file_counts[color]) for color, count in ordered]


def _emit_stream(out: TextIO, records: Iterator[tuple[Path, list[tuple[str, int]]]], opts: Options) -> None:

    line_end = _line_end(opts)

    if opts.colors_only:
        for _path, items in records:
            out.writelines(f"{_display(color, opts)}{line_end}" for color, _count in items)
        return

    if opts.fmt == "text":
        for path, items in records:
            if not items:
                out.write(f"{path}{line_end}")
                continue
            parts: list[str] = []
            for color, count in items:
                shown = _display(color, opts)
                token = f"{shown}:{count}" if opts.show_counts else shown
                parts.append(f"{_swatch(color)} {token}" if opts.swatches else token)
            out.write(f"{path}\t{' '.join(parts)}{line_end}")
    elif opts.fmt == "jsonl":
        for path, items in records:
            payload = {"path": str(path), "colors": {_display(c, opts): n for c, n in items}}
            out.write(json.dumps(payload, ensure_ascii=False) + line_end)
    elif opts.fmt == "json":
        payloads = [{"path": str(path), "colors": {_display(c, opts): n for c, n in items}} for path, items in records]
        if opts.pretty:
            out.write(json.dumps(payloads, ensure_ascii=False, indent=2) + "\n")
        else:
            out.write(json.dumps(payloads, ensure_ascii=False) + "\n")
    elif opts.fmt in ("csv", "tsv"):
        delim = "," if opts.fmt == "csv" else "\t"
        writer = csv.writer(out, delimiter=delim, lineterminator="\n")
        if not opts.no_header:
            writer.writerow(["path", "color"] + (["count"] if opts.show_counts else []))
        for path, items in records:
            for color, count in items:
                row = [str(path), _display(color, opts)]
                if opts.show_counts:
                    row.append(str(count))
                writer.writerow(row)
    elif opts.fmt == "md":
        if not opts.no_header:
            header = ["File", "Color"] + (["Count"] if opts.show_counts else [])
            out.write("| " + " | ".join(header) + " |\n")
            out.write("|" + "|".join("---" for _ in header) + "|\n")
        for path, items in records:
            safe_path = f"`{str(path).replace('|', chr(92) + '|')}`"
            for color, count in items:
                cells = [safe_path, _display(color, opts)]
                if opts.show_counts:
                    cells.append(str(count))
                out.write("| " + " | ".join(cells) + " |\n")
    elif opts.fmt == "html":
        out.write(HTML_HEAD)
        for path, items in records:
            out.write(f"<section><h3>{html.escape(str(path))}</h3><ul>")
            for color, count in items:
                suffix = f" ({count})" if opts.show_counts else ""
                shown = _display(color, opts)
                out.write(f"<li><span class='sw' style='background:{shown}'></span>{shown}{suffix}</li>")
            out.write("</ul></section>")
        out.write(HTML_FOOT)


def _emit_unique(out: TextIO, records: list[tuple[str, int, int]], opts: Options) -> None:

    line_end = _line_end(opts)

    if opts.colors_only:
        out.writelines(f"{_display(color, opts)}{line_end}" for color, _count, _files in records)
        return

    if opts.fmt == "text":
        for color, count, _files in records:
            shown = _display(color, opts)
            token = f"{shown}:{count}" if opts.show_counts else shown
            if opts.swatches:
                out.write(f"{_swatch(color)} {token}{line_end}")
            else:
                out.write(f"{token}{line_end}")
    elif opts.fmt == "jsonl":
        for color, count, files in records:
            payload = {"color": _display(color, opts), "count": count, "files": files}
            out.write(json.dumps(payload, ensure_ascii=False) + line_end)
    elif opts.fmt == "json":
        payloads = [{"color": _display(color, opts), "count": count, "files": files} for color, count, files in records]
        if opts.pretty:
            out.write(json.dumps(payloads, ensure_ascii=False, indent=2) + "\n")
        else:
            out.write(json.dumps(payloads, ensure_ascii=False) + "\n")
    elif opts.fmt in ("csv", "tsv"):
        delim = "," if opts.fmt == "csv" else "\t"
        writer = csv.writer(out, delimiter=delim, lineterminator="\n")
        if not opts.no_header:
            writer.writerow(["color", "count", "files"])
        for color, count, files in records:
            writer.writerow([_display(color, opts), str(count), str(files)])
    elif opts.fmt == "md":
        if not opts.no_header:
            out.write("| Color | Count | Files |\n")
            out.write("|---|---|---|\n")
        for color, count, files in records:
            out.write(f"| {_display(color, opts)} | {count} | {files} |\n")
    elif opts.fmt == "html":
        out.write(HTML_HEAD)
        out.write("<section><h3>Palette</h3><ul>")
        for color, count, files in records:
            suffix = f" ({count} in {files} files)" if opts.show_counts else ""
            shown = _display(color, opts)
            out.write(f"<li><span class='sw' style='background:{shown}'></span>{shown}{suffix}</li>")
        out.write("</ul></section>")
        out.write(HTML_FOOT)


def _resolve_sources(inputs: list[str]) -> tuple[list[Path], int]:

    from loguru import logger

    sources = inputs or ["."]
    resolved: list[Path] = []
    missing = 0
    for source in sources:
        path = Path(source)
        if path.is_dir() or path.is_file():
            resolved.append(path)
        else:
            logger.error("Not a file or directory: {}", path)
            missing += 1
    return resolved, missing


def _build_parser() -> argparse.ArgumentParser:

    parser = argparse.ArgumentParser(
        prog="extract_colors",
        description="Extract CSS hex colors (#RGB, #RGBA, #RRGGBB, #RRGGBBAA) from files.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("paths", nargs="*", help="Files or directories to scan; defaults to the current directory")
    scan = parser.add_argument_group("color detection")
    scan.add_argument(
        "-d",
        "--dedupe",
        action="store_true",
        help="Normalize #abc -> #aabbcc, #abcd -> #aabbccdd, #rrggbbff -> #rrggbb",
    )
    scan.add_argument("-n", "--no-alpha", action="store_true", help="Ignore 4- and 8-digit hex with alpha")
    scan.add_argument(
        "-e",
        "--exclude-color",
        metavar="COLOR",
        action="append",
        default=[],
        help="Skip a specific color (repeatable). Normalized like extracted colors.",
    )
    sel = parser.add_argument_group("file selection")
    sel.add_argument("-E", "--ext", metavar="EXT", help="Comma-separated extensions to include (e.g. css,scss,html)")
    sel.add_argument("-x", "--exclude-ext", metavar="EXT", help="Comma-separated extensions to skip")
    sel.add_argument(
        "-X",
        "--exclude",
        metavar="PATTERN",
        action="append",
        default=[],
        help="Glob or path-component pattern to skip (repeatable)",
    )
    sel.add_argument(
        "-c",
        "--exclude-from",
        type=Path,
        metavar="FILE",
        help="Read additional exclude patterns from FILE (one per line)",
    )
    sel.add_argument(
        "-s", "--skip-binary", action="store_true", help="Skip files that look binary (NUL byte in first KB)"
    )
    sel.add_argument("-m", "--max-size", type=int, metavar="BYTES", help="Skip files larger than BYTES")
    sel.add_argument("-N", "--no-recurse", action="store_true", help="Do not descend into subdirectories")
    sel.add_argument("--hidden", action="store_true", help="Include hidden files and directories (skipped by default)")
    sel.add_argument("-f", "--follow-symlinks", action="store_true", help="Follow directory symlinks while recursing")
    sel.add_argument(
        "-i", "--paths-from-stdin", action="store_true", help="Read additional input paths from stdin (one per line)"
    )
    out = parser.add_argument_group("output")
    out.add_argument("-F", "--format", choices=sorted(FORMATS), default="text", help="Output format")
    out.add_argument("-C", "--counts", action="store_true", help="Include occurrence counts")
    out.add_argument("-S", "--swatches", action="store_true", help="Show ANSI color swatches (text format only)")
    out.add_argument(
        "-O", "--sort-by", choices=sorted(SORT_KEYS), default="name", help="Sort key ('files' requires --unique)"
    )
    out.add_argument(
        "-t", "--top", type=int, metavar="N", help="Only keep the top N colors (per file, or globally with --unique)"
    )
    out.add_argument(
        "-M", "--min-count", type=int, default=1, metavar="N", help="Drop colors with fewer than N occurrences"
    )
    out.add_argument(
        "-I",
        "--min-files",
        type=int,
        default=1,
        metavar="N",
        help="Drop colors seen in fewer than N files (--unique only)",
    )
    out.add_argument("-u", "--unique", action="store_true", help="Report a global palette across all files")
    out.add_argument(
        "-l",
        "--colors-only",
        "-L",
        "--no-file-ref",
        dest="colors_only",
        action="store_true",
        help=("Write one normalized #rrggbb color per line without file references (alpha is dropped)"),
    )
    out.add_argument("-a", "--case", choices=sorted(CASES), default="lower", help="Output case for hex colors")
    out.add_argument("-p", "--pretty", action="store_true", help="Pretty-print JSON output (indent 2)")
    out.add_argument(
        "-U", "--nul", action="store_true", help="Terminate line-oriented output with NUL instead of newline"
    )
    out.add_argument("-H", "--no-header", action="store_true", help="Suppress headers in csv/tsv/md formats")
    out.add_argument("-A", "--all", action="store_true", help="Include files that contain no colors")
    out.add_argument("-o", "--output", type=Path, metavar="FILE", help="Write output to FILE instead of stdout")
    out.add_argument("-P", "--fail-empty", action="store_true", help="Exit with status 1 if no colors were found")
    out.add_argument("-T", "--stats", action="store_true", help="Print a one-line scan summary to stderr")
    run = parser.add_argument_group("runtime")
    run.add_argument("-w", "--workers", type=int, default=MAX_WORKERS, metavar="N", help="Number of worker processes")
    run.add_argument("-D", "--dry-run", action="store_true", help="List selected files and exit")
    run.add_argument("-v", "--verbose", action="store_true", help="Verbose logging")
    run.add_argument("-q", "--quiet", action="store_true", help="Only log errors")
    run.add_argument("-V", "--version", action="store_true", help="Show version and exit")
    return parser


def _configure_logging(verbose: bool, quiet: bool) -> None:

    from loguru import logger

    logger.remove()
    if quiet:
        level = "ERROR"
    elif verbose:
        level = "DEBUG"
    else:
        level = "INFO"
    logger.add(sys.stderr, level=level, colorize=sys.stderr.isatty(), format="<level>{level: <7}</level> | {message}")


def _read_stdin_paths() -> list[str]:

    from loguru import logger

    if sys.stdin.isatty():
        logger.warning("--paths-from-stdin: stdin is a terminal; waiting for input")
    paths: list[str] = []
    for line in sys.stdin:
        stripped = line.strip()
        if stripped:
            paths.append(stripped)
    return paths


def _read_exclude_file(path: Path) -> list[str]:
    patterns: list[str] = []
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            stripped = line.strip()
            if stripped and not stripped.startswith("#"):
                patterns.append(stripped)
    return patterns


def _split_exts(value: str | None) -> frozenset[str]:
    return frozenset(part.strip().lower().lstrip(".") for part in (value or "").split(",") if part.strip())


def _parse_exclude_color(raw: str, config: ScanConfig) -> str | None:
    stripped = raw.strip()
    if not stripped:
        return None
    return _normalize(stripped, config)


def main(argv: list[str] | None = None) -> int:

    from multiprocessing import get_context
    from loguru import logger

    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.version:
        sys.stdout.write(f"extract_colors {__version__}\n")
        return 0
    _configure_logging(args.verbose, args.quiet)

    if args.workers < 1:
        logger.error("--workers must be >= 1")
        return 2
    if args.max_size is not None and args.max_size < 0:
        logger.error("--max-size must be >= 0")
        return 2
    if args.top is not None and args.top < 0:
        logger.error("--top must be >= 0")
        return 2
    if args.min_count < 0:
        logger.error("--min-count must be >= 0")
        return 2
    if args.min_files < 0:
        logger.error("--min-files must be >= 0")
        return 2
    if args.sort_by == "files" and not args.unique:
        logger.error("--sort-by files requires --unique")
        return 2
    if args.min_files > 1 and not args.unique:
        logger.error("--min-files > 1 requires --unique")
        return 2

    if args.paths_from_stdin:
        args.paths.extend(_read_stdin_paths())

    excludes: list[str] = list(args.exclude or ())
    if args.exclude_from is not None:
        try:
            excludes.extend(_read_exclude_file(args.exclude_from))
        except OSError as exc:
            logger.error("Cannot read exclude file {}: {}", args.exclude_from, exc)
            return 1

    scan_config = ScanConfig(dedupe=args.dedupe, no_alpha=args.no_alpha, rgb_only=args.colors_only)
    exclude_colors: frozenset[str] = frozenset(
        normalized
        for raw in (args.exclude_color or ())
        for normalized in [_parse_exclude_color(raw, scan_config)]
        if normalized is not None
    )

    opts = Options(
        dedupe=args.dedupe,
        no_alpha=args.no_alpha,
        extensions=_split_exts(args.ext),
        exclude_exts=_split_exts(args.exclude_ext),
        excludes=tuple(excludes),
        skip_binary=args.skip_binary,
        max_size=args.max_size,
        fmt=args.format,
        show_counts=args.counts,
        swatches=args.swatches,
        sort_by=args.sort_by,
        top=args.top,
        min_count=args.min_count,
        min_files=args.min_files,
        include_empty=args.all,
        unique=args.unique,
        colors_only=args.colors_only,
        case=args.case,
        pretty=args.pretty,
        nul=args.nul,
        no_header=args.no_header,
        recurse=not args.no_recurse,
        hidden=args.hidden,
        follow_symlinks=args.follow_symlinks,
        exclude_colors=exclude_colors,
    )

    if opts.colors_only and opts.fmt != "text":
        logger.warning("--colors-only writes plain text; --format '{}' is ignored", opts.fmt)
    if opts.colors_only and opts.swatches:
        logger.warning("--swatches has no effect with --colors-only")
    if opts.swatches and not opts.colors_only and opts.fmt not in ("text", "html"):
        logger.warning("--swatches has no effect for format '{}'", opts.fmt)
    if opts.pretty and opts.fmt not in ("json", "jsonl"):
        logger.warning("--pretty only affects JSON output")
    if opts.nul and not opts.colors_only and opts.fmt not in ("text", "jsonl"):
        logger.warning("--nul has no effect for format '{}'", opts.fmt)
    if opts.no_header and opts.fmt not in ("csv", "tsv", "md"):
        logger.warning("--no-header has no effect for format '{}'", opts.fmt)

    sources, missing = _resolve_sources(args.paths)
    if missing:
        logger.error("{} input path(s) could not be resolved", missing)
    if not sources:
        logger.warning("No files to scan")
        return 0 if missing == 0 else 1
    try:
        files = collect_files(sources, opts)
    except OSError as exc:
        logger.error("Failed to enumerate files: {}", exc)
        return 1
    if args.dry_run:
        for path in files:
            sys.stdout.write(f"{path}\n")
        logger.info("Dry run: {} file(s) would be scanned", len(files))
        return 0
    if not files:
        logger.warning("No files matched after filtering")
        return 0 if missing == 0 else 1

    chunksize = max(1, min(64, len(files) // (args.workers * 8)))
    logger.info("Scanning {} file(s) with {} workers", len(files), args.workers)

    out: TextIO
    closer = False
    if args.output is not None:
        try:
            out = args.output.open("w", encoding="utf-8", newline="")
            closer = True
        except OSError as exc:
            logger.error("Cannot open {}: {}", args.output, exc)
            return 1
    else:
        out = sys.stdout

    summary = Summary()
    exit_code = 0
    try:
        context = get_context("fork")
        with context.Pool(processes=args.workers) as pool:
            results = pool.imap_unordered(process_file, ((path, scan_config) for path in files), chunksize=chunksize)
            if opts.unique:
                records = _aggregate_unique(results, opts, summary)
                _emit_unique(out, records, opts)
            else:
                _emit_stream(out, _stream_records(results, opts, summary), opts)
        logger.info("Done: {}", summary.render())
    except BrokenPipeError:
        logger.debug("Output pipe closed")
    except KeyboardInterrupt:
        logger.warning("Interrupted by user")
        exit_code = 130
    except Exception as exc:
        logger.error("Scanning aborted: {}", exc)
        exit_code = 1
    finally:
        with contextlib.suppress(Exception):
            out.flush()
        if closer:
            with contextlib.suppress(OSError):
                out.close()

    if args.stats:
        sys.stderr.write(summary.render() + "\n")
    if args.fail_empty and summary.total_colors == 0:
        logger.error("No colors found (--fail-empty)")
        exit_code = 1
    if missing:
        exit_code = 1
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
