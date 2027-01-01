#!/data/data/com.termux/files/usr/bin/env python


"""PROMPT: Implement a comment/uncomment line-range tool named commentout that edits text files in place (or streams to stdout) with chunked processing, encoding safety, backups and an atomic replace.

## Goal
Given a file (or a dash for stdin/stdout) and a line range, prefix each in-range line with the language-appropriate comment token, or with -r remove one leading comment token; blank lines and (optionally) shebang lines are never touched. Files of any size are handled by processing 10000-line chunks. Results go to a dry-run report, stdout, an explicit output file, or an atomic in-place replacement with an optional backup. Termux CLI context; typical use is commenting out blocks of scripts.

## Interface
CLI, prog "commentout", description about commenting out (or with -r un-commenting) line ranges:
- positional filename (path or a dash), start_line (nargs "?", int), end_line (nargs "?", int, inclusive).
- -r/--remove store_true; -n/--dry-run store_true; -o/--output; -b/--backup store_true; -c/--comment-char; -e/--encoding default utf-8; -p/--preserve-shebang store_true; -R/--ranges a string like 1-10,20,30-40 overriding positionals; -s/--strict store_true; -N/--no-stats store_false with dest stats, default True.
- Constants: CHUNK_SIZE 10000; SMALL_FILE_BYTES 1048576 (currently unused, keep for compatibility); DEFAULT_COMMENT "#"; COMMENT_MAP mapping suffixes to tokens: "#" for .py .pyi .sh .bash .zsh .toml .yml .yaml .rb .pl .pm .r .jl .nim .cr .ex .exs .conf .cfg .mk; "//" for .js .jsx .mjs .cjs .ts .tsx .cpp .cc .cxx .hpp .hxx .c .h .cs .java .go .rs .swift .kt .kts .scala .php .gradle .groovy .dart .zig .v .sol; "--" for .vim .lua .sql .hs .lhs .elm; ";" for .ini; "%" for .tex and .m.
- Functions: parse_ranges(spec: str) -> list[tuple[int, int or None]]; _normalize_ranges(ranges) -> list[tuple[int, int]]; process_chunk(lines, start_line, ranges, comment_char, remove, preserve_shebang) -> ChunkResult; _worker(args) -> ChunkResult; _chunk_iter(stream, chunk_size) -> Iterator[list[str]]; _arg_iter(...) -> Iterator[tuple]; _dispatch(arg_iter) -> Iterator[ChunkResult]; _resolve_comment_char(file_path, override) -> str; _detect_bom(path) -> bool; _accumulate(total, part) -> None; _build_parser() -> ArgumentParser; _parse_args(argv) -> (Namespace, Path or None, normalized ranges); main(argv) -> int.
- ChunkResult is a slots dataclass: lines, commented, uncommented, skipped, blanks, changed.
- main(argv) receives a full argv including the program name (None means sys.argv) and parses argv[1:].

## Behavior & Invariants
- Range parsing: comma-separated items; an item with a dash is a start-end pair where an omitted end means open-ended to EOF (encoded as end None); a bare number is that single line. Normalization: None ends become sys.maxsize, reversed pairs are swapped, ranges are sorted and merged when overlapping or adjacent (next start at most current end plus one). Validation failures call parser.error: malformed --ranges text, no range given at all, or any start below 1.
- Comment token: the -c override wins; stdin defaults to "#"; otherwise the lowercased file suffix is looked up in COMMENT_MAP and unknown suffixes log a warning and fall back to "#".
- Encoding: read and write use the -e encoding; with -s decode errors are strict, otherwise surrogateescape. When the target file starts with a UTF-8 BOM and the requested encoding normalizes to utf-8, both read and write encodings become utf-8-sig so the BOM survives.
- Per-line rules (1-based absolute numbering): empty-after-strip lines pass through and count as blanks; with -p, line 1 starting with a shebang passes through counted as skipped; out-of-range lines pass through untouched. Remove mode: lines starting (after leading whitespace, which is preserved) with the token have exactly that prefix removed and count as uncommented; others count as skipped. Add mode: lines already starting with the token are skipped unchanged; others get the token prepended with no added space and count as commented. changed = commented plus uncommented.
- Modes: dry-run accumulates stats only; stdin streams transformed chunks to sys.stdout; -o writes to that path (disallowed with stdin); otherwise atomic in-place: write to a NamedTemporaryFile in the input's directory, then when at least one line changed and the input's mtime_ns and size are unchanged since startup, dh.atomic_write replaces the input with the temp bytes (bytes format, backup flag creating file.bak). Zero changes discards the temp and leaves the input untouched. If the input changed underneath, log an error and exit 3. Temp files are removed on any failure path.
- Validation: nonexistent input logs an error and exits 1; -o and -b are rejected for stdin; -o resolving to the same path as the input is rejected with a hint to omit -o.
- Summary (unless -N): loguru info lines; dry-run reports the action name, range count and changed/skipped/blank counts; otherwise a commented/un-commented count line naming the target and token, or a no-changes note. Exit code 0 on success.
- Processing is sequential: _dispatch consumes the chunk pipeline inline; the _worker wrapper exists so a pool can be substituted. Range matching inside a chunk relies on the sorted merged ranges and breaks early.

## Constraints
- Shebang `#!/data/data/com.termux/files/usr/bin/env python`; `from __future__ import annotations`.
- Stdlib: argparse, collections.abc, contextlib (ExitStack, suppress), dataclasses, itertools (islice), pathlib, sys, tempfile, typing.
- External: dh.atomic_write (both text and bytes modes as used) and loguru logger (imported lazily where needed) for warning, info and error logs.
- Keep the chunked streaming architecture (10k-line chunks, generator pipeline, per-chunk stats) and the stat-based change detection.
"""

