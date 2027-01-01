#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a fire-driven SQL export tool that loads a JSON config naming database connections and named queries, substitutes date placeholders and bind parameters, executes statements through SQLAlchemy (optionally in a read-only transaction), and writes results as JSON or CSV to templated output filenames.

## Goal
Runs on Termux or any Python 3.10+ host, normally invoked in the directory holding the config. Inputs: a JSON config file (connections plus queries) or a .sql file given as the name argument; outputs: a JSON document or CSV file, or stdout. The module is equally usable as an import library: every stage is a public function.

## Interface
CLI via python-fire: main() calls fire.Fire(handle_run_query2json), so that function's keyword names become the CLI options. If "--version" or "-v" appears in argv, print "sql2json {__version__}" (version "0.0.0") and exit 0.

Primary entry (exact signature):
handle_run_query2json(name: Path | str = "default", query: str = "default", wrapper: bool = False, first: bool = False, key: str = "", value: str = "", jsonkeys: str = "", format: str = "json", output: Path | str | None = None, list_connections: bool = False, list_queries: bool | str = False, timezone: str | None = None, read_only: bool = False, **kwargs) -> None

Other public API:
- run_query(engine: Any, raw_query: str, timezone: Optional[str] = None, read_only: bool = False, **kwargs) -> list | dict
- run_query_by_name(conection_name: str | Path = "default", query_name: str = "default", **kwargs) -> list | dict (the misspelled parameter name is part of the API)
- run_query2json(name: str | Path = "default", query: str = "default", wrapper: bool | str = False, first: bool = False, key: str = "", value: str = "", jsonkeys: str = "", timezone: Optional[str] = None, read_only: bool = False, **kwargs) -> str | dict | list
- parse_parameter(param_value: str, current_date: Any, format_separator: str = "|")
- load_config_file(config_path: str | Path) -> dict; load_query_from_file(sql_file_path: str) -> str (strips a leading "@")
- list_connections(config_path: Optional[str] = None) -> list; list_queries(config_path: Optional[str] = None, scoped: bool = False, connection: Optional[str] = None) -> list | dict
- parse_json_columns(result: dict, jsonkeys: str = "") -> dict; apply_wrapper(result, wrapper: bool | str = False); apply_output_transforms(unparsed_results: list, wrapper=False, first=False, key="", value="", jsonkeys="")
- parse_filename(file_name: str | Path, current_date) -> str; save_json(rows, file_name, timezone=None) -> None; save_csv(rows, file_name, dialect: str, key: str, timezone=None) -> None; emit_result(result, format, output, key, value, first, timezone) -> None
- json_default(value) -> float; json_dumps(value) -> str; map_result_proxy2list_dict(result_proxy) -> list; get_for_key_or_first_map_value(my_dict: dict, key: Optional[str] = None)
- Private helpers implementing the rules below: _is_number, _first_day_month, _first_day_year, _last_day_year, _last_day_month, _parse_field, _parse_formula, _current_date(timezone=None), _coerce_bool, _begin_read_only, _is_read_only_violation, _find_config, _get_connections_dict, _get_connection_queries_dict, _resolve_query_string, _warn_read_only_write, _parse_filename_after_brackets. Aliases _list_connections = list_connections and _list_queries = list_queries must exist.
- Constants: __version__ = "0.0.0"; DATE_FIELDS = ["CURRENT_DATE", "START_CURRENT_MONTH", "END_CURRENT_MONTH", "START_CURRENT_YEAR", "END_CURRENT_YEAR"]; _TRUTHY_STRINGS = {"true", "t", "yes", "y", "1", "on"}.

## Behavior & Invariants
Parameter language: a parameter that is empty or numeric passes through unchanged. A non-numeric string containing "|" splits into FIELD|FORMAT where FORMAT is the strftime format; otherwise format "%Y-%m-%d" applies. A field is a DATE_FIELDS name optionally followed by "+N" or "-N" (integer offset). CURRENT_DATE is today shifted N days; START_CURRENT_MONTH / END_CURRENT_MONTH are the first/last day of the current month shifted N months; START_CURRENT_YEAR / END_CURRENT_YEAR are January 1 / December 31 shifted N years. Unknown fields are returned as-is. current_date comes from _current_date: today in the given IANA timezone via zoneinfo when set, else the local date.

