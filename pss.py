#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a PyPI package-name search CLI that queries a prebuilt SQLite database with FTS5 trigram matching when possible and a LIKE fallback otherwise, printing the top results by download count.

## Goal
Search /sdcard/data/pip.db (read-only, Termux path) for package names containing a case-insensitive substring; print the top N rows ordered by download count. The table layout is auto-detected at runtime: the first column is the package name, the second the download count.

## Interface
- DB_PATH = Path("/sdcard/data/pip.db"); DEFAULT_LIMIT = 20; TRIGRAM_MIN = 3.
- get_table_info(con) -> (table, name_col, dl_col, is_fts5): the first non-internal table (name not starting with "sqlite_") having exactly two columns wins; otherwise the first table is used, failing with "Table '{t}' must have at least two columns." when it has fewer than two; no tables at all exits with "No tables found in database.". is_fts5 is True when the table's CREATE statement text contains "fts5" case-insensitively.
- search(con, table, name_col, dl_col, is_fts5, keyword, limit) -> list of rows: keyword lowercased; identifiers quoted with double quotes. FTS5 path (only when is_fts5 and the keyword length is at least TRIGRAM_MIN): MATCH with the keyword wrapped in double quotes, inner quotes doubled; sqlite3.OperationalError falls back to LIKE. LIKE path: the keyword's backslashes, percent and underscore signs are escaped and matched with LIKE ? ESCAPE using the backslash escape character. Results: heapq.nlargest(limit, cursor, key = second column).
- main() -> None.
CLI: description "Search PyPI packages by substring (SQLite FTS5 trigram)."; positional keyword (nargs "?", case-insensitive substring); -n/--limit (int, default 20). Missing DB exits with "Index not found: {DB_PATH}". An absent keyword prompts with input("Search package: "); still empty prints "No keyword given." and returns with exit 0.

## Behavior & Invariants
- The connection is closed in a finally block around detection and search; only SELECT and PRAGMA statements run (treat the DB as read-only).
- No matches: "No matches for '{keyword}'."; otherwise one line per row, "{name}  {downloads}" with two separating spaces, best first.
- Exit code 0 except for the sys.exit failures (exit 1 with the message).

## Constraints
- ; no __future__ import. stdlib only: argparse, heapq, pathlib, sqlite3, sys. No third-party deps.
- Entry: raise SystemExit(main()).
"""

import argparse
import heapq
from pathlib import Path
import sqlite3
import sys


DB_PATH = Path("/sdcard/data/pip.db")

DEFAULT_LIMIT = 20
TRIGRAM_MIN = 3


def get_table_info(con: sqlite3.Connection):

    cur = con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")
    tables = [row[0] for row in cur.fetchall()]
    if not tables:
        sys.exit("No tables found in database.")

    chosen = None
    for t in tables:
        cur = con.execute(f'PRAGMA table_info("{t}")')
        cols = cur.fetchall()
        if len(cols) == 2:
            chosen = (t, [c[1] for c in cols])
            break

    if chosen is None:
        t = tables[0]
        cur = con.execute(f'PRAGMA table_info("{t}")')
        cols = [c[1] for c in cur.fetchall()]
        if len(cols) < 2:
            sys.exit(f"Table '{t}' must have at least two columns.")
        chosen = (t, cols)

    table, col_names = chosen
    name_col, dl_col = col_names[0], col_names[1]

    cur = con.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (table,))
    row = cur.fetchone()
    is_fts5 = bool(row and row[0] and "fts5" in row[0].lower())

    return table, name_col, dl_col, is_fts5


def search(con: sqlite3.Connection, table: str, name_col: str, dl_col: str, is_fts5: bool, keyword: str, limit: int):
    kw = keyword.lower()

    q_table = f'"{table}"'
    q_name = f'"{name_col}"'
    q_dl = f'"{dl_col}"'

    def run_like():

        escaped = kw.replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_")
        sql = f"SELECT {q_name}, {q_dl} FROM {q_table} WHERE {q_name} LIKE ? ESCAPE '\\'"
        return con.execute(sql, (f"%{escaped}%",))

    cur = None
    if is_fts5 and len(kw) >= TRIGRAM_MIN:
        fts_query = '"' + kw.replace('"', '""') + '"'
        sql = f"SELECT {q_name}, {q_dl} FROM {q_table} WHERE {q_name} MATCH ?"
        try:
            cur = con.execute(sql, (fts_query,))
        except sqlite3.OperationalError:
            cur = run_like()
    else:
        cur = run_like()

    return heapq.nlargest(limit, cur, key=lambda r: r[1])


def main() -> None:
    ap = argparse.ArgumentParser(description="Search PyPI packages by substring (SQLite FTS5 trigram).")
    ap.add_argument("keyword", nargs="?", help="substring to search for (case-insensitive)")
    ap.add_argument("-n", "--limit", type=int, default=DEFAULT_LIMIT, help=f"max results (default: {DEFAULT_LIMIT})")
    args = ap.parse_args()

    if not DB_PATH.exists():
        sys.exit(f"Index not found: {DB_PATH}")

    keyword = args.keyword
    if not keyword:
        keyword = input("Search package: ").strip()
        if not keyword:
            print("No keyword given.")
            return

    con = sqlite3.connect(str(DB_PATH))
    try:
        table, name_col, dl_col, is_fts5 = get_table_info(con)
        rows = search(con, table, name_col, dl_col, is_fts5, keyword, args.limit)
    finally:
        con.close()

    if not rows:
        print(f"No matches for '{keyword}'.")
        return

    for name, dl in rows:
        print(f"{name}  {dl}")


if __name__ == "__main__":
    raise SystemExit(main())