from __future__ import annotations
import argparse
from collections.abc import Iterator, Sequence
from contextlib import ExitStack, suppress
from dataclasses import dataclass
from itertools import islice
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile
from typing import TYPE_CHECKING, Any, Iterable

from dh import atomic_write


CHUNK_SIZE: int = 10_000
SMALL_FILE_BYTES: int = 1 << 20
DEFAULT_COMMENT: str = "#"
COMMENT_MAP: dict[str, str] = {
    ".vim": '"',
    ".lua": "--",
    ".py": "#",
    ".pyi": "#",
    ".sh": "#",
    ".bash": "#",
    ".zsh": "#",
    ".toml": "#",
    ".yml": "#",
    ".yaml": "#",
    ".js": "//",
    ".jsx": "//",
    ".mjs": "//",
    ".cjs": "//",
    ".ts": "//",
    ".tsx": "//",
    ".cpp": "//",
    ".cc": "//",
    ".cxx": "//",
    ".hpp": "//",
    ".hxx": "//",
    ".c": "//",
    ".h": "//",
    ".cs": "//",
    ".java": "//",
    ".go": "//",
    ".rs": "//",
    ".swift": "//",
    ".kt": "//",
    ".kts": "//",
    ".scala": "//",
    ".php": "//",
    ".gradle": "//",
    ".groovy": "//",
    ".dart": "//",
    ".zig": "//",
    ".v": "//",
    ".sol": "//",
    ".sql": "--",
    ".hs": "--",
    ".lhs": "--",
    ".elm": "--",
    ".rb": "#",
    ".pl": "#",
    ".pm": "#",
    ".r": "#",
    ".jl": "#",
    ".nim": "#",
    ".cr": "#",
    ".ex": "#",
    ".exs": "#",
    ".conf": "#",
    ".cfg": "#",
    ".mk": "#",
    ".ini": ";",
    ".tex": "%",
    ".m": "%",
}


@dataclass(slots=True)
class ChunkResult:
    lines: list[str]
    commented: int = 0
    uncommented: int = 0
    skipped: int = 0
    blanks: int = 0
    changed: int = 0


def _normalize_ranges(ranges: Sequence[tuple[int, int | None]]) -> list[tuple[int, int]]:

    normalized: list[tuple[int, int]] = []
    for s, e in ranges:
        if e is None:
            e = sys.maxsize
        if e < s:
            s, e = e, s
        normalized.append((s, e))
    normalized.sort()
    merged: list[tuple[int, int]] = []
    for s, e in normalized:
        if merged and s <= merged[-1][1] + 1:
            ps, pe = merged[-1]
            merged[-1] = (ps, max(pe, e))
        else:
            merged.append((s, e))
    return merged


def parse_ranges(spec: str) -> list[tuple[int, int | None]]:
    ranges: list[tuple[int, int | None]] = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a_str, _, b_str = part.partition("-")
            a = int(a_str.strip())
            b = int(b_str.strip()) if b_str.strip() else None
            ranges.append((a, b))
        else:
            n = int(part)
            ranges.append((n, n))
    return ranges


