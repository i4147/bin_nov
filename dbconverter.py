#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a pandas-backed converter that reads a data file in one container format and writes its tables to another format, dispatching through reader and writer registries.

## Goal
Termux data tool: convert between json, jsonl/ndjson, csv, tsv, pkl/pickle, sqlite/db/sqlite3, parquet/pq and xlsx/xls. An input file maps to a dict of named tables (pandas DataFrames); single-table formats use the "data" table or require exactly one table.

## Interface
Constant SQLITE_MAGIC: the 16-byte SQLite format 3 header (ending with a NUL byte). Registries READERS and WRITERS keyed by format name; EXT_FOR maps each format to its canonical extension (.json, .jsonl, .csv, .tsv, .pkl, .sqlite, .parquet, .xlsx).

- is_sqlite_file(path: Path) -> bool: the first 16 bytes equal SQLITE_MAGIC; OSError gives False.
- detect_format(path: Path) -> str: by lowercase suffix (db, sqlite, sqlite3 give sqlite; jsonl and ndjson give jsonl; pkl and pickle give pkl; parquet and pq give parquet; xlsx and xls give excel; plain json, csv, tsv as named); an unknown suffix raises ValueError("Unsupported input extension: ...").
- parse_target(name: str) -> str: lowercased, leading dots stripped, aliases resolved (db/sqlite/sqlite3, jsonl/ndjson, pkl/pickle, parquet/pq, xlsx/xls/excel, plus json, csv, tsv verbatim); unknown raises ValueError("Unsupported target format: ...").
- _coerce_to_tables(obj) -> dict[str, pd.DataFrame]: a DataFrame becomes {"data": obj}; a dict of DataFrames passes through; a dict of lists becomes a DataFrame per key; any other dict becomes a single-row DataFrame; a list becomes a DataFrame; a scalar becomes a one-cell DataFrame {"value": obj}.
- Readers, each returning dict[str, DataFrame]: read_json (a list root gives the data table; a dict of lists gives per-key tables; any other dict gives a single row; anything else raises ValueError "Unsupported JSON root type"); read_jsonl (pd.read_json with orient records and lines True); read_csv; read_tsv (tab separator); read_pkl (pickle.load coerced through _coerce_to_tables); read_sqlite (sqlite3.connect with a read-only URI mode; table names from sqlite_master excluding names starting with sqlite_; one full-table DataFrame each; the connection always closes); read_parquet; read_excel (pd.read_excel with sheet_name None, one table per sheet).
- _single(tables) -> pd.DataFrame: the lone table; more than one raises ValueError("this output format supports a single table, got N: ...").
- Writers: write_json (a single table becomes a list of records, multiple tables become {name: records}; json.dump indent 2, default=str, ensure_ascii False); write_jsonl (one table required; to_json orient records, lines True, force_ascii False, default_handler=str); write_csv and write_tsv (one table required; to_csv index False, tsv tab-separated); write_pkl (a single table dumps the bare DataFrame, else the dict; pickle.dump with the highest protocol); write_sqlite (to_sql per table, if_exists replace, index False); write_parquet (one table; to_parquet index False); write_excel (pd.ExcelWriter; sheet_name truncated to 31 characters; index False).
- main(argv: list[str] | None = None) -> int. Guard: raise SystemExit(main()).

CLI: positional input; -d/--dest required (target extension like csv, .json, sqlite, pkl); -o/--output (default: the input path with its suffix replaced by EXT_FOR[dest]). A missing input file and unsupported formats go through parser.error (exit 2). Success prints "<input>  [<src_fmt>]  ->  <output>  [<dst_fmt>]   (N table(s))" and returns 0.

