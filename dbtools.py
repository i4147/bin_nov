#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a unified Termux CLI toolkit (prog "merged.py") that converts between SQLite databases, JSON, Access databases, SQL INSERT dumps, and ruff-style Markdown catalogs through six argparse subcommands sharing common file-walking, serialization, and multiprocessing helpers.

## Goal

A single offline CLI for Android/Termux that: ingests every file in the current directory into a SQLite table (text or 7z-compressed); dumps SQLite databases to JSON (one file or per-table); parses a ruff-style Markdown rule document into a searchable SQLite table and looks rules up by code; converts Access .mdb/.accdb files to JSON via ODBC in parallel; and converts SQL INSERT dumps into newline-delimited JSON (JSONL) in parallel. Runs on-device with default paths like /sdcard/pkgs.db and /sdcard/data/ruff.db. Entry point: under a __main__ guard call multiprocessing.freeze_support() then exit with SystemExit(main()); main(argv=None) parses args, configures logging, and returns the subcommand handler's int (invoked as raise SystemExit(main())).

## Interface

Constants (part of the contract): _RGLIB_SKIP_DIRS (set of heavy directory names: VCS dirs, __pycache__, various caches, venvs, node_modules, site-packages, dist, build, target, IDE dirs, __pypackages__, .gradle); DEFAULT_TEXT_ENCODINGS = ("utf-8", "latin-1", "cp1252", "iso-8859-1"); DEFAULT_TEXT_CHAR_LIMIT = 1024*1024; MDB_EXTS = {".mdb", ".accdb"}; MDB_FETCH = 1000; MDB_DEFAULT_WORKERS = 8; SQL_DEFAULT_WORKERS = 8; SQL_CHUNK = 1024*1024; SQL_DEFAULT_ENCODING = "utf-8".

Functions (signatures exact):
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: os.scandir-based recursive fnmatch walk; never follows symlinks; prunes skip_dirs; patterns containing a slash delegate to Path.rglob.
- _setup_logging(verbose: bool = False) -> None: loguru to stderr, DEBUG if verbose else INFO, timestamped format.
- _table_exists(cursor, table) -> bool; _init_files_table(cursor, table) -> None (CREATE TABLE IF NOT EXISTS with columns id INTEGER PRIMARY KEY AUTOINCREMENT, filename TEXT NOT NULL, file_contents BLOB, compressed BOOLEAN DEFAULT 0, original_size INTEGER DEFAULT 0, compressed_size INTEGER DEFAULT 0).
- _compress_blob(data: bytes) -> str | None: 7z-compress into memory (single entry "content") and return base64 ASCII; RuntimeError naming py7zr if unavailable; None plus printed message on compression failure.
- _read_file(path, encodings, max_chars=None) -> tuple[str | None, bool]: try encodings in order; returns (text, False) on success with optional truncation to max_chars characters; (None, True) if every decode fails (binary); other read errors return the marker string "[Error reading file: <exc>]" as text.
- _collect_cwd_files(folder, encodings, compress, max_chars) -> list[dict] with keys filename, contents, compressed, original_size, compressed_size.
- cmd_add_files(args) -> int; _serialize_value(value, blob_format) -> Any; _list_tables(conn) -> list[str]; _dump_single(db_path, output, indent, blob_format, verbose) -> (tables, rows); _dump_per_table(db_path, outdir, indent, blob_format, verbose) -> (tables, rows); cmd_sqlite_to_json(args) -> int; _md_extract_section(body, label) -> str | None; cmd_md_to_sqlite(args) -> int; cmd_search_rule(args) -> int; _mdb_serialize(v) -> Any; _mdb_connect(path) -> pyodbc connection; _mdb_convert(src, dst=None, overwrite=False, pretty=False, tables=None) -> (src, ok, msg); _mdb_collect(paths) -> list[Path]; cmd_mdb_to_json(args) -> int; _sql_unquote_ident(s) -> str; _split_top_level(s, sep=",") -> list[str]; _parse_column_list(cols) -> list[str] | None; _unescape_sql_string(s) -> str; _parse_sql_literal(tok) -> Any; _iter_insert_statements(path, encoding) -> Iterator[str]; _iter_tuple_bodies(body) -> Iterator[str]; _parse_insert_rows(stmt) -> Iterator[dict]; _convert_sql_file(job, encoding, strict) -> SqlResult; _convert_sql_file_star(args_tuple) -> SqlResult; _collect_sql_inputs(paths) -> list[Path]; _sql_output_path(src, outdir) -> Path; cmd_sql_to_json(args) -> int; _build_parser() -> argparse.ArgumentParser.
- Dataclasses (frozen): SqlJob(source: Path, destination: Path, overwrite: bool); SqlResult(source: Path, destination: Path, rows: int = 0, error: str | None = None).

CLI contract (prog "merged.py", ArgumentDefaultsHelpFormatter, required subcommand in "command"):
- add-files: --db (default "/sdcard/pkgs.db"), --table, --prompt (store_true), --compress (store_true), --text-only (store_true), --max-chars (int, default None), --encodings (comma list). Exit 0, or 1 if the --db parent directory does not exist.
- sqlite-to-json: positional database (Path); -o/--output (Path); -m/--mode choices single|per-table default single; --indent int default 2; --compact store_true; --blob-format choices hex|prefixed|decode|ignore default None; --no-verbose store_true. Exit 1 if the database file, a database error, or an I/O error occurs; else 0.
- md-to-sqlite: --md (Path, default ruff.md), --db (Path, default ruff_rules.db). Exit 1 if the Markdown file is missing.
- search-rule: positional code (nargs "?"), --db (default "/sdcard/data/ruff.db"). Exit 1 if the database is missing or no rule matches.
- mdb-to-json: positional inputs (nargs "*", default ["."]); -o/--output-dir; -w/--workers int default 8; -f/--overwrite store_true; --pretty store_true; -t/--tables nargs "+"; -v/--verbose store_true. Exit 2 when no MDB files found, 130 on KeyboardInterrupt, 1 if any failure, else 0.
- sql-to-json: positional inputs (nargs "*", type Path); -o/--output-dir (Path); --overwrite store_true; --encoding (default utf-8); --strict store_true. Exit 2 when no .sql files found, 1 if any file failed, else 0.