def process_chunk(
    lines: Sequence[str],
    start_line: int,
    ranges: Sequence[tuple[int, int]],
    comment_char: str,
    remove: bool,
    preserve_shebang: bool,
) -> ChunkResult:
    out: list[str] = []
    commented = 0
    uncommented = 0
    skipped = 0
    blanks = 0
    clen = len(comment_char)
    for i, line in enumerate(lines):
        lineno = start_line + i
        stripped = line.lstrip()
        if not stripped:
            out.append(line)
            blanks += 1
            continue
        if preserve_shebang and lineno == 1 and stripped.startswith("#!"):
            out.append(line)
            skipped += 1
            continue
        in_range = False
        for s, e in ranges:
            if s > lineno:
                break
            if lineno <= e:
                in_range = True
                break
        if not in_range:
            out.append(line)
            continue
        if remove:
            if stripped.startswith(comment_char):
                leading = line[: len(line) - len(stripped)]
                out.append(leading + stripped[clen:])
                uncommented += 1
            else:
                out.append(line)
                skipped += 1
        elif stripped.startswith(comment_char):
            out.append(line)
            skipped += 1
        else:
            out.append(f"{comment_char}{line}")
            commented += 1
    return ChunkResult(out, commented, uncommented, skipped, blanks, commented + uncommented)


def _worker(args: tuple[Sequence[str], int, Sequence[tuple[int, int]], str, bool, bool]) -> ChunkResult:
    return process_chunk(*args)


def _chunk_iter(stream: Iterable[Any], chunk_size: int) -> Iterator[list[str]]:

    while True:
        chunk = list(islice(stream, chunk_size))
        if not chunk:
            return
        yield chunk


def _arg_iter(
    chunks: Iterator[list[str]],
    ranges: Sequence[tuple[int, int]],
    comment_char: str,
    remove: bool,
    preserve_shebang: bool,
) -> Iterator[tuple]:
    current = 1
    for chunk in chunks:
        yield (chunk, current, ranges, comment_char, remove, preserve_shebang)
        current += len(chunk)


def _dispatch(arg_iter: Iterator[tuple]) -> Iterator[ChunkResult]:

    for args in arg_iter:
        yield _worker(args)


def _resolve_comment_char(file_path: Path | None, override: str | None) -> str:

    from loguru import logger

    if override:
        return override
    if file_path is None:
        return DEFAULT_COMMENT
    ext = file_path.suffix.lower()
    cc = COMMENT_MAP.get(ext)
    if cc is None:
        logger.warning("Unknown extension {}. Using default '{}' as comment char.", ext, DEFAULT_COMMENT)
        return DEFAULT_COMMENT
    return cc


def _detect_bom(path: Path) -> bool:
    try:
        with path.open("rb") as f:
            return f.read(3) == b"\xef\xbb\xbf"
    except OSError:
        return False


def _accumulate(total: ChunkResult, part: ChunkResult) -> None:
    total.commented += part.commented
    total.uncommented += part.uncommented
    total.skipped += part.skipped
    total.blanks += part.blanks
    total.changed += part.changed


def _build_parser() -> argparse.ArgumentParser:

    p = argparse.ArgumentParser(
        prog="commentout", description="Comment out (or with -r, un-comment) line ranges in a file."
    )
    p.add_argument("filename", help="Path to file, or '-' for stdin/stdout.")
    p.add_argument("start_line", nargs="?", type=int, help="Start line (1-based).")
    p.add_argument("end_line", nargs="?", type=int, help="End line (inclusive); defaults to EOF.")
    p.add_argument("-r", "--remove", action="store_true", help="Remove the comment prefix from target lines.")
    p.add_argument("-n", "--dry-run", action="store_true", help="Report changes without writing.")
    p.add_argument("-o", "--output", help="Write to this file instead of replacing the input.")
    p.add_argument("-b", "--backup", action="store_true", help="Save <file>.bak before replacing.")
    p.add_argument("-c", "--comment-char", help="Override the comment prefix.")
    p.add_argument("-e", "--encoding", default="utf-8", help="Text encoding (default: utf-8).")
    p.add_argument("-p", "--preserve-shebang", action="store_true", help="Never comment line 1 if it starts with '#!'.")
    p.add_argument("-R", "--ranges", help="Multiple ranges like '1-10,20,30-40' (overrides positionals).")
    p.add_argument(
        "-s", "--strict", action="store_true", help="Fail on decode errors instead of using surrogateescape."
    )
    p.add_argument("-N", "--no-stats", dest="stats", action="store_false", help="Suppress the summary line.")
    p.set_defaults(stats=True)
    return p


def _parse_args(argv: Sequence[str]) -> tuple[argparse.Namespace, Path | None, list[tuple[int, int]]]:

    from loguru import logger

    parser = _build_parser()
    ns = parser.parse_args(list(argv[1:]))
    raw_ranges: list[tuple[int, int | None]]
    if ns.ranges is not None:
        try:
            raw_ranges = parse_ranges(ns.ranges)
        except ValueError:
            parser.error("invalid --ranges format")
            return ns, None, []
    elif ns.start_line is not None:
        raw_ranges = [(ns.start_line, ns.end_line)]
    else:
        parser.error("provide <start_line> [end_line] or --ranges")
        return ns, None, []
    if not raw_ranges:
        parser.error("no ranges specified")
    for s, _ in raw_ranges:
        if s < 1:
            parser.error("line numbers must be >= 1")
    file_path: Path | None
    if ns.filename == "-":
        file_path = None
    else:
        file_path = Path(ns.filename)
        if not file_path.exists():
            logger.error("File {} not found.", file_path)
            raise SystemExit(1)
    if file_path is None and ns.output is not None:
        parser.error("-o is not allowed when reading from stdin")
    if file_path is None and ns.backup:
        parser.error("-b is not allowed when reading from stdin")
    if file_path is not None and ns.output is not None:
        try:
            if Path(ns.output).resolve() == file_path.resolve():
                parser.error("-o cannot be the same path as input; omit -o for in-place edits")
        except OSError:
            pass
    return ns, file_path, _normalize_ranges(raw_ranges)


