#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a dependency-free Termux CLI that dumps a SQLite database to JSON, streaming rows table by table with flat memory use, read-only opening with a read-write fallback, selectable table sets, optional schema blocks, and configurable BLOB and non-finite float encodings.

## Goal
Convert an entire .sqlite or .db file into one JSON document: by default a single object mapping each table name to an array of row objects; with the schema flag a wrapper of {"schema": ...} and {"data": ...}. Rows stream straight to the output sink, so huge tables never load fully into memory. Typical use: sqlite2json app.db with the output on stdout, or redirected to a file with the output flag.

## Interface
Constants: __version__ "1.0.0"; PROG "sqlite2json"; BLOB_MODES the tuple base64, hex, null, error; NAN_MODES the tuple null, string, error; INTERNAL_PREFIX "sqlite_". Type aliases Row (dict from column name to value) and TableStream (pair of table name and row iterator). ExportError is an Exception subclass for user-facing problems. Type-checked helper signatures: quote_ident(name: str) -> str; convert_value(value: Any, *, blobs: str = "base64", nan: str = "null", context: str = "") -> Any; open_database(path: str | Path) -> sqlite3.Connection; list_tables(conn, *, include_views: bool = False, include_internal: bool = False) -> list[str]; select_tables(available: list[str], include: list[str], exclude: list[str]) -> list[str]; table_schema(conn, table: str) -> dict[str, Any]; iter_rows(conn, table: str, *, batch_size: int = 1000, blobs: str = "base64", nan: str = "null") -> Iterator[Row]; _j(value, indent=None) -> str; _indent_block(text: str, prefix: str) -> str; _write_tables_object(out: TextIO, tables, indent: int, level: int) -> None; write_document(out: TextIO, tables, *, schema=None, indent: int = 2) -> None; open_output(path: str) yielding a TextIO; _split_names(values) -> list[str]; build_parser() -> ArgumentParser; _run(args) -> int; main(argv: list[str] | None = None) -> int.

## Behavior & Invariants
Value conversion: bytes-like values become base64 ASCII, hex strings, or null per the blobs mode, and the error mode raises ExportError naming the table.column context and the flag to use; non-finite floats become null, or the strings NaN, Infinity and -Infinity per the nan mode, or raise ExportError the same way; everything else passes through unchanged. JSON is always emitted with ensure_ascii False; compact mode (indent 0) uses tight separators, indented mode uses the requested width. Identifier quoting doubles embedded double quotes and rejects empty or non-string names.

Database access: a missing file raises ExportError "database not found: path" and a non-file path raises "not a regular file: path"; the resolved path is opened read-only via a file URI with a validation PRAGMA query, falling back to a read-write URI when the read-only handle fails (for example a WAL file needing recovery), and a database that fails both raises ExportError "cannot open path: reason" chaining the cause. The database is never modified. Table listing queries sqlite_master ordered by name, optionally including views, and hides names starting with sqlite_ (case-insensitive) unless internal tables are requested. Table selection keeps listing order; an include list naming unknown tables raises ExportError suggesting the views flag; the exclude list then subtracts. Schema entries carry each column's name, type, notnull, default and pk booleans from PRAGMA table_info on the quoted identifier, plus the original CREATE sql or null. Row iteration selects all columns, reads column names from cursor.description, fetches in batch-size rounds and yields row dicts with per-cell conversion using table.column as error context.

Streaming writer: tables are written inline as {"name": [row, row, ...]}; in compact mode everything lands on one line with tight row JSON; in indented mode each table starts on its own line at the level's indent, rows are one per line one indent deeper (embedded newlines inside row JSON are re-indented), an empty table renders as an empty array, and closing brackets return to their level. The document writer emits the tables object plus a final newline, or with a schema emits the two-key wrapper with the schema JSON re-indented to the same width. The output flag of "-" uses stdout without closing it, flushing at the end while suppressing broken pipes; any other path opens a UTF-8 text file with newline translation disabled and closes it in a finally block. Repeated or comma-separated table and exclude values flatten into stripped name lists.

CLI: prog sqlite2json, description "Convert a SQLite database to JSON.", RawDescriptionHelpFormatter, epilog with four example invocations. Positional database. Flags: -o/--output default "-" metavar PATH; -t/--tables append metavar NAMES (comma separated, repeatable); -x/--exclude-tables append; -i/--include-views store_true; -I/--include-internal store_true; -n/--include-schema store_true; -N/--indent int default 2; -b/--blobs choices BLOB_MODES default base64; -a/--nan dest nan_mode choices NAN_MODES default null; -B/--batch-size int default 1000; -l/--list-tables store_true (names go to the output sink, one per line, exit 0); -q/--quiet store_true; -v/--version prints prog and version. Validation: negative indent and batch-size below 1 raise ExportError. Exit codes: 0 success; 1 for ExportError (prefixed "sqlite2json: error:") and for sqlite3.DatabaseError (prefixed "sqlite2json: database error:") and for a broken pipe (stdout is redirected to the null device before returning); 130 on Ctrl-C after printing "sqlite2json: interrupted". The connection closes in a finally block regardless of outcome.

