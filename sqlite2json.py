#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a SQLite-to-JSON converter that exports every table as a JSON array into one object keyed by table name, streaming rows in batches, encoding blobs four ways, handling invalid text, and assembling the output atomically with optional parallel per-table workers.

## Goal
Convert a SQLite database file (readonly, safe on live DBs) into a single JSON file whose top-level object maps each table name to an array of row objects. Designed for Termux; supports blob encodings, indentation control, invalid-UTF-8 policies, internal table inclusion, fail-fast, and parallel table export.

## Interface
Constants:
- BLOB_BASE64 = "__blob_base64"; BLOB_HEX = "__blob_hex" (marker keys for wrapped blob objects).
- BATCH_SIZE = 5000 (rows per fetchmany batch).

Functions:
- quote_identifier(name: str) -> str: SQL identifier in double quotes with embedded quotes doubled.
- make_blob_encoder(blob_encoding: str) -> Callable[[bytes], Any]: returns one of four callables: "base64" wraps as {BLOB_BASE64: ascii base64 string}; "hex" wraps as {BLOB_HEX: lowercase hex string}; "base64-plain" and "hex-plain" return the bare string; unknown values raise ValueError("Unsupported blob encoding: <value>").
- encode_value(value, blob_fn): None, int, str pass through; finite float passes, non-finite becomes str(value) (e.g. the strings nan or inf); bytes/bytearray/memoryview go through blob_fn; anything else becomes str(value).
- open_readonly(db_path: str, text_errors: str) -> sqlite3.Connection: connect to the resolved file URI with mode=ro and a text_factory decoding TEXT as UTF-8 with the given error handler (replace, ignore, strict, surrogateescape).
- get_tables(conn, include_internal: bool = False) -> list[str]: names from sqlite_master where type is table, excluding names matching sqlite underscore-prefix internals unless included, sorted by name.
- write_table_array(conn, table, fp, blob_fn, indent, ensure_ascii): stream the whole table as a JSON array (formatting rules below).
- export_table(args: tuple) -> tuple[str, str | None]: unpacks (db_path, table, frag_path, blob_encoding, text_errors, indent, ensure_ascii); writes the table fragment to frag_path; on any exception writes an empty array fragment and returns (table, "Error processing table <table!r>: <exc>"); success returns (table, None). Must be module-level for process pickling.
- convert_sqlite_to_json(db_path: Path, output_path: Path, *, blob_encoding="base64", indent=2, ensure_ascii=False, text_errors="replace", include_internal=False, jobs=1, fail_fast=False) -> list[str]: full pipeline; returns per-table warning strings in table order.
- main(argv: list[str] | None = None) -> int; __main__ guard: raise SystemExit(main()).

CLI (description "Convert a SQLite database to JSON."): positional database (type Path); -o/--output (type Path, default <database name>.json next to it); -b/--blob-encoding (choices base64/hex/base64-plain/hex-plain, default base64); -i/--indent (int, default 2, 0 for compact); -e/--ensure-ascii (store_true); -t/--text-errors (choices replace/ignore/strict/surrogateescape, default replace); -I/--include-internal (store_true); -f/--fail-fast (store_true). There is no worker-count flag: the CLI always passes jobs=max(1, MAX_WORKERS) with MAX_WORKERS from dh.