Config: load_config_file json.loads the path; any failure returns the built-in default {"conections": {"default": "sqlite:///:memory:"}, "queries": {"default": "SELECT 1 AS a, 2 AS b"}} — the misspelled "conections" key must be accepted alongside "connections" (connections wins when both exist). _find_config checks ./sql2json.json, ./.sql2json/config.json, ~/.sql2json/config.json in order, returning the first existing path (the home path is the fallback). Scoped queries live under "connection_queries" as {connection: {query: sql}}; validation raises ValueError with the messages "connection_queries must be an object", "connection_queries references unknown connection '{name}'", "connection_queries.{conn} must be an object", "connection_queries.{conn}.{query} must be a string". Query resolution: the connection's scoped query wins for a known connection; otherwise config["queries"][query_name]; otherwise query_name itself is literal SQL. Unknown connection names are treated as literal SQLAlchemy URLs, so name may be a connection string. A query starting with "@" loads the SQL from the file named after it. sqlalchemy imports are lazy: sql.text inside run_query, create_engine inside run_query_by_name.

Execution: every remaining keyword argument (beyond config/timezone/read_only) is bound as a named SQL parameter after parse_parameter date substitution. With read_only (after _coerce_bool) the connection first issues PRAGMA query_only = ON on sqlite or SET TRANSACTION READ ONLY on postgresql/mysql/mariadb (dialect-name driven, errors swallowed). Result: returns_rows yields a list of column-to-value dicts; otherwise {"rowcount": max(rowcount, 0)}. If read-only and the lowercased exception text (of .orig or the exception) contains "readonly", "read only", or "read-only": roll back and return {"rowcount": 0}. A finally block disables sqlite query_only (suppressed). The transaction ends with rollback under read-only, commit otherwise.

Transforms: jsonkeys (comma-separated string or tuple) names columns whose values are JSON strings to json.loads. first=True reduces to the first row: with key+value a single-pair dict {row[key]: row[value]}; with key only the value at key if present, else the row's first value; without key the row; with no rows "" when key is set and value is empty, else {}. Without first: key+value maps each row containing both to a single-pair dict; key only extracts item[key] when present. apply_wrapper wraps as {wrapper: result} for a non-empty string wrapper or {"data": result} for truthy. Dict results (write/rowcount results) skip transforms: run_query2json prints the stderr warning "read-only mode: write not persisted (re-run without --read-only to commit the change)." when read-only, then applies only the wrapper.

Writers: save_json templates the filename through parse_filename (text outside braces and brace contents both pass through parse_parameter, enabling names like report_{CURRENT_DATE}.json), appends ".json" when absent, writes json_dumps output (Decimal becomes float via json_default; anything else raises TypeError "Object of type X is not JSON serializable"). save_csv picks extension ".xls" for dialect "excel" else ".csv" (appended when absent), normalizes rows (a bare string becomes {key or "key": value}; a dict is one row; an iterable is used as-is, first row supplying the fieldnames; normalization failures are swallowed), and writes via csv.DictWriter using the excel dialect only for "excel". emit_result: with an output path dispatches csv/excel/json writers; without one it prints json_dumps(result), except key-with-first prints the raw value via print(result).

CLI orchestration: when name is a string ending ".sql" pointing at an existing file and query is "default", query becomes "@" + name and output defaults to the .sql path with its extension replaced by ".json"; name resets to "default". list_connections=True prints a JSON array of connection names. list_queries prints the scoped dict {"global": [...], "connections": {conn: [queries]}} unless its value is one of "legacy"/"flat"/"names", which prints the flat global name list. connection=<name> merges global query names with that connection's scoped names, order preserved and deduplicated. Any exception prints {"error": str(e), "type": type(e).__name__} to stderr and exits 1.

## Known Issues
- The source asserted output is not None before emitting, making stdout emission unreachable through the CLI (AssertionError becomes the error-JSON exit). Intended behavior: when output is omitted the result prints to stdout exactly as emit_result specifies.
- The docstring mentions YAML configs, but loading is json.load only; JSON is the supported config format.