## Constraints
; from __future__ import annotations. Stdlib: argparse, json, pathlib, pickle, sqlite3, sys. Third-party: pandas as pd (DataFrame, read_json, read_csv, read_sql_query, read_parquet, read_excel, to_sql, to_json, to_csv, to_parquet, ExcelWriter).
"""

from __future__ import annotations
import argparse
import json
from pathlib import Path
import pickle
import sqlite3
import sys

import pandas as pd


SQLITE_MAGIC = b"SQLite format 3\x00"

# ---------------------------------------------------------------- detection


def is_sqlite_file(path: Path) -> bool:
    try:
        with open(path, "rb") as f:
            return f.read(16) == SQLITE_MAGIC
    except OSError:
        return False


def detect_format(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in (".db", ".sqlite", ".sqlite3"):
        return "sqlite"
    if ext in (".jsonl", ".ndjson"):
        return "jsonl"
    if ext == ".json":
        return "json"
    if ext == ".csv":
        return "csv"
    if ext == ".tsv":
        return "tsv"
    if ext in (".pkl", ".pickle"):
        return "pkl"
    if ext in (".parquet", ".pq"):
        return "parquet"
    if ext in (".xlsx", ".xls"):
        return "excel"
    raise ValueError(f"Unsupported input extension: {ext!r}")


def parse_target(name: str) -> str:
    n = name.lower().lstrip(".")
    if n in ("db", "sqlite", "sqlite3"):
        return "sqlite"
    if n in ("jsonl", "ndjson"):
        return "jsonl"
    if n in ("pkl", "pickle"):
        return "pkl"
    if n in ("parquet", "pq"):
        return "parquet"
    if n in ("xlsx", "xls", "excel"):
        return "excel"
    if n in ("json", "csv", "tsv"):
        return n
    raise ValueError(f"Unsupported target format: {name!r}")


# ---------------------------------------------------------------- coercion


def _coerce_to_tables(obj) -> dict[str, pd.DataFrame]:
    if isinstance(obj, pd.DataFrame):
        return {"data": obj}
    if isinstance(obj, dict):
        if obj and all(isinstance(v, pd.DataFrame) for v in obj.values()):
            return dict(obj)
        if obj and all(isinstance(v, list) for v in obj.values()):
            return {k: pd.DataFrame(v) for k, v in obj.items()}
        return {"data": pd.DataFrame([obj])}
    if isinstance(obj, list):
        return {"data": pd.DataFrame(obj)}
    return {"data": pd.DataFrame([{"value": obj}])}


# ---------------------------------------------------------------- readers


def read_json(path: Path) -> dict[str, pd.DataFrame]:
    with open(path, "r", encoding="utf-8") as f:
        obj = json.load(f)
    if isinstance(obj, list):
        return {"data": pd.DataFrame(obj)}
    if isinstance(obj, dict):
        if obj and all(isinstance(v, list) for v in obj.values()):
            return {k: pd.DataFrame(v) for k, v in obj.items()}
        return {"data": pd.DataFrame([obj])}
    raise ValueError(f"Unsupported JSON root type: {type(obj).__name__}")


def read_jsonl(path: Path) -> dict[str, pd.DataFrame]:
    return {"data": pd.read_json(path, orient="records", lines=True)}


def read_csv(path: Path) -> dict[str, pd.DataFrame]:
    return {"data": pd.read_csv(path)}


def read_tsv(path: Path) -> dict[str, pd.DataFrame]:
    return {"data": pd.read_csv(path, sep="\t")}


def read_pkl(path: Path) -> dict[str, pd.DataFrame]:
    with open(path, "rb") as f:
        return _coerce_to_tables(pickle.load(f))


def read_sqlite(path: Path) -> dict[str, pd.DataFrame]:
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        names = pd.read_sql_query(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'", con
        )["name"].tolist()
        return {n: pd.read_sql_query(f'SELECT * FROM "{n}"', con) for n in names}
    finally:
        con.close()


def read_parquet(path: Path) -> dict[str, pd.DataFrame]:
    return {"data": pd.read_parquet(path)}


def read_excel(path: Path) -> dict[str, pd.DataFrame]:
    return dict(pd.read_excel(path, sheet_name=None))


# ---------------------------------------------------------------- writers


def _single(tables: dict[str, pd.DataFrame]) -> pd.DataFrame:
    if len(tables) != 1:
        raise ValueError(f"this output format supports a single table, got {len(tables)}: {list(tables)}")
    return next(iter(tables.values()))


def write_json(tables: dict[str, pd.DataFrame], path: Path) -> None:
    if len(tables) == 1:
        payload = _single(tables).to_dict(orient="records")
    else:
        payload = {k: df.to_dict(orient="records") for k, df in tables.items()}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, default=str, ensure_ascii=False)


def write_jsonl(tables: dict[str, pd.DataFrame], path: Path) -> None:
    df = _single(tables)
    df.to_json(path, orient="records", lines=True, force_ascii=False, default_handler=str)


def write_csv(tables: dict[str, pd.DataFrame], path: Path) -> None:
    _single(tables).to_csv(path, index=False)


def write_tsv(tables: dict[str, pd.DataFrame], path: Path) -> None:
    _single(tables).to_csv(path, index=False, sep="\t")


def write_pkl(tables: dict[str, pd.DataFrame], path: Path) -> None:
    obj = next(iter(tables.values())) if len(tables) == 1 else tables
    with open(path, "wb") as f:
        pickle.dump(obj, f, protocol=pickle.HIGHEST_PROTOCOL)


def write_sqlite(tables: dict[str, pd.DataFrame], path: Path) -> None:
    con = sqlite3.connect(path)
    try:
        for name, df in tables.items():
            df.to_sql(name, con, if_exists="replace", index=False)
    finally:
        con.close()


def write_parquet(tables: dict[str, pd.DataFrame], path: Path) -> None:
    _single(tables).to_parquet(path, index=False)


def write_excel(tables: dict[str, pd.DataFrame], path: Path) -> None:
    with pd.ExcelWriter(path) as xw:
        for name, df in tables.items():
            df.to_excel(xw, sheet_name=name[:31], index=False)


# ---------------------------------------------------------------- registry

READERS = {
    "json": read_json,
    "jsonl": read_jsonl,
    "csv": read_csv,
    "tsv": read_tsv,
    "pkl": read_pkl,
    "sqlite": read_sqlite,
    "parquet": read_parquet,
    "excel": read_excel,
}

WRITERS = {
    "json": write_json,
    "jsonl": write_jsonl,
    "csv": write_csv,
    "tsv": write_tsv,
    "pkl": write_pkl,
    "sqlite": write_sqlite,
    "parquet": write_parquet,
    "excel": write_excel,
}

EXT_FOR = {
    "json": ".json",
    "jsonl": ".jsonl",
    "csv": ".csv",
    "tsv": ".tsv",
    "pkl": ".pkl",
    "sqlite": ".sqlite",
    "parquet": ".parquet",
    "excel": ".xlsx",
}

# ---------------------------------------------------------------- main


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Convert between data container file formats.")
    parser.add_argument("input", help="input file path")
    parser.add_argument("-d", "--dest", required=True, help="target extension, e.g. csv, .json, sqlite, pkl")
    parser.add_argument("-o", "--output", help="output path (default: input path with new extension)")
    args = parser.parse_args(argv)

    input_path = Path(args.input)
    if not input_path.exists():
        parser.error(f"input file not found: {input_path}")

    try:
        src_fmt = detect_format(input_path)
        dst_fmt = parse_target(args.dest)
    except ValueError as e:
        parser.error(str(e))

    output_path = Path(args.output) if args.output else input_path.with_suffix(EXT_FOR[dst_fmt])

    tables = READERS[src_fmt](input_path)
    WRITERS[dst_fmt](tables, output_path)

    n = len(tables)
    print(f"{input_path}  [{src_fmt}]  ->  {output_path}  [{dst_fmt}]   ({n} table{'s' if n != 1 else ''})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