## Constraints
Shebang "#!/data/data/com.termux/files/usr/bin/env python" with from __future__ import annotations. Stdlib only: argparse, base64, collections.abc, contextlib, json, math, os, pathlib, sqlite3, sys, typing; no third-party dependencies. Keep the streaming fetchmany design with flat memory, the read-only-then-read-write open ladder, quote-ident guarded SQL identifiers everywhere (never string-interpolate raw names), and the incremental writing so output starts appearing immediately.

## Known Issues
The -q/--quiet flag is parsed but never consulted: the tool currently emits nothing on success except the JSON itself, so quiet is a no-op. Either keep it accepted for compatibility (documenting that only errors ever go to stderr) or gate genuine informational messages behind it.
"""

from __future__ import annotations
import argparse
import base64
from collections.abc import Generator
import contextlib
import json
import math
import os
from pathlib import Path
import sqlite3
import sys
from typing import TYPE_CHECKING, Any, Iterable, Iterator, TextIO


__version__: str = "1.0.0"
PROG: str = "sqlite2json"

BLOB_MODES: tuple[str, str, str, str] = ("base64", "hex", "null", "error")
NAN_MODES: tuple[str, str, str] = ("null", "string", "error")
INTERNAL_PREFIX: str = "sqlite_"

Row = dict[str, Any]
TableStream = tuple[str, Iterator[Row]]


# --------------------------------------------------------------------------- #
# errors / helpers
# --------------------------------------------------------------------------- #
class ExportError(Exception):
    """A user-facing problem (bad input, unsupported value, ...)."""


def quote_ident(name: str) -> str:
    """Quote an SQL identifier, doubling embedded double quotes."""
    if not isinstance(name, str) or not name:
        msg = "encountered an empty identifier"
        raise ExportError(msg)
    return '"' + name.replace('"', '""') + '"'


def convert_value(value: Any, *, blobs: str = "base64", nan: str = "null", context: str = "") -> Any:
    """Convert one SQLite value into something json.dumps can serialise."""

    if isinstance(value, (bytes, bytearray, memoryview)):
        raw = bytes(value)
        if blobs == "base64":
            return base64.b64encode(raw).decode("ascii")
        if blobs == "hex":
            return raw.hex()
        if blobs == "null":
            return None
        msg = f"{context or 'value'}: binary (BLOB) data found; use --blobs base64|hex|null"
        raise ExportError(msg)
    if isinstance(value, float) and not math.isfinite(value):
        if nan == "null":
            return None
        if nan == "string":
            if math.isnan(value):
                return "NaN"
            return "Infinity" if value > 0 else "-Infinity"
        msg = f"{context or 'value'}: non-finite float {value!r}; use --nan null|string"
        raise ExportError(msg)
    return value


# --------------------------------------------------------------------------- #
# database access
# --------------------------------------------------------------------------- #
def open_database(path: str | Path) -> sqlite3.Connection:
    """Open *path* read-only and validate that it really is a SQLite DB."""

    p = Path(path)
    if not p.exists():
        msg = f"database not found: {p}"
        raise ExportError(msg)
    if not p.is_file():
        msg = f"not a regular file: {p}"
        raise ExportError(msg)

    resolved = p.resolve()
    attempts = ((resolved.as_uri() + "?mode=ro", {"uri": True}), (resolved.as_uri() + "?mode=rw", {"uri": True}))
    last_error: Exception | None = None
    for uri, kwargs in attempts:
        conn: sqlite3.Connection | None = None
        try:
            conn = sqlite3.connect(uri, **kwargs)  # ty: ignore[no-matching-overload]
            conn.execute("PRAGMA schema_version").fetchone()  # force validation
            return conn
        except sqlite3.DatabaseError as exc:  # not a db / unreadable
            last_error = exc
            if conn is not None:
                conn.close()

    msg = f"cannot open {p}: {last_error}"
    raise ExportError(msg) from last_error


def list_tables(conn: sqlite3.Connection, *, include_views: bool = False, include_internal: bool = False) -> list[str]:
    """Return table (and optionally view) names, alphabetically sorted."""
    kinds = ["table"] + (["view"] if include_views else [])
    placeholders = ",".join("?" * len(kinds))
    query = f"SELECT name FROM sqlite_master WHERE type IN ({placeholders}) ORDER BY name"
    names = [row[0] for row in conn.execute(query, kinds)]
    if not include_internal:
        names = [n for n in names if not n.lower().startswith(INTERNAL_PREFIX)]
    return names


def select_tables(available: list[str], include: list[str], exclude: list[str]) -> list[str]:
    """Apply --tables / --exclude-tables to the list of available tables."""
    if include:
        wanted = set(include)
        missing = sorted(wanted - set(available))
        if missing:
            raise ExportError("unknown table(s): " + ", ".join(missing) + " (use --include-views to export views)")
        selected = [t for t in available if t in wanted]
    else:
        selected = list(available)

    excluded = set(exclude)
    return [t for t in selected if t not in excluded]


def table_schema(conn: sqlite3.Connection, table: str) -> dict[str, Any]:
    """Return column metadata plus the original CREATE statement for *table*."""
    row = conn.execute("SELECT sql FROM sqlite_master WHERE name = ?", (table,)).fetchone()
    columns = [
        {
            "name": cid_name[1],
            "type": cid_name[2],
            "notnull": bool(cid_name[3]),
            "default": cid_name[4],
            "pk": bool(cid_name[5]),
        }
        for cid_name in conn.execute(f"PRAGMA table_info({quote_ident(table)})")
    ]
    return {"columns": columns, "sql": row[0] if row else None}


def iter_rows(
    conn: sqlite3.Connection, table: str, *, batch_size: int = 1000, blobs: str = "base64", nan: str = "null"
) -> Iterator[Row]:
    """Yield rows of *table* as dicts, fetching in batches of *batch_size*."""
    cursor = conn.execute(f"SELECT * FROM {quote_ident(table)}")
    columns = [d[0] for d in (cursor.description or ())]
    while True:
        batch = cursor.fetchmany(batch_size)
        if not batch:
            return
        for row in batch:
            yield {
                column: convert_value(value, blobs=blobs, nan=nan, context=f"{table}.{column}")
                for column, value in zip(columns, row)
            }


# --------------------------------------------------------------------------- #
# JSON writing (streaming)
# --------------------------------------------------------------------------- #
def _j(value: Any, indent: int | None = None) -> str:
    """json.dumps with our defaults (unicode kept as-is)."""

    if indent:
        return json.dumps(value, ensure_ascii=False, indent=indent)
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _indent_block(text: str, prefix: str) -> str:
    return text.replace("\n", "\n" + prefix)


def _write_tables_object(out: TextIO, tables: Iterable[TableStream], indent: int, level: int) -> None:
    """Write ``{"table": [rows...], ...}`` at nesting *level*, inline."""
    write = out.write

    if not indent:  # compact
        write("{")
        first_table = True
        for name, rows in tables:
            write("," if not first_table else "")
            first_table = False
            write(_j(name))
            write(":[")
            first_row = True
            for row in rows:
                write("," if not first_row else "")
                first_row = False
                write(_j(row))
            write("]")
        write("}")
        return

    pad = " " * (indent * (level + 1))
    row_pad = pad + " " * indent
    write("{")
    first_table = True
    for name, rows in tables:
        write("," if not first_table else "")
        first_table = False
        write("\n" + pad + _j(name) + ": [")
        first_row = True
        for row in rows:
            write("," if not first_row else "")
            first_row = False
            write("\n" + row_pad + _indent_block(_j(row, indent), row_pad))
        if not first_row:
            write("\n" + pad)
        write("]")
    if not first_table:
        write("\n" + " " * (indent * level))
    write("}")


def write_document(
    out: TextIO, tables: Iterable[TableStream], *, schema: dict[str, Any] | None = None, indent: int = 2
) -> None:
    """Serialise the whole export document to *out*."""
    if schema is None:
        _write_tables_object(out, tables, indent, 0)
        out.write("\n")
        return

    if not indent:
        out.write('{"schema":')
        out.write(_j(schema))
        out.write(',"data":')
        _write_tables_object(out, tables, 0, 0)
        out.write("}\n")
        return

    pad = " " * indent
    out.write("{\n")
    out.write(pad + '"schema": ' + _indent_block(_j(schema, indent), pad) + ",\n")
    out.write(pad + '"data": ')
    _write_tables_object(out, tables, indent, 1)
    out.write("\n}\n")


# --------------------------------------------------------------------------- #
# output plumbing
# --------------------------------------------------------------------------- #
@contextlib.contextmanager
def open_output(path: str) -> Generator[TextIO, None, None]:
    """Yield a text stream for *path* ('-' means stdout, which is not closed)."""

    if path == "-":
        try:
            yield sys.stdout
        finally:
            with contextlib.suppress(BrokenPipeError, ValueError):
                sys.stdout.flush()
        return

    handle = open(path, "w", encoding="utf-8", newline="\n")
    try:
        yield handle
    finally:
        handle.close()


def _split_names(values: list[str] | None) -> list[str]:
    """Flatten repeated/comma-separated CLI values into a list of names."""
    names: list[str] = []
    for value in values or ():
        names.extend(part.strip() for part in value.split(",") if part.strip())
    return names


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def build_parser() -> argparse.ArgumentParser:

    parser = argparse.ArgumentParser(
        prog=PROG,
        description="Convert a SQLite database to JSON.",
        epilog=(
            "examples:\n"
            "  %(prog)s app.db\n"
            "  %(prog)s app.db -o app.json --indent 0\n"
            "  %(prog)s app.db -t users,orders --include-schema\n"
            "  %(prog)s app.db --list-tables --include-views\n"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("database", help="path to the .sqlite/.db file")
    parser.add_argument(
        "-o", "--output", default="-", metavar="PATH", help="output file, '-' for stdout (default: %(default)s)"
    )
    parser.add_argument(
        "-t", "--tables", action="append", metavar="NAMES", help="comma separated tables to export (repeatable)"
    )
    parser.add_argument(
        "-x", "--exclude-tables", action="append", metavar="NAMES", help="comma separated tables to skip (repeatable)"
    )
    parser.add_argument("-i", "--include-views", action="store_true", help="export views in addition to tables")
    parser.add_argument(
        "-I", "--include-internal", action="store_true", help="export sqlite_* internal tables (e.g. sqlite_sequence)"
    )
    parser.add_argument(
        "-n", "--include-schema", action="store_true", help='wrap output as {"schema": ..., "data": ...}'
    )
    parser.add_argument(
        "-N",
        "--indent",
        type=int,
        default=2,
        metavar="N",
        help="indentation width; 0 produces a single line (default: %(default)s)",
    )
    parser.add_argument(
        "-b", "--blobs", choices=BLOB_MODES, default="base64", help="how to encode BLOB values (default: %(default)s)"
    )
    parser.add_argument(
        "-a",
        "--nan",
        dest="nan_mode",
        choices=NAN_MODES,
        default="null",
        help="how to encode NaN/Infinity floats (default: %(default)s)",
    )
    parser.add_argument(
        "-B",
        "--batch-size",
        type=int,
        default=1000,
        metavar="N",
        help="rows fetched per round-trip (default: %(default)s)",
    )
    parser.add_argument(
        "-l", "--list-tables", action="store_true", help="print the table names that would be exported, then exit"
    )
    parser.add_argument("-q", "--quiet", action="store_true", help="suppress non-error messages")
    parser.add_argument("-v", "--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def _run(args: argparse.Namespace) -> int:
    if args.indent < 0:
        msg = "--indent must be >= 0"
        raise ExportError(msg)
    if args.batch_size < 1:
        msg = "--batch-size must be >= 1"
        raise ExportError(msg)

    conn = open_database(args.database)
    try:
        available = list_tables(conn, include_views=args.include_views, include_internal=args.include_internal)

        if args.list_tables:
            with open_output(args.output) as out:
                for name in available:
                    out.write(name + "\n")
            return 0

        selected = select_tables(available, _split_names(args.tables), _split_names(args.exclude_tables))
        schema = {name: table_schema(conn, name) for name in selected} if args.include_schema else None
        tables: Iterator[TableStream] = (
            (name, iter_rows(conn, name, batch_size=args.batch_size, blobs=args.blobs, nan=args.nan_mode))
            for name in selected
        )

        with open_output(args.output) as out:
            write_document(out, tables, schema=schema, indent=args.indent)
    finally:
        conn.close()
    return 0


def main(argv: list[str] | None = None) -> int:

    args = build_parser().parse_args(argv)
    try:
        return _run(args)
    except ExportError as exc:
        print(f"{PROG}: error: {exc}", file=sys.stderr)
        return 1
    except sqlite3.DatabaseError as exc:
        print(f"{PROG}: database error: {exc}", file=sys.stderr)
        return 1
    except BrokenPipeError:  # e.g. `sqlite2json db.sqlite | head`
        with contextlib.suppress(OSError):
            os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 1
    except KeyboardInterrupt:
        print(f"{PROG}: interrupted", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