## Behavior & Invariants

rglob: scandir each level, skip symlinked entries entirely, recurse into non-skipped directories, match entry names against the pattern with fnmatchcase; unreadable directories are silently ignored.

add-files: table name is --table, else an interactive prompt when --prompt is set (empty answer falls back to the current directory name). If the table already exists in the database, report it and either re-prompt (with --prompt) or switch to "<table>_new". Compression is on only when --compress is given without --text-only. Without compression, max_chars defaults to DEFAULT_TEXT_CHAR_LIMIT. Files are only direct children of the CWD (sorted), never recursive. Compress mode reads each file as utf-8 first; text that decodes is stored uncompressed with original_size equal to its utf-8 byte length; anything binary is read as bytes, 7z-compressed, and stored base64-encoded with compressed=1, original_size the raw byte count, compressed_size the base64 length; unreadable files store an error marker row; failed compression stores the marker "[Binary file - compression failed]". Text mode tries each configured encoding in order and stores the decoded text (truncated to max_chars if set) or the marker "[Binary file content not stored]" for undecodable files, with original_size the character count. Rows are inserted with executemany and committed; a summary prints the file count, total size in MB, and, when compressed payload exists, the compressed size and percent saved. An empty directory prints a message and returns 0.

Serialization (_serialize_value, blob_format): None passes through; str/int/float/bool pass through; datetime/date/time become isoformat strings; Decimal becomes float; bytes become hex, "<BLOB:<hex>>", utf-8 decode with errors ignored, or None for hex/prefixed/decode/ignore respectively; list/tuple/set recurse into a list; dict keys are stringified with recursive values; anything else becomes str(value). _mdb_serialize differs only for bytes: utf-8 decode on success, hex on UnicodeDecodeError.

sqlite-to-json: lists user tables (name not starting with the sqlite_ prefix, sorted by name). Single mode writes one JSON object mapping table name to row list, with ensure_ascii=False; the default output is the database path with a .json suffix. Per-table mode creates the output directory (default "<db-stem>_json") and writes "<table>.json" per table using default=str; a failing table is reported (when verbose) and skipped. --compact sets indent to 0. Default blob format is "decode" in per-table mode, "hex" otherwise. Verbose is on unless --no-verbose.

md-to-sqlite / search-rule: the Markdown format has level-1 headings of the form "# Rule Name (CODE)" followed by the rule body up to the next such heading or end of file. Sections inside a body are level-2 headings; extract, case-insensitively and stripped: "What it does", "Why is this bad" (optional trailing question mark), "Example", "Fix safety", "Options", "References". The ruff_rules table (id, code TEXT UNIQUE, name, what_it_does, why_it_bad, example, fix_safety, options, references_list) is created if needed and filled with INSERT OR REPLACE keyed on code; the count is printed. search-rule prompts for the code when omitted, matches the stripped uppercased code exactly, prints a banner-formatted rule with all sections (fix safety, options, references only when non-empty), or an error line and exit 1 when absent.

mdb-to-json: collect files by expanding user home, deduplicating by resolved path; directories are scanned for both lowercase and uppercase .mdb/.accdb names; non-MDB files and missing paths log warnings. Each conversion writes JSON incrementally (fetchmany of MDB_FETCH rows): an object with "_source", "_converted_at" (UTC ISO timestamp with trailing Z), and "tables" mapping each non-system table (skipping names starting MSys, optionally filtered case-insensitively by -t) to a list of row objects, or to {"_error": message} if that table fails. Output goes to output_dir/<stem>.json when -o is given, else next to the source with a .json suffix; existing output without --overwrite is reported as a skip. Connection attempts try the Access drivers then MDBTools with autocommit and a 30 second timeout; total failure raises RuntimeError. Conversion runs in a ProcessPoolExecutor with max(1, workers) workers; per-file progress prints "[done/total] OK   <src> - <msg>" or logs FAIL; the final line reports successes, failures, and total.

sql-to-json: collect .sql files (suffix compare is case-insensitive) from inputs or the CWD recursively via rglob, dedupe by resolved path, sort. Statement scanning streams the file in SQL_CHUNK byte chunks through an incremental decoder with errors="replace", tracks single/double/backtick quoting (a backslash inside single quotes escapes the next character), splits on top-level semicolons, and keeps only statements containing INSERT [IGNORE] INTO <table> [(columns)] VALUES; an unterminated final statement is also considered. Identifier unquoting supports backticks, double quotes, brackets, and dotted names (last component wins). Value splitting respects parentheses and quoting. Literals map: NULL to None, TRUE/FALSE to booleans, quoted strings unescape doubled quotes plus backslash escapes (backslash-backslash to backslash, backslash-zero to NUL, backslash-b to backspace, backslash-n to newline, backslash-r to carriage return, backslash-t to tab, backslash-Z, backslash-quote, backslash-doublequote), plain integers and floats to numbers, anything else stays a raw string. Rows are emitted as JSON objects: with a column list, columns map to values (missing become None, surplus values land in "_extra_values"); without one, {"_table": name, "_values": [...]}; every row carries "_table". Output is compact JSON, one object per line, ensure_ascii=False, NaN rejected. Each file is written to a temp file in the destination directory, flushed, fsynced, then atomically renamed over the destination; on any failure the temp file is removed. Without --overwrite an existing destination is an error result. Malformed INSERTs log a warning and are skipped unless --strict, which fails the whole file. Without -o the output is a sibling "<stem>.jsonl"; with -o it is "<stem>_<8-hex hash of the source parent path>.jsonl" to avoid collisions. Work runs in a multiprocessing Pool of SQL_DEFAULT_WORKERS processes via imap_unordered with a small chunksize; per-file success prints "<src> -> <dst> (N rows)"; a final line reports files, rows, failures.