## Constraints
Required stdlib: calendar, contextlib, csv, datetime, decimal, json, os, pathlib, sys, typing, zoneinfo. Third-party exactly: fire (exposes handle_run_query2json with the keyword names above), SQLAlchemy (create_engine and sql.text; dict-bound parameters; result proxy exposing keys, returns_rows, rowcount), python-dateutil (relativedelta for month/year shifts). Keep lazy imports of fire/sqlalchemy/dateutil, pathlib for all paths, and the public function decomposition. Shebang "#!/data/data/com.termux/files/usr/bin/env python"; "from __future__ import absolute_import, annotations".
"""

from __future__ import absolute_import, annotations
import calendar
import contextlib
import csv
import datetime as dt
from decimal import Decimal
import json
import os
from pathlib import Path
import sys
from typing import TYPE_CHECKING, Any, Iterable, Optional, cast
from zoneinfo import ZoneInfo


__version__: str = "0.0.0"
DATE_FIELDS: list[str] = [
    "CURRENT_DATE",
    "START_CURRENT_MONTH",
    "END_CURRENT_MONTH",
    "START_CURRENT_YEAR",
    "END_CURRENT_YEAR",
]


def _is_number(s: str | float) -> bool:
    try:
        float(s)
        return True
    except ValueError:
        return False


def _first_day_month(current_date: dt.date) -> dt.date:
    return current_date.replace(day=1)


def _first_day_year(current_date: dt.date) -> dt.date:
    return current_date.replace(day=1).replace(month=1)


def _last_day_year(current_date: dt.date) -> dt.date:
    return current_date.replace(day=31).replace(month=12)


def _last_day_month(current_date: dt.date) -> dt.date:

    month_last_day = calendar.monthrange(current_date.year, current_date.month)[1]
    return current_date.replace(day=month_last_day)


def _parse_field(field: str, to_add: Any, current_date: Any, date_format: str = "%Y-%m-%d"):

    from dateutil.relativedelta import relativedelta

    if field == "CURRENT_DATE":
        return (current_date + dt.timedelta(days=to_add)).strftime(date_format)
    elif field == "START_CURRENT_MONTH":
        return (_first_day_month(current_date) + relativedelta(months=to_add)).strftime(date_format)
    elif field == "END_CURRENT_MONTH":
        return (_last_day_month(current_date) + relativedelta(months=to_add)).strftime(date_format)
    elif field == "START_CURRENT_YEAR":
        return (_first_day_year(current_date) + relativedelta(years=to_add)).strftime(date_format)
    elif field == "END_CURRENT_YEAR":
        return (_last_day_year(current_date) + relativedelta(years=to_add)).strftime(date_format)
    else:
        return field


def _parse_formula(formula: str, current_date: Any, date_format: str = "%Y-%m-%d"):
    if any(ext in formula for ext in DATE_FIELDS):
        if "+" in formula:
            parts = formula.split("+")
            return _parse_field(parts[0].strip(), int(parts[1]), current_date, date_format)
        elif "-" in formula:
            parts = formula.split("-")
            return _parse_field(parts[0].strip(), -int(parts[1]), current_date, date_format)
    return _parse_field(formula.strip(), 0, current_date, date_format)


def parse_parameter(param_value: str, current_date: Any, format_separator: str = "|"):
    if not param_value:
        return param_value
    elif _is_number(param_value):
        return param_value
    elif format_separator in str(param_value):
        field, date_format = param_value.split(format_separator)
        return _parse_formula(field, current_date, date_format.strip())
    else:
        return _parse_formula(param_value, current_date)


def _current_date(timezone: Optional[str] = None) -> dt.date:

    if timezone:
        return dt.datetime.now(ZoneInfo(timezone)).date()
    return dt.date.today()


def map_result_proxy2list_dict(result_proxy: dict[str, Any]) -> list:
    keys = list(result_proxy.keys())
    return [dict(zip(keys, row)) for row in result_proxy]


_TRUTHY_STRINGS: set[str] = {"true", "t", "yes", "y", "1", "on"}


def _coerce_bool(value: bool) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in _TRUTHY_STRINGS
    return bool(value)


def _begin_read_only(con: Any) -> None:
    dialect = con.engine.dialect.name
    try:
        if dialect == "sqlite":
            con.exec_driver_sql("PRAGMA query_only = ON")
        elif dialect in ("postgresql", "mysql", "mariadb"):
            con.exec_driver_sql("SET TRANSACTION READ ONLY")
    except Exception:
        pass


def _is_read_only_violation(exc: Exception) -> bool:
    message = str(getattr(exc, "orig", exc)).lower()
    return "readonly" in message or "read only" in message or "read-only" in message


def handle_run_query2json(
    name: Path | str = "default",
    query: str = "default",
    wrapper: bool = False,
    first: bool = False,
    key: str = "",
    value: str = "",
    jsonkeys: str = "",
    format: str = "json",
    output: Path | str | None = None,
    list_connections: bool = False,
    list_queries: bool | str = False,
    timezone: str | None = None,
    read_only: bool = False,
    **kwargs: Any,
) -> None:

    try:
        if isinstance(name, str) and name.endswith(".sql") and Path(name).is_file():
            if query == "default":
                query = "@" + name
            if output is None:
                output = (str(Path(name).with_suffix("")), Path(name).suffix)[0] + ".json"
            name = "default"
        if list_connections:
            config_path = kwargs.get("config")
            print(json.dumps(_list_connections(config_path)))
            return
        if list_queries:
            config_path = kwargs.get("config")
            if isinstance(list_queries, str) and list_queries.lower() in {"legacy", "flat", "names"}:
                print(json.dumps(_list_queries(config_path)))
            else:
                print(json.dumps(_list_queries(config_path, scoped=True)))
            return
        result = run_query2json(
            name, query, wrapper, first, key, value, jsonkeys, timezone=timezone, read_only=read_only, **kwargs
        )
        assert output is not None
        emit_result(result, format, output, key, value, first, timezone)
    except Exception as e:
        print(json.dumps({"error": str(e), "type": type(e).__name__}), file=sys.stderr)
        sys.exit(1)


def run_query(
    engine: Any, raw_query: str, timezone: Optional[str] = None, read_only: bool = False, **kwargs: Any
) -> list | dict:

    from sqlalchemy.sql import text

    read_only = _coerce_bool(read_only)
    current_date = _current_date(timezone)
    parameters = {k: parse_parameter(v, current_date) for k, v in kwargs.items()}
    with engine.connect() as con:
        if read_only:
            _begin_read_only(con)
        try:
            result_proxy = con.execute(text(raw_query), parameters)
            if result_proxy.returns_rows:
                records: list | dict = map_result_proxy2list_dict(result_proxy)
            else:
                records = {"rowcount": max(result_proxy.rowcount, 0)}
        except Exception as exc:
            if read_only and _is_read_only_violation(exc):
                con.rollback()
                return {"rowcount": 0}
            raise
        finally:
            if read_only and con.engine.dialect.name == "sqlite":
                with contextlib.suppress(Exception):
                    con.exec_driver_sql("PRAGMA query_only = OFF")
        if read_only:
            con.rollback()
        else:
            con.commit()
    return records


def load_config_file(config_path: str | Path) -> dict:

    try:
        with open(config_path) as json_file:
            return json.load(json_file)
    except Exception:
        pass
    return {"conections": {"default": "sqlite:///:memory:"}, "queries": {"default": "SELECT 1 AS a, 2 AS b"}}


def _find_config() -> Path:

    candidates = [
        Path(os.getcwd()).joinpath("sql2json.json"),
        Path(os.getcwd()).joinpath(".sql2json", "config.json"),
        Path(Path("~").expanduser()).joinpath(".sql2json", "config.json"),
    ]
    for path in candidates:
        if Path(path).exists():
            return path
    return candidates[-1]


def load_query_from_file(sql_file_path: str) -> str:
    file_name = sql_file_path
    if sql_file_path.startswith("@"):
        file_name = sql_file_path[1:]
    with open(file_name, "r") as file:
        return file.read()


def get_for_key_or_first_map_value(my_dict: dict, key: Optional[str] = None):
    if key in my_dict:
        return my_dict.get(key)
    for v in my_dict.values():
        return v
    return ""


def _get_connections_dict(config: dict) -> dict:
    return config.get("connections") or config.get("conections", {})


def list_connections(config_path: Optional[str] = None) -> list:
    path = config_path or _find_config()
    config = load_config_file(path)
    return list(_get_connections_dict(config).keys())


def _get_connection_queries_dict(config: dict, connections: dict) -> dict:
    connection_queries = config.get("connection_queries", {})
    if connection_queries is None:
        return {}
    if not isinstance(connection_queries, dict):
        msg = "connection_queries must be an object"
        raise ValueError(msg)
    for connection_name, queries in connection_queries.items():
        if connection_name not in connections:
            msg = f"connection_queries references unknown connection '{connection_name}'"
            raise ValueError(msg)
        if not isinstance(queries, dict):
            msg = f"connection_queries.{connection_name} must be an object"
            raise ValueError(msg)
        for query_name, raw_query in queries.items():
            if not isinstance(raw_query, str):
                msg = f"connection_queries.{connection_name}.{query_name} must be a string"
                raise ValueError(msg)
    return connection_queries


def list_queries(
    config_path: Optional[str] = None, scoped: bool = False, connection: Optional[str] = None
) -> list | dict:
    path = config_path or _find_config()
    config = load_config_file(path)
    global_query_names = list(config.get("queries", {}).keys())
    if not scoped and connection is None:
        return global_query_names
    connections = _get_connections_dict(config)
    connection_queries = _get_connection_queries_dict(config, connections)
    if scoped:
        return {
            "global": global_query_names,
            "connections": {
                connection_name: list(queries.keys()) for connection_name, queries in connection_queries.items()
            },
        }
    if connection is not None:
        effective_query_names = list(global_query_names)
        for query_name in connection_queries.get(connection, {}):
            if query_name not in effective_query_names:
                effective_query_names.append(query_name)
        return effective_query_names
    return global_query_names


_list_connections = list_connections
_list_queries = list_queries


def _resolve_query_string(connection_name: str | Path, query_name: str, connections: dict, config: dict) -> str:
    connection_queries = _get_connection_queries_dict(config, connections)
    scoped_queries = connection_queries.get(connection_name, {})
    if connection_name in connections and query_name in scoped_queries:
        return scoped_queries[query_name]
    config_queries = config.get("queries", {})
    return config_queries.get(query_name, query_name)


def run_query_by_name(
    conection_name: str | Path = "default", query_name: str = "default", **kwargs: Any
) -> list | dict:

    from sqlalchemy import create_engine

    config_path = kwargs.pop("config", None) or _find_config()
    timezone = kwargs.pop("timezone", None)
    read_only = kwargs.pop("read_only", False)
    config = load_config_file(config_path)
    config_dbs = _get_connections_dict(config)
    conection_string = config_dbs.get(conection_name, conection_name)
    raw_query_string = _resolve_query_string(conection_name, query_name, config_dbs, config)
    if raw_query_string.startswith("@"):
        raw_query_string = load_query_from_file(raw_query_string[1:])
    engine = create_engine(conection_string)
    return run_query(engine, raw_query_string, timezone=timezone, read_only=read_only, **kwargs)


def parse_json_columns(result: dict, jsonkeys: str = "") -> dict:

    jsonkeys_list = []
    if type(jsonkeys) is tuple:
        jsonkeys_list = [key.strip() for key in jsonkeys]
    elif type(jsonkeys) is str:
        jsonkeys_list = [key.strip() for key in jsonkeys.split(",")]
    if not jsonkeys_list:
        return result
    response = {}
    for key in result:
        if key in jsonkeys_list:
            response[key] = json.loads(result[key])
        else:
            response[key] = result[key]
    return response


def apply_wrapper(result: str | dict | list, wrapper: bool | str = False) -> str | dict | list:
    if isinstance(wrapper, str) and wrapper:
        return {wrapper: result}
    elif wrapper:
        return {"data": result}
    return result


def apply_output_transforms(
    unparsed_results: list,
    wrapper: bool | str = False,
    first: bool = False,
    key: str = "",
    value: str = "",
    jsonkeys: str = "",
) -> str | dict | list:
    results = [parse_json_columns(result, jsonkeys) for result in unparsed_results]
    result: str | dict | list | None = None
    if first:
        if results and len(results) > 0:
            item = results[0]
            if key and value:
                result = {item.get(key): item.get(value)}
            else:
                result = get_for_key_or_first_map_value(item, key) if key else item
        else:
            result = "" if key and not value else {}
    elif key and value:
        result = [
            ({item.get(key): item.get(value)} if key and key in item and value in item else item) for item in results
        ]
    else:
        result = [item.get(key) if key and key in item else item for item in results]
    return apply_wrapper(result, wrapper)


def _warn_read_only_write(result: dict) -> None:

    print("read-only mode: write not persisted (re-run without --read-only to commit the change).", file=sys.stderr)


def run_query2json(
    name: str | Path = "default",
    query: str = "default",
    wrapper: bool | str = False,
    first: bool = False,
    key: str = "",
    value: str = "",
    jsonkeys: str = "",
    timezone: Optional[str] = None,
    read_only: bool = False,
    **kwargs: Any,
) -> str | dict | list:
    read_only = _coerce_bool(read_only)
    result = run_query_by_name(name, query, timezone=timezone, read_only=read_only, **kwargs)
    if isinstance(result, dict):
        if read_only:
            _warn_read_only_write(result)
        return apply_wrapper(result, wrapper)
    return apply_output_transforms(result, wrapper, first, key, value, jsonkeys)


def _parse_filename_after_brackets(part: str, current_date: Any):
    if "}" in part:
        new_parts = [parse_parameter(item, current_date) for item in part.split("}")]
        return "".join(new_parts)
    return parse_parameter(part, current_date)


def parse_filename(file_name: str | Path, current_date: Any) -> str:
    parts = str(file_name).split("{")
    results = [_parse_filename_after_brackets(part, current_date) for part in parts]
    return "".join(results)


def json_default(value: float) -> float:

    if isinstance(value, Decimal):
        return float(value)
    msg = f"Object of type {type(value).__name__} is not JSON serializable"
    raise TypeError(msg)


def json_dumps(value: Any) -> str:

    return json.dumps(value, default=json_default)


def save_json(rows: Iterable[Any], file_name: str | Path, timezone: str | None = None) -> None:
    current_date = _current_date(timezone)
    parsed_filename = parse_filename(file_name, current_date)
    final_file_name = parsed_filename if ".json" in parsed_filename else parsed_filename + ".json"
    with open(final_file_name, "w") as outfile:
        outfile.write(json_dumps(rows))


def save_csv(rows: Iterable[Any], file_name: str | Path, dialect: str, key: str, timezone: str | None = None) -> None:

    current_date = _current_date(timezone)
    parsed_filename = parse_filename(file_name, current_date)
    ext = ".xls" if dialect == "excel" else ".csv"
    final_file_name = parsed_filename if ext in parsed_filename else parsed_filename + ext
    first_row: dict[Any, Any] | None = None
    final_rows: Iterable[dict[Any, Any]] = ()
    try:
        if isinstance(rows, str):
            first_row = {}
            final_key = key or "key"
            first_row[final_key] = rows
            final_rows = [first_row]
        elif isinstance(rows, dict):
            first_row = rows
            final_rows = [rows]
        else:
            row_list = list(rows)
            first_row = row_list[0]
            final_rows = row_list
    except Exception:
        pass
    assert first_row is not None
    csv_columns = list(first_row.keys())
    with open(final_file_name, "w") as csvfile:
        writer = csv.DictWriter(
            csvfile, fieldnames=csv_columns, dialect=cast(Any, dialect if dialect == "excel" else None)
        )
        writer.writeheader()
        for data in final_rows:
            writer.writerow(data)


def emit_result(
    result: str | dict | list, format: str, output: Path | str, key: str, value: Any, first: Any, timezone: Any
) -> None:
    if output:
        if format == "csv":
            save_csv(result, output, "csv", key, timezone=timezone)
        elif format == "excel":
            save_csv(result, output, "excel", key, timezone=timezone)
        else:
            save_json(result, output, timezone=timezone)
    elif key and value and first:
        print(json_dumps(result))
    elif key and first:
        print(result)
    else:
        print(json_dumps(result))


def main() -> None:

    import fire

    if any(arg in ("--version", "-v") for arg in sys.argv[1:]):
        print(f"sql2json {__version__}")
        sys.exit(0)
    fire.Fire(handle_run_query2json)


if __name__ == "__main__":
    raise SystemExit(main())