## Behavior & Invariants
- Preflight: a missing database file prints "Error: database file not found: <path>" to stderr and exits 1; an output path equal (resolved) to the database prints "Error: output path must differ from the database path" and exits 1. The blob encoder choice is validated before any work.
- Per-table fragments: each table is dumped independently into a numbered fragment inside a temporary directory (created under the output's parent, prefix .sqlite2json_) opened read-only; errors never abort the whole run unless fail_fast: the failing table's fragment becomes an empty array and a warning string is recorded.
- Parallel mode: workers = min(jobs, number of tables); when greater than 1 use a ProcessPoolExecutor, submit all tables, collect via as_completed, and on any exception (including fail-fast) shut the pool down without waiting and cancel remaining futures, then re-raise; fail-fast raises RuntimeError carrying the first warning.
- Array formatting: indent greater than 0 writes one row object per line, each inner line prefixed with 2x-indent spaces, elements comma-separated with a newline, the array closed by a newline plus indent-spaced closing bracket; indent 0 writes compact JSON (separators comma/colon, no whitespace). Empty tables render as []. Row objects map column name to encoded value.
- Assembly: if there are no tables write "{}"; otherwise "{" + newline, then per table (comma-separated) indent-spaced, JSON-quoted table name, colon or colon-space, then the fragment stream-copied (1 MiB chunks); close with newline + "}" and a final trailing newline. The result is written to a temp file in the same temp dir and moved onto the output path with an atomic os.replace. Temporary directory is always cleaned up.
- Exit codes: 0 success; 1 for sqlite3.Error (stderr "SQLite error: <e>"), any other exception (stderr "Error: <e>"), or preflight failures. On success print "Converted <db> to <output>"; warnings go to stderr as "Warnings:" followed by "  - <warning>" lines in table order.

## Constraints
- Shebang exactly: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations required.
- Third-party: dh (device-side helper exporting MAX_WORKERS, an int used as the effective worker count).
- Stdlib: argparse, base64, contextlib.closing, json, math, os, pathlib, shutil, sqlite3, sys, tempfile, typing, concurrent.futures (imported inside convert_sqlite_to_json).
- Keep the read-only URI connection, batched fetchmany streaming (no full-table materialization), fragment-then-assemble design, and the atomic final rename; the hot path must stay O(total rows) memory-bounded per batch.
"""

from __future__ import annotations
import argparse
import base64
from contextlib import closing
import json
import math
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
from typing import TYPE_CHECKING, Any, Callable, TextIO

from dh import MAX_WORKERS


BLOB_BASE64: str = "__blob_base64"
BLOB_HEX: str = "__blob_hex"
BATCH_SIZE: int = 5000


def quote_identifier(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def make_blob_encoder(blob_encoding: str) -> Callable[[bytes], Any]:

    encoders: dict[str, Callable[[bytes], Any]] = {
        "base64": lambda d: {BLOB_BASE64: base64.b64encode(d).decode("ascii")},
        "hex": lambda d: {BLOB_HEX: d.hex()},
        "base64-plain": lambda d: base64.b64encode(d).decode("ascii"),
        "hex-plain": lambda d: d.hex(),
    }
    try:
        return encoders[blob_encoding]
    except KeyError:
        msg = f"Unsupported blob encoding: {blob_encoding}"
        raise ValueError(msg) from None


def encode_value(value: Any, blob_fn: Callable[[bytes], Any]) -> Any:

    if value is None or isinstance(value, (int, str)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else str(value)
    if isinstance(value, (bytes, bytearray, memoryview)):
        return blob_fn(bytes(value))
    return str(value)


def open_readonly(db_path: str, text_errors: str) -> sqlite3.Connection:

    uri = Path(db_path).resolve().as_uri() + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.text_factory = lambda b: b.decode("utf-8", errors=text_errors)
    return conn


def get_tables(conn: sqlite3.Connection, include_internal: bool = False) -> list[str]:
    sql = "SELECT name FROM sqlite_master WHERE type = 'table'"
    if not include_internal:
        sql += r" AND name NOT LIKE 'sqlite\_%' ESCAPE '\'"
    sql += " ORDER BY name"
    return [row[0] for row in conn.execute(sql)]


def write_table_array(
    conn: sqlite3.Connection, table: str, fp: TextIO, blob_fn: Callable[[bytes], Any], indent: int, ensure_ascii: bool
) -> None:

    nl = "\n" if indent else ""
    pad1 = " " * indent
    pad2 = pad1 * 2
    separators = None if indent else (",", ":")
    cur = conn.execute(f"SELECT * FROM {quote_identifier(table)}")
    cols = [d[0] for d in cur.description]
    first = True
    while True:
        batch = cur.fetchmany(BATCH_SIZE)
        if not batch:
            break
        for row in batch:
            obj = {c: encode_value(v, blob_fn) for c, v in zip(cols, row)}
            text = json.dumps(obj, ensure_ascii=ensure_ascii, indent=indent or None, separators=separators)
            if indent:
                text = text.replace("\n", "\n" + pad2)
            fp.write(("[" if first else ",") + nl + pad2 + text)
            first = False
    fp.write("[]" if first else nl + pad1 + "]")


def export_table(args: tuple) -> tuple[str, str | None]:

    db_path, table, frag_path, blob_encoding, text_errors, indent, ensure_ascii = args
    try:
        blob_fn = make_blob_encoder(blob_encoding)
        with (
            closing(open_readonly(db_path, text_errors)) as conn,
            open(frag_path, "w", encoding="utf-8", errors="replace", newline="\n") as fp,
        ):
            write_table_array(conn, table, fp, blob_fn, indent, ensure_ascii)
        return table, None
    except Exception as exc:
        with open(frag_path, "w", encoding="utf-8", newline="\n") as fp:
            fp.write("[]")
        return table, f"Error processing table {table!r}: {exc}"


def convert_sqlite_to_json(
    db_path: Path,
    output_path: Path,
    *,
    blob_encoding: str = "base64",
    indent: int = 2,
    ensure_ascii: bool = False,
    text_errors: str = "replace",
    include_internal: bool = False,
    jobs: int = 1,
    fail_fast: bool = False,
) -> list[str]:

    from concurrent.futures import ProcessPoolExecutor, as_completed

    make_blob_encoder(blob_encoding)
    indent = max(0, indent)
    warnings: dict[str, str] = {}
    with closing(open_readonly(str(db_path), text_errors)) as conn:
        tables = get_tables(conn, include_internal)
    output_path = output_path.resolve()
    out_dir = output_path.parent
    with tempfile.TemporaryDirectory(dir=out_dir, prefix=".sqlite2json_") as tmp:
        tmp_dir = Path(tmp)
        frags = {t: tmp_dir / f"{i}.part" for i, t in enumerate(tables)}
        tasks = [(str(db_path), t, str(frags[t]), blob_encoding, text_errors, indent, ensure_ascii) for t in tables]
        workers = min(jobs, len(tasks))
        if workers > 1:
            pool = ProcessPoolExecutor(max_workers=workers)
            try:
                futures = [pool.submit(export_table, t) for t in tasks]
                for future in as_completed(futures):
                    table, warning = future.result()
                    if warning:
                        warnings[table] = warning
                        if fail_fast:
                            raise RuntimeError(warning)
            except BaseException:
                pool.shutdown(wait=False, cancel_futures=True)
                raise
            else:
                pool.shutdown()
        else:
            for task in tasks:
                table, warning = export_table(task)
                if warning:
                    warnings[table] = warning
                    if fail_fast:
                        raise RuntimeError(warning)
        nl = "\n" if indent else ""
        pad1 = " " * indent
        colon = ": " if indent else ":"
        final_tmp = tmp_dir / "final.json"
        with open(final_tmp, "w", encoding="utf-8", errors="replace", newline="\n") as out:
            if not tables:
                out.write("{}")
            else:
                out.write("{" + nl)
                for i, table in enumerate(tables):
                    if i:
                        out.write("," + nl)
                    out.write(pad1 + json.dumps(table, ensure_ascii=ensure_ascii) + colon)
                    with open(frags[table], "r", encoding="utf-8", newline="\n") as frag:
                        shutil.copyfileobj(frag, out, 1 << 20)
                out.write(nl + "}")
            out.write("\n")
        os.replace(final_tmp, output_path)
    return [warnings[t] for t in tables if t in warnings]


def main(argv: list[str] | None = None) -> int:

    parser = argparse.ArgumentParser(description="Convert a SQLite database to JSON.")
    parser.add_argument("database", type=Path, help="SQLite database file")
    parser.add_argument("-o", "--output", type=Path, help="Output JSON file (default: <database>.json)")
    parser.add_argument(
        "-b",
        "--blob-encoding",
        choices=("base64", "hex", "base64-plain", "hex-plain"),
        default="base64",
        help="How to encode BLOB values (default: base64)",
    )
    parser.add_argument(
        "-i", "--indent", type=int, default=2, help="JSON indentation, 0 for compact output (default: 2)"
    )
    parser.add_argument("-e", "--ensure-ascii", action="store_true", help="Escape non-ASCII characters in JSON")
    parser.add_argument(
        "-t",
        "--text-errors",
        choices=("replace", "ignore", "strict", "surrogateescape"),
        default="replace",
        help="How to handle invalid UTF-8 text (default: replace)",
    )
    parser.add_argument("-I", "--include-internal", action="store_true", help="Include sqlite internal tables")
    parser.add_argument("-f", "--fail-fast", action="store_true", help="Stop at first table error")
    args = parser.parse_args(argv)
    if not args.database.is_file():
        print(f"Error: database file not found: {args.database}", file=sys.stderr)
        return 1
    output_path = args.output or args.database.with_name(args.database.name + ".json")
    if output_path.resolve() == args.database.resolve():
        print("Error: output path must differ from the database path", file=sys.stderr)
        return 1
    try:
        warnings = convert_sqlite_to_json(
            args.database,
            output_path,
            blob_encoding=args.blob_encoding,
            indent=args.indent,
            ensure_ascii=args.ensure_ascii,
            text_errors=args.text_errors,
            include_internal=args.include_internal,
            jobs=max(1, MAX_WORKERS),
            fail_fast=args.fail_fast,
        )
    except sqlite3.Error as exc:
        print(f"SQLite error: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(f"Converted {args.database} to {output_path}")
    if warnings:
        print("Warnings:", file=sys.stderr)
        for warning in warnings:
            print(f"  - {warning}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