def main(argv: Sequence[str] | None = None) -> int:

    from loguru import logger

    args = list(argv) if argv is not None else sys.argv
    ns, file_path, ranges = _parse_args(args)
    is_stdin = file_path is None
    comment_char = _resolve_comment_char(file_path, ns.comment_char)
    errors = "strict" if ns.strict else "surrogateescape"
    read_encoding = ns.encoding
    write_encoding = ns.encoding
    if not is_stdin and _detect_bom(file_path) and ns.encoding.lower().replace("_", "-") in ("utf-8", "utf8"):
        read_encoding = "utf-8-sig"
        write_encoding = "utf-8-sig"
    initial_stat = None if is_stdin else file_path.stat()
    file_size = initial_stat.st_size if initial_stat is not None else 0
    if ns.dry_run:
        mode = "dry-run"
    elif is_stdin:
        mode = "stdout"
    elif ns.output:
        mode = "output"
    else:
        mode = "atomic"
    total = ChunkResult([])
    temp_path: Path | None = None
    success = False
    try:
        with ExitStack() as stack:
            if is_stdin:
                infile = sys.stdin
            else:
                infile = stack.enter_context(file_path.open("r", encoding=read_encoding, errors=errors, newline=""))
            chunks = _chunk_iter(infile, CHUNK_SIZE)
            arg_iter = _arg_iter(chunks, ranges, comment_char, ns.remove, ns.preserve_shebang)
            results = _dispatch(arg_iter)
            if mode == "dry-run":
                for res in results:
                    _accumulate(total, res)
            elif mode == "stdout":
                for res in results:
                    _accumulate(total, res)
                    sys.stdout.writelines(res.lines)
                sys.stdout.flush()
            elif mode == "output":
                out_path = Path(str(ns.output))
                outfile = stack.enter_context(out_path.open("w", encoding=write_encoding, errors=errors, newline=""))
                for res in results:
                    _accumulate(total, res)
                    outfile.writelines(res.lines)
            else:
                assert file_path is not None  # atomic mode implies a file input
                tmp = stack.enter_context(
                    NamedTemporaryFile(
                        "w", delete=False, dir=file_path.parent, encoding=write_encoding, errors=errors, newline=""
                    )
                )
                temp_path = Path(tmp.name)
                for res in results:
                    _accumulate(total, res)
                    tmp.writelines(res.lines)
        if mode == "atomic" and temp_path is not None:
            if total.changed == 0:
                with suppress(OSError):
                    temp_path.unlink()
                temp_path = None
            else:
                assert file_path is not None
                assert initial_stat is not None
                current_stat = file_path.stat()
                if (current_stat.st_mtime_ns, current_stat.st_size) != (initial_stat.st_mtime_ns, initial_stat.st_size):
                    logger.error("Input {} changed during processing; aborting.", file_path)
                    raise SystemExit(3)

                atomic_write(file_path, temp_path.read_bytes(), format="bytes", backup=bool(ns.backup))
                temp_path.unlink(missing_ok=True)
                temp_path = None
        success = True
    finally:
        if not success and temp_path is not None and temp_path.exists():
            with suppress(OSError):
                temp_path.unlink()
    if ns.stats:
        action = "un-commented" if ns.remove else "commented"
        if mode == "dry-run":
            logger.info(
                "DRY RUN: would {} {} range(s); {} line(s) changed, {} skipped, {} blank",
                action,
                len(ranges),
                total.changed,
                total.skipped,
                total.blanks,
            )
        else:
            if mode == "stdout":
                target = "<stdout>"
            elif mode == "output":
                target = str(ns.output)
            else:
                target = str(file_path)
            if total.changed == 0:
                logger.info("No changes needed for {} ({} blank line(s) scanned).", target, total.blanks)
            else:
                logger.info(
                    "{} {} line(s) in {} using '{}' ({} skipped, {} blank).",
                    action.capitalize(),
                    total.changed,
                    target,
                    comment_char,
                    total.skipped,
                    total.blanks,
                )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