## Constraints

- Shebang "#!/data/data/com.termux/files/usr/bin/env python"; start with "from __future__ import annotations".
- Stdlib: argparse, base64, codecs, collections.abc, dataclasses, datetime, decimal, fnmatch, io, json, multiprocessing, os, pathlib, re, sqlite3, sys, tempfile, traceback, typing; concurrent.futures imported inside the mdb command. Third-party: py7zr and pyodbc imported in guarded try/except at module top (module-level name None when missing, RuntimeError with install hint when a feature needs them); loguru imported lazily inside functions.
- Keep these design decisions: scandir-based rglob with the skip table instead of Path.rglob (except slashed patterns); streaming character-level statement splitting bounded by SQL_CHUNK for constant memory on huge dumps; temp-file plus fsync plus rename atomicity for SQL conversion; process pools (Pool for sql-to-json, ProcessPoolExecutor for mdb-to-json) with the documented worker counts; sorted, deduplicated, resolved input collection; only user tables (never the sqlite_ internal ones) are dumped; never follow symlinks during walks.
"""

from __future__ import annotations
import argparse
import base64
import codecs
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import Decimal
from fnmatch import fnmatchcase
import io
import json
from multiprocessing import Pool, freeze_support
import os
from pathlib import Path
import re
import sqlite3
import sys
import tempfile
import traceback
from typing import Any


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
    import py7zr  # type: ignore
except ImportError:  # pragma: no cover
    py7zr = None

try:
    import pyodbc  # type: ignore
except ImportError:  # pragma: no cover
    pyodbc = None


def _setup_logging(verbose: bool = False) -> None:
    from loguru import logger

    logger.remove()
    logger.add(
        sys.stderr, level="DEBUG" if verbose else "INFO", format="{time:YYYY-MM-DD HH:mm:ss,SSS} [{level}] {message}"
    )


DEFAULT_TEXT_ENCODINGS: tuple[str, ...] = ("utf-8", "latin-1", "cp1252", "iso-8859-1")
DEFAULT_TEXT_CHAR_LIMIT = 1024 * 1024


def _table_exists(cursor: sqlite3.Cursor, table: str) -> bool:
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (table,))
    return cursor.fetchone() is not None


def _init_files_table(cursor: sqlite3.Cursor, table: str) -> None:
    cursor.execute(
        f'CREATE TABLE IF NOT EXISTS "{table}" ('
        "id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "filename TEXT NOT NULL, "
        "file_contents BLOB, "
        "compressed BOOLEAN DEFAULT 0, "
        "original_size INTEGER DEFAULT 0, "
        "compressed_size INTEGER DEFAULT 0)"
    )


def _compress_blob(data: bytes) -> str | None:
    if py7zr is None:
        raise RuntimeError("py7zr is required for --compress. Install with: pip install py7zr")
    try:
        buf = io.BytesIO()
        with py7zr.SevenZipFile(buf, "w") as zf:
            zf.writestr("content", data)
        return base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception as exc:  # pragma: no cover
        print(f"    Compression error: {exc}")
        return None


def _read_file(path: Path, encodings: Sequence[str], max_chars: int | None = None) -> tuple[str | None, bool]:
    for enc in encodings:
        try:
            with path.open("r", encoding=enc) as f:
                text = f.read()
            if max_chars is not None:
                text = text[:max_chars]
            return text, False
        except (UnicodeDecodeError, UnicodeError, PermissionError):
            continue
        except Exception as exc:
            return f"[Error reading file: {exc!s}]", False
    return None, True


def _collect_cwd_files(
    folder: Path, encodings: Sequence[str], compress: bool, max_chars: int | None
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for entry in sorted(folder.iterdir()):
        if not entry.is_file():
            continue
        size = entry.stat().st_size
        human = f"{size / 1024:.1f}KB" if size < 1024 * 1024 else f"{size / 1024 / 1024:.1f}MB"
        print(f"  Processing: {entry.name} ({human})")

        if compress:
            text, is_binary = _read_file(entry, ("utf-8",), None)
            if is_binary:
                try:
                    data = entry.read_bytes()
                except Exception as exc:
                    items.append({
                        "filename": entry.name,
                        "contents": f"[Error reading file: {exc!s}]",
                        "compressed": 0,
                        "original_size": 0,
                        "compressed_size": 0,
                    })
                    continue
                encoded = _compress_blob(data)
                if encoded:
                    items.append({
                        "filename": entry.name,
                        "contents": encoded,
                        "compressed": 1,
                        "original_size": len(data),
                        "compressed_size": len(encoded),
                    })
                    print(f"    ✓ Compressed {len(data) / 1024:.1f}KB to {len(encoded) / 1024:.1f}KB")
                else:
                    items.append({
                        "filename": entry.name,
                        "contents": "[Binary file - compression failed]",
                        "compressed": 0,
                        "original_size": len(data),
                        "compressed_size": 0,
                    })
            else:
                size_bytes = len((text or "").encode("utf-8", errors="replace"))
                items.append({
                    "filename": entry.name,
                    "contents": text,
                    "compressed": 0,
                    "original_size": size_bytes,
                    "compressed_size": 0,
                })
                print(f"    ✓ Stored as text ({size_bytes / 1024:.1f}KB)")
        else:
            text, is_binary = _read_file(entry, encodings, max_chars)
            if is_binary:
                text = "[Binary file content not stored]"
            items.append({
                "filename": entry.name,
                "contents": text,
                "compressed": 0,
                "original_size": len(text or ""),
                "compressed_size": 0,
            })
    return items


def cmd_add_files(args: argparse.Namespace) -> int:
    folder = Path.cwd()
    default_table = folder.name

    table = args.table
    if args.prompt:
        answer = input(f"Enter folder name (default: {default_table}): ").strip()
        table = answer or default_table
    if not table:
        table = default_table

    db_path = Path(args.db)
    if not db_path.parent.exists():
        print(f"Error: directory does not exist: {db_path.parent}", file=sys.stderr)
        return 1

    encodings: tuple[str, ...] = (
        tuple(e.strip() for e in args.encodings.split(",") if e.strip()) if args.encodings else DEFAULT_TEXT_ENCODINGS
    )
    compress = args.compress and not args.text_only
    max_chars = args.max_chars
    if not compress and max_chars is None:
        max_chars = DEFAULT_TEXT_CHAR_LIMIT

    with sqlite3.connect(str(db_path)) as conn:
        cursor = conn.cursor()
        if _table_exists(cursor, table):
            print(f"Folder name '{table}' already exists in database!")
            if args.prompt:
                answer = input("Please enter a different name: ").strip()
                table = answer or f"{table}_new"
            else:
                table = f"{table}_new"
            print(f"Using '{table}' as default")
        _init_files_table(cursor, table)

        print(f"\nScanning current directory: {folder}")
        items = _collect_cwd_files(folder, encodings, compress, max_chars)
        if not items:
            print("No files found in current directory!")
            return 0

        cursor.executemany(
            f'INSERT INTO "{table}" '
            "(filename, file_contents, compressed, original_size, compressed_size) "
            "VALUES (?, ?, ?, ?, ?)",
            [
                (
                    it["filename"],
                    it["contents"],
                    it.get("compressed", 0),
                    it.get("original_size", 0),
                    it.get("compressed_size", 0),
                )
                for it in items
            ],
        )
        conn.commit()

    total_orig = sum(i.get("original_size", 0) for i in items)
    total_comp = sum(i.get("compressed_size", 0) for i in items)
    print(f"\n✅ Successfully added {len(items)} files to table '{table}'")
    print(f"   Total size: {total_orig / 1024 / 1024:.2f}MB")
    if total_comp:
        saved = (1 - total_comp / total_orig) * 100 if total_orig else 0
        print(f"   Compressed payload: {total_comp / 1024 / 1024:.2f}MB ({saved:.1f}% saved)")
    return 0


def _serialize_value(value: Any, blob_format: str) -> Any:
    if value is None:
        return None
    if isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, bytes):
        if blob_format == "hex":
            return value.hex()
        if blob_format == "prefixed":
            return f"<BLOB:{value.hex()}>"
        if blob_format == "decode":
            return value.decode("utf-8", errors="ignore")
        if blob_format == "ignore":
            return None
    if isinstance(value, (list, tuple, set)):
        return [_serialize_value(v, blob_format) for v in value]
    if isinstance(value, dict):
        return {str(k): _serialize_value(v, blob_format) for k, v in value.items()}
    return str(value)


def _list_tables(conn: sqlite3.Connection) -> list[str]:
    cur = conn.cursor()
    cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")
    return [row[0] for row in cur.fetchall()]


def _dump_single(db_path: Path, output: Path, indent: int | None, blob_format: str, verbose: bool) -> tuple[int, int]:
    with sqlite3.connect(str(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        tables = _list_tables(conn)
        result: dict[str, list[dict[str, Any]]] = {}
        for tbl in tables:
            rows = conn.execute(f'SELECT * FROM "{tbl}"').fetchall()
            result[tbl] = [{k: _serialize_value(row[k], blob_format) for k in row.keys()} for row in rows]
    output.write_text(json.dumps(result, indent=indent, ensure_ascii=False), encoding="utf-8")
    return len(tables), sum(len(v) for v in result.values())


def _dump_per_table(
    db_path: Path, outdir: Path, indent: int | None, blob_format: str, verbose: bool
) -> tuple[int, int]:
    outdir.mkdir(parents=True, exist_ok=True)
    total_rows = 0
    with sqlite3.connect(str(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        tables = _list_tables(conn)
        for tbl in tables:
            try:
                rows = conn.execute(f'SELECT * FROM "{tbl}"').fetchall()
                data = [{k: _serialize_value(row[k], blob_format) for k in row.keys()} for row in rows]
                out = outdir / f"{tbl}.json"
                out.write_text(json.dumps(data, indent=indent, ensure_ascii=False, default=str), encoding="utf-8")
                total_rows += len(data)
                if verbose:
                    print(f"  ✅ Saved {len(data)} rows to {out.name}")
            except Exception as exc:
                if verbose:
                    print(f"  ❌ Error converting table '{tbl}': {exc}")
    return len(tables), total_rows


def cmd_sqlite_to_json(args: argparse.Namespace) -> int:
    db: Path = args.database
    if not db.is_file():
        print(f"Error: database file not found: {db}", file=sys.stderr)
        return 1

    indent = 0 if args.compact else args.indent
    blob_format = args.blob_format or ("decode" if args.mode == "per-table" else "hex")
    verbose = not args.no_verbose

    try:
        if args.mode == "single":
            output = args.output or db.with_suffix(".json")
            n_tables, n_rows = _dump_single(db, output, indent, blob_format, verbose)
            if verbose:
                print(f"✓ Converted {db} → {output} ({n_tables} tables, {n_rows} rows)")
        else:
            outdir = args.output or Path(f"{db.stem}_json")
            n_tables, n_rows = _dump_per_table(db, Path(outdir), indent, blob_format, verbose)
            if verbose:
                print(f"✓ Converted {db} → {outdir} ({n_tables} tables, {n_rows} rows)")
    except sqlite3.DatabaseError as exc:
        print(f"Database error: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"File I/O error: {exc}", file=sys.stderr)
        return 1
    return 0


_MD_RULE_RE = re.compile(r"^#\s+(.*?)\s+\((.*?)\)\s*\n(.*?)(?=\n#\s+|\Z)", re.DOTALL | re.MULTILINE)


def _md_extract_section(body: str, label: str) -> str | None:
    pattern = rf"##\s+{label}\s*\n(.*?)(?=\n##\s+|\Z)"
    match = re.search(pattern, body, re.DOTALL | re.IGNORECASE)
    return match.group(1).strip() if match else None


def cmd_md_to_sqlite(args: argparse.Namespace) -> int:
    md_path: Path = args.md
    db_path: Path = args.db
    if not md_path.is_file():
        print(f"Error: {md_path} not found", file=sys.stderr)
        return 1

    with sqlite3.connect(str(db_path)) as conn:
        cur = conn.cursor()
        cur.execute(
            "CREATE TABLE IF NOT EXISTS ruff_rules ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "code TEXT UNIQUE, "
            "name TEXT, "
            "what_it_does TEXT, "
            "why_it_bad TEXT, "
            "example TEXT, "
            "fix_safety TEXT, "
            "options TEXT, "
            "references_list TEXT)"
        )
        text = md_path.read_text(encoding="utf-8")
        count = 0
        for name, code, body in _MD_RULE_RE.findall(text):
            cur.execute(
                "INSERT OR REPLACE INTO ruff_rules "
                "(code, name, what_it_does, why_it_bad, example, "
                " fix_safety, options, references_list) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    code.strip(),
                    name.strip(),
                    _md_extract_section(body, r"What it does"),
                    _md_extract_section(body, r"Why is this bad\??"),
                    _md_extract_section(body, r"Example"),
                    _md_extract_section(body, r"Fix safety"),
                    _md_extract_section(body, r"Options"),
                    _md_extract_section(body, r"References"),
                ),
            )
            count += 1
        conn.commit()

    print(f"Success! Saved {count} rules into '{db_path}'.")
    return 0


def cmd_search_rule(args: argparse.Namespace) -> int:
    db_path = Path(args.db)
    if not db_path.is_file():
        print(f"Error: database not found: {db_path}", file=sys.stderr)
        return 1

    code = args.code
    if not code:
        code = input("Enter Ruff rule code to look up (e.g., TRY400): ")

    with sqlite3.connect(str(db_path)) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT * FROM ruff_rules WHERE code = ?", (code.strip().upper(),)).fetchone()

    if not row:
        print(f"❌ No rule found matching code: {code}")
        return 1

    print("-" * 40)
    print(f"📜 RULE: {row['name']} ({row['code']})")
    print("-" * 40)
    print(f"\n💡 WHAT IT DOES:\n{row['what_it_does']}")
    print(f"\n⚠️ WHY IT IS BAD:\n{row['why_it_bad']}")
    print(f"\n💻 EXAMPLE:\n{row['example']}")
    if row["fix_safety"]:
        print(f"\n🔒 FIX SAFETY:\n{row['fix_safety']}")
    if row["options"]:
        print(f"\n⚙️ OPTIONS:\n{row['options']}")
    if row["references_list"]:
        print(f"\n🔗 REFERENCES:\n{row['references_list']}")
    print("-" * 40)
    return 0


MDB_EXTS = {".mdb", ".accdb"}
MDB_FETCH = 1000
MDB_DEFAULT_WORKERS = 8


def _mdb_serialize(v: Any) -> Any:
    if v is None:
        return None
    if isinstance(v, (str, int, float, bool)):
        return v
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, (datetime, date, time)):
        return v.isoformat()
    if isinstance(v, bytes):
        try:
            return v.decode("utf-8")
        except UnicodeDecodeError:
            return v.hex()
    if isinstance(v, (list, tuple)):
        return [_mdb_serialize(x) for x in v]
    if isinstance(v, dict):
        return {str(k): _mdb_serialize(x) for k, x in v.items()}
    return str(v)


def _mdb_connect(path: Path):
    if pyodbc is None:
        raise RuntimeError("pyodbc is required for mdb-to-json. Install with: pip install pyodbc")
    src = str(path.resolve())
    drivers = ["Microsoft Access Driver (*.mdb, *.accdb)", "Microsoft Access Driver (*.mdb)", "MDBTools"]
    last: Exception | None = None
    for drv in drivers:
        try:
            return pyodbc.connect(f"DRIVER={{{drv}}};DBQ={src};", autocommit=True, timeout=30)
        except pyodbc.Error as exc:
            last = exc
    raise RuntimeError(f"Could not connect to {path} with any known ODBC driver. Last error: {last}")


def _mdb_convert(
    src: str, dst: str | None = None, overwrite: bool = False, pretty: bool = False, tables: list[str] | None = None
) -> tuple[str, bool, str]:
    from loguru import logger

    src_path = Path(src)
    try:
        if not src_path.is_file():
            return str(src_path), False, "Not a file"
        out = Path(dst) if dst else src_path.with_suffix(".json")
        if out.exists() and not overwrite:
            return str(src_path), False, f"Output exists (use --overwrite): {out}"
        out.parent.mkdir(parents=True, exist_ok=True)

        conn = _mdb_connect(src_path)
        try:
            cur = conn.cursor()
            names: list[str] = []
            for row in cur.tables(tableType="TABLE"):
                tbl_name = row.table_name
                if tbl_name and not tbl_name.startswith("MSys"):
                    names.append(tbl_name)
            if tables:
                allowed = {t.lower() for t in tables}
                names = [n for n in names if n.lower() in allowed]

            indent = 2 if pretty else None
            with out.open("w", encoding="utf-8") as fh:
                fh.write("{\n")
                fh.write(f'  "_source": {json.dumps(str(src_path))},\n')
                fh.write(f'  "_converted_at": {json.dumps(datetime.utcnow().isoformat() + "Z")},\n')
                fh.write('  "tables": {\n')
                for idx, tbl in enumerate(names):
                    try:
                        escaped = tbl.replace("]", "]]")
                        cur.execute(f"SELECT * FROM [{escaped}]")
                        fh.write(f"    {json.dumps(tbl)}: [\n")
                        cols = [d[0] for d in cur.description] if cur.description else []
                        first = True
                        while True:
                            chunk = cur.fetchmany(MDB_FETCH)
                            if not chunk:
                                break
                            for row in chunk:
                                obj = {cols[i]: _mdb_serialize(row[i]) for i in range(len(cols))}
                                fh.write("" if first else ",\n")
                                first = False
                                fh.write("      ")
                                fh.write(json.dumps(obj, ensure_ascii=False, default=str))
                        fh.write("\n    ]")
                    except Exception as exc:
                        logger.warning("Table {} in {} failed: {}", tbl, src_path, exc)
                        fh.write(f'    {json.dumps(tbl)}: {{"_error": {json.dumps(str(exc))}}}')
                    fh.write(",\n" if idx < len(names) - 1 else "\n")
                fh.write("  }\n}\n")
            kb = out.stat().st_size / 1024
            return str(src_path), True, f"Wrote {out} ({kb:.1f} KB)"
        finally:
            try:
                conn.close()
            except Exception:
                pass
    except Exception as exc:
        logger.debug("Failure on {}:\n{}", src_path, traceback.format_exc(limit=3))
        return str(src_path), False, f"{type(exc).__name__}: {exc}"


def _mdb_collect(paths: Sequence[str]) -> list[Path]:
    from loguru import logger

    seen: set[Path] = set()
    out: list[Path] = []

    def add(p: Path) -> None:
        try:
            rp = p.resolve()
        except OSError:
            return
        if rp in seen:
            return
        seen.add(rp)
        out.append(rp)

    for raw in paths:
        p = Path(raw).expanduser()
        if p.is_file():
            if p.suffix.lower() in MDB_EXTS:
                add(p)
            else:
                logger.warning("Skipping non-MDB file: {}", p)
        elif p.is_dir():
            for ext in MDB_EXTS:
                for f in rglob(p, f"*{ext}"):
                    if f.is_file():
                        add(f)
                for f in rglob(p, f"*{ext.upper()}"):
                    if f.is_file():
                        add(f)
        else:
            logger.warning("Path does not exist: {}", p)
    return out


def cmd_mdb_to_json(args: argparse.Namespace) -> int:
    from concurrent.futures import ProcessPoolExecutor, as_completed
    from loguru import logger

    _setup_logging(args.verbose)
    inputs = args.inputs or ["."]
    files = _mdb_collect(inputs)
    if not files:
        logger.error("No .mdb/.accdb files found in: {}", inputs)
        return 2

    print(f"Found {len(files)} MDB file(s). Using {args.workers} workers.")
    tasks: list[tuple[str, str | None]] = []
    for f in files:
        if args.output_dir:
            outdir = Path(args.output_dir).expanduser().resolve()
            dst: str | None = str(outdir / (f.stem + ".json"))
        else:
            dst = None
        tasks.append((str(f), dst))

    ok = 0
    fail = 0
    total = len(tasks)
    done = 0
    try:
        with ProcessPoolExecutor(max_workers=max(1, args.workers)) as pool:
            futures = {pool.submit(_mdb_convert, s, d, args.overwrite, args.pretty, args.tables): s for s, d in tasks}
            for fut in as_completed(futures):
                src = futures[fut]
                done += 1
                try:
                    _, good, msg = fut.result()
                except Exception as exc:
                    good, msg = False, f"Unhandled: {exc}"
                if good:
                    ok += 1
                    print(f"[{done}/{total}] OK   {src} — {msg}")
                else:
                    fail += 1
                    logger.error("[{}/{}] FAIL {} — {}", done, total, src, msg)
    except KeyboardInterrupt:
        logger.warning("Interrupted by user.")
        return 130
    print(f"Done. Successes: {ok}, Failures: {fail}, Total: {total}")
    return 0 if fail == 0 else 1


SQL_DEFAULT_WORKERS = 8
SQL_CHUNK = 1024 * 1024
SQL_DEFAULT_ENCODING = "utf-8"

_SQL_INSERT_RE = re.compile(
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

_SQL_IDENT_RE = re.compile(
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

_SQL_INT_RE = re.compile(r"^[+-]?\d+$")
_SQL_FLOAT_RE = re.compile(r"^[+-]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][+-]?\d+)?$")


@dataclass(frozen=True)
class SqlJob:
    source: Path
    destination: Path
    overwrite: bool


@dataclass(frozen=True)
class SqlResult:
    source: Path
    destination: Path
    rows: int = 0
    error: str | None = None


def _sql_unquote_ident(s: str) -> str:
    s = s.strip()
    m = _SQL_IDENT_RE.match(s)
    if not m:
        return s
    g = m.groupdict()
    if g["backtick"] is not None:
        return g["backtick"].replace("``", "`")
    if g["doublequote"] is not None:
        return g["doublequote"].replace('""', '"')
    if g["bracket"] is not None:
        return g["bracket"]
    return g["plain"] or s


def _split_top_level(s: str, sep: str = ",") -> list[str]:
    out: list[str] = []
    start = 0
    depth = 0
    quote: str | None = None
    i = 0
    while i < len(s):
        ch = s[i]
        if quote is not None:
            if ch == "\\" and quote == "'" and i + 1 < len(s):
                i += 2
                continue
            if ch == quote:
                if i + 1 < len(s) and s[i + 1] == quote:
                    i += 2
                    continue
                quote = None
            i += 1
            continue
        if ch in ("'", '"', "`"):
            quote = ch
        elif ch == "(":
            depth += 1
        elif ch == ")" and depth > 0:
            depth -= 1
        elif ch == sep and depth == 0:
            out.append(s[start:i].strip())
            start = i + 1
        i += 1
    out.append(s[start:].strip())
    return out


def _parse_column_list(cols: str | None) -> list[str] | None:
    if cols is None:
        return None
    inner = cols.strip()[1:-1]
    names = [_sql_unquote_ident(c) for c in _split_top_level(inner) if c.strip()]
    return names or None


def _unescape_sql_string(s: str) -> str:
    inner = s[1:-1].replace("''", "'")
    repl = {
        "\\\\": "\\",
        "\\0": "\x00",
        "\\b": "\x08",
        "\\n": "\n",
        "\\r": "\r",
        "\\t": "\t",
        "\\Z": "\x1a",
        "\\'": "'",
        '\\"': '"',
    }
    for k, v in repl.items():
        inner = inner.replace(k, v)
    return inner


def _parse_sql_literal(tok: str) -> Any:
    t = tok.strip()
    up = t.upper()
    if up == "NULL":
        return None
    if up == "TRUE":
        return True
    if up == "FALSE":
        return False
    if len(t) >= 2 and t[0] == "'" and t[-1] == "'":
        return _unescape_sql_string(t)
    if _SQL_INT_RE.fullmatch(t):
        try:
            return int(t)
        except ValueError:
            return t
    if _SQL_FLOAT_RE.fullmatch(t):
        try:
            return float(t)
        except ValueError:
            return t
    return t


def _iter_insert_statements(path: Path, encoding: str) -> Iterator[str]:
    decoder = codecs.getincrementaldecoder(encoding)(errors="replace")
    buf: list[str] = []
    quote: str | None = None
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(SQL_CHUNK)
            if not chunk:
                break
            for ch in decoder.decode(chunk):
                buf.append(ch)
                if quote is not None:
                    if ch == quote:
                        quote = None
                    elif ch == "\\" and quote == "'":
                        pass
                    continue
                if ch in ("'", '"', "`"):
                    quote = ch
                elif ch == ";":
                    stmt = "".join(buf)
                    buf.clear()
                    if _SQL_INSERT_RE.search(stmt):
                        yield stmt
        tail = decoder.decode(b"", final=True)
        if tail:
            buf.append(tail)
    remaining = "".join(buf)
    if _SQL_INSERT_RE.search(remaining):
        yield remaining


def _iter_tuple_bodies(body: str) -> Iterator[str]:
    depth = 0
    quote: str | None = None
    start: int | None = None
    i = 0
    while i < len(body):
        ch = body[i]
        if quote is not None:
            if ch == "\\" and quote == "'" and i + 1 < len(body):
                i += 2
                continue
            if ch == quote:
                if i + 1 < len(body) and body[i + 1] == quote:
                    i += 2
                    continue
                quote = None
            i += 1
            continue
        if ch in ("'", '"', "`"):
            quote = ch
        elif ch == "(":
            if depth == 0:
                start = i + 1
            depth += 1
        elif ch == ")" and depth:
            depth -= 1
            if depth == 0 and start is not None:
                yield body[start:i]
                start = None
        i += 1


def _parse_insert_rows(stmt: str) -> Iterator[dict[str, Any]]:
    m = _SQL_INSERT_RE.search(stmt)
    if m is None:
        return
    table = _sql_unquote_ident(m.group("table").split(".")[-1])
    cols = _parse_column_list(m.group("columns"))
    body = stmt[m.end() :]
    for raw in _iter_tuple_bodies(body):
        values = [_parse_sql_literal(x) for x in _split_top_level(raw)]
        if cols is None:
            yield {"_table": table, "_values": values}
        else:
            row: dict[str, Any] = {"_table": table}
            row.update({name: values[i] if i < len(values) else None for i, name in enumerate(cols)})
            if len(values) > len(cols):
                row["_extra_values"] = values[len(cols) :]
            yield row


def _convert_sql_file(job: SqlJob, encoding: str, strict: bool) -> SqlResult:
    from loguru import logger

    src, dst = job.source, job.destination
    try:
        if dst.exists() and not job.overwrite:
            return SqlResult(src, dst, error="output exists (use --overwrite)")
        dst.parent.mkdir(parents=True, exist_ok=True)

        fd, tmp_path = tempfile.mkstemp(prefix=f".{dst.name}.", suffix=".tmp", dir=dst.parent, text=True)
        tmp = Path(tmp_path)
        count = 0
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as out:
                for stmt in _iter_insert_statements(src, encoding):
                    try:
                        for row in _parse_insert_rows(stmt):
                            json.dump(row, out, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
                            out.write("\n")
                            count += 1
                    except (ValueError, TypeError) as exc:
                        if strict:
                            raise
                        logger.warning("Skipping malformed INSERT in {}: {}", src, exc)
                out.flush()
                os.fsync(out.fileno())
            tmp.replace(dst)
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
        return SqlResult(src, dst, rows=count)
    except Exception as exc:
        return SqlResult(src, dst, error=f"{type(exc).__name__}: {exc}")


def _convert_sql_file_star(args_tuple: tuple[SqlJob, str, bool]) -> SqlResult:
    return _convert_sql_file(*args_tuple)


def _collect_sql_inputs(paths: Sequence[Path]) -> list[Path]:
    from loguru import logger

    roots = list(paths) if paths else [Path.cwd()]
    seen: set[Path] = set()
    for root in roots:
        try:
            if root.is_file():
                if root.suffix.lower() == ".sql":
                    seen.add(root.resolve())
                else:
                    logger.warning("Skipping non-SQL file: {}", root)
            elif root.is_dir():
                for f in rglob(root, "*"):
                    try:
                        if f.is_file() and f.suffix.lower() == ".sql":
                            seen.add(f.resolve())
                    except OSError as exc:
                        logger.warning("Cannot inspect {}: {}", f, exc)
            else:
                logger.warning("Input does not exist or is inaccessible: {}", root)
        except OSError as exc:
            logger.warning("Cannot inspect input {}: {}", root, exc)
    return sorted(seen)


def _sql_output_path(src: Path, outdir: Path | None) -> Path:
    if outdir is None:
        return src.with_name(f"{src.stem}.jsonl")
    unique = f"{src.stem}_{abs(hash(str(src.parent))) & 0xFFFFFFFF:08x}.jsonl"
    return outdir / unique


def cmd_sql_to_json(args: argparse.Namespace) -> int:
    from loguru import logger

    _setup_logging(False)
    files = _collect_sql_inputs(args.inputs)
    if not files:
        logger.error("No .sql files found.")
        return 2

    outdir = args.output_dir.resolve() if args.output_dir else None
    jobs = [SqlJob(source=f, destination=_sql_output_path(f, outdir), overwrite=args.overwrite) for f in files]

    tasks = ((j, args.encoding, args.strict) for j in jobs)
    chunksize = max(1, min(32, len(jobs) // (SQL_DEFAULT_WORKERS * 4) or 1))

    fails = 0
    total_rows = 0
    with Pool(processes=SQL_DEFAULT_WORKERS) as pool:
        for res in pool.imap_unordered(_convert_sql_file_star, tasks, chunksize=chunksize):
            if res.error is not None:
                fails += 1
                logger.error("{}: {}", res.source, res.error)
            else:
                total_rows += res.rows
                print(f"{res.source} -> {res.destination} ({res.rows} rows)")

    print(f"Completed: {len(files)} file(s), {total_rows} row(s), {fails} failure(s).")
    return 1 if fails else 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="merged.py",
        description="Unified SQLite/JSON conversion toolkit.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    sub = parser.add_subparsers(dest="command", required=True)

    ap = sub.add_parser("add-files", help="Add every file in the current directory to a SQLite table.")
    ap.add_argument("--db", default="/sdcard/pkgs.db", help="Target SQLite database.")
    ap.add_argument("--table", help="Table name (default: current directory name).")
    ap.add_argument("--prompt", action="store_true", help="Interactively prompt for the table name (add7db).")
    ap.add_argument("--compress", action="store_true", help="Compress binary files with 7z (add7db behaviour).")
    ap.add_argument("--text-only", action="store_true", help="Force text mode (add2db behaviour).")
    ap.add_argument("--max-chars", type=int, default=None, help="Truncate text files to N characters.")
    ap.add_argument("--encodings", help="Comma-separated list of encodings to try, in order.")
    ap.set_defaults(func=cmd_add_files)

    sp = sub.add_parser("sqlite-to-json", help="Convert a SQLite database to JSON.")
    sp.add_argument("database", type=Path)
    sp.add_argument("-o", "--output", type=Path, help="Output file (single mode) or directory (per-table mode).")
    sp.add_argument(
        "-m",
        "--mode",
        choices=["single", "per-table"],
        default="single",
        help="Output shape: one JSON file, or one JSON per table.",
    )
    sp.add_argument("--indent", type=int, default=2, help="JSON indentation.")
    sp.add_argument("--compact", action="store_true", help="Compact JSON (no indentation).")
    sp.add_argument(
        "--blob-format",
        choices=["hex", "prefixed", "decode", "ignore"],
        default=None,
        help="How to encode BLOB columns.",
    )
    sp.add_argument("--no-verbose", action="store_true", help="Suppress progress output.")
    sp.set_defaults(func=cmd_sqlite_to_json)

    mp = sub.add_parser("md-to-sqlite", help="Parse a ruff-style Markdown file into SQLite.")
    mp.add_argument("--md", type=Path, default=Path("ruff.md"))
    mp.add_argument("--db", type=Path, default=Path("ruff_rules.db"))
    mp.set_defaults(func=cmd_md_to_sqlite)

    rp = sub.add_parser("search-rule", help="Look up a Ruff rule from a SQLite database.")
    rp.add_argument("code", nargs="?", help="Rule code (e.g. TRY400). Prompts if omitted.")
    rp.add_argument("--db", default="/sdcard/data/ruff.db")
    rp.set_defaults(func=cmd_search_rule)

    xp = sub.add_parser("mdb-to-json", help="Convert .mdb/.accdb files to JSON (requires pyodbc).")
    xp.add_argument("inputs", nargs="*", help="Files or directories. Defaults to CWD recursively.")
    xp.add_argument("-o", "--output-dir", help="Directory for generated JSON.")
    xp.add_argument("-w", "--workers", type=int, default=MDB_DEFAULT_WORKERS)
    xp.add_argument("-f", "--overwrite", action="store_true")
    xp.add_argument("--pretty", action="store_true", help="Pretty-print JSON output.")
    xp.add_argument("-t", "--tables", nargs="+", help="Only convert the specified tables.")
    xp.add_argument("-v", "--verbose", action="store_true")
    xp.set_defaults(func=cmd_mdb_to_json)

    qp = sub.add_parser("sql-to-json", help="Convert SQL INSERT dumps to newline-delimited JSON.")
    qp.add_argument("inputs", nargs="*", type=Path, help="Files or directories. Defaults to CWD recursively.")
    qp.add_argument("-o", "--output-dir", type=Path)
    qp.add_argument("--overwrite", action="store_true")
    qp.add_argument("--encoding", default=SQL_DEFAULT_ENCODING)
    qp.add_argument("--strict", action="store_true", help="Fail a file on the first malformed INSERT.")
    qp.set_defaults(func=cmd_sql_to_json)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    _setup_logging(False)
    return args.func(args)


if __name__ == "__main__":
    freeze_support()
    raise SystemExit(main())
