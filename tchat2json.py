#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement tchat2json.py, a Termux CLI tool that converts chat-export text files into JSON, CSV, or SQLite files.

## Goal
Parse chat exports whose lines look like [YYYY-MM-DD HH:MM:SS] user: message, group or flatten them, and write each input to a sibling file in the requested format. Inputs are UTF-8 text files named on the command line, or every .txt file in the current directory. Typical use is converting WhatsApp-style exports containing Persian text on Android (Termux); non-ASCII content must round-trip unchanged.

## Interface
Module functions:
- parse_chat(text: str) -> list[dict[str, str]]: extract messages from raw text.
- group_by_user(messages: list[dict[str, str]]) -> list[dict[str, object]]: collapse to per-user groups.
- write_json(records: list[dict[str, object]], dst: Path) -> None
- write_csv(records: list[dict[str, object]], dst: Path, fields: list[str]) -> None
- write_db(records: list[dict[str, object]], dst: Path, fields: list[str]) -> None
- main() -> None
Constant LINE_RE: compiled, start-anchored regex for a timestamp in brackets (four-digit year through two-digit seconds), a user, and a message.
Argparse (default prog): positional input, nargs="*", type Path; -t/--time store_true (keep timestamps); -o/--output choices json, csv, db, default json; -m/--merge store_true (group per user; default False, see Known Issues); -r/--remove store_true (delete each source after writing). Entry: raise SystemExit(main()).

## Behavior & Invariants
- A matching line yields a dict with keys time, user (stripped), msg (right-stripped). A non-matching, non-blank line is appended to the previous message's msg after a newline (raw, unstripped); with no previous message it is dropped.
- Messages whose msg strips to "[No Text/Media]" are discarded.
- Merge mode: one record per user in first-appearance order, {"user": u, "msg": [distinct messages in first-seen order]}; fields ["user", "msg"].
- Flat mode: per-message records in file order; without --time the time key is removed; fields are ["time", "user", "msg"] with --time, else ["user", "msg"].
- No positional inputs: use sorted *.txt of the current directory; if none, exit via sys.exit with "error: no .txt files found in current directory". Any missing input file exits via sys.exit with "error: file not found: {src}". Both exit status 1.
- Output path: same stem, suffix .json/.csv/.db per -o.
- JSON: json.dumps(records, ensure_ascii=False, indent=2) written through dh.atomic_write (temp file plus atomic rename, UTF-8).
- CSV: csv.DictWriter with fieldnames=fields, extrasaction="ignore"; a list-valued msg is serialized with json.dumps(ensure_ascii=False); file opened with newline="" and UTF-8.
- DB: sqlite3 table named messages with every field a TEXT column; named-parameter executemany insert; commit and close.
- Per input print "Parsed {count} records -> {dst}". With --remove also unlink the source and print "Removed original file: {src}".

## Known Issues
- The source declares -m/--merge with default=True, so merging is always active and the flag is inert. Intended behavior: default False; merge only when -m is passed.

## Constraints
 Stdlib: argparse, csv, json, pathlib, re, sqlite3, sys, typing. External: dh.atomic_write only (writes str data atomically when encoding is given). No third-party code beyond dh.
"""

from __future__ import annotations
import argparse
import csv
import json
from pathlib import Path
import re
import sqlite3
import sys
from typing import TYPE_CHECKING

from dh import atomic_write


LINE_RE = re.compile(r"^\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\]\s+(.*?):\s?(.*)$")


def parse_chat(text: str) -> list[dict[str, str]]:
    messages: list[dict[str, str]] = []
    for line in text.splitlines():
        match = LINE_RE.match(line)
        if match:
            time, user, msg = match.groups()
            messages.append({"time": time, "user": user.strip(), "msg": msg.rstrip()})
        elif messages and line.strip():
            messages[-1]["msg"] += "\n" + line
    return messages


def group_by_user(messages: list[dict[str, str]]) -> list[dict[str, object]]:
    users: dict[str, list[str]] = {}
    order: list[str] = []
    for m in messages:
        u = m["user"]
        if u not in users:
            users[u] = []
            order.append(u)
        if m["msg"] not in users[u]:
            users[u].append(m["msg"])
    return [{"user": u, "msg": users[u]} for u in order]


def write_json(records: list[dict[str, object]], dst: Path) -> None:

    atomic_write(dst, json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")


def write_csv(records: list[dict[str, object]], dst: Path, fields: list[str]) -> None:

    with dst.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for r in records:
            row = dict(r)
            if isinstance(row.get("msg"), list):
                row["msg"] = json.dumps(row["msg"], ensure_ascii=False)
            writer.writerow(row)


def write_db(records: list[dict[str, object]], dst: Path, fields: list[str]) -> None:

    conn = sqlite3.connect(dst)
    cur = conn.cursor()
    cols = ", ".join(f"{f} TEXT" for f in fields)
    cur.execute(f"CREATE TABLE messages ({cols})")
    placeholders = ", ".join(f":{f}" for f in fields)
    rows = []
    for r in records:
        row = dict(r)
        if isinstance(row.get("msg"), list):
            row["msg"] = json.dumps(row["msg"], ensure_ascii=False)
        rows.append(row)
    cur.executemany(f"INSERT INTO messages ({', '.join(fields)}) VALUES ({placeholders})", rows)
    conn.commit()
    conn.close()


def main() -> None:

    parser = argparse.ArgumentParser()
    parser.add_argument("input", nargs="*", type=Path)
    parser.add_argument("-t", "--time", action="store_true")
    parser.add_argument("-o", "--output", choices=["json", "csv", "db"], default="json")
    parser.add_argument("-m", "--merge", action="store_true", default=True)
    parser.add_argument("-r", "--remove", action="store_true")
    args = parser.parse_args()
    if args.input:
        srcs = list(args.input)
    else:
        srcs = sorted(Path.cwd().glob("*.txt"))
        if not srcs:
            sys.exit("error: no .txt files found in current directory")
    for src in srcs:
        if not src.is_file():
            sys.exit(f"error: file not found: {src}")
    for src in srcs:
        messages = parse_chat(src.read_text(encoding="utf-8"))
        messages = [m for m in messages if m["msg"].strip() != "[No Text/Media]"]
        records: list[dict[str, object]]
        if args.merge:
            records = group_by_user(messages)
            fields = ["user", "msg"]
        else:
            if not args.time:
                for m in messages:
                    m.pop("time", None)
            records = [dict(m) for m in messages]
            fields = ["time", "user", "msg"] if args.time else ["user", "msg"]
        ext = {"json": ".json", "csv": ".csv", "db": ".db"}[args.output]
        dst: Path = src.with_suffix(ext)
        if args.output == "json":
            write_json(records, dst)
        elif args.output == "csv":
            write_csv(records, dst, fields)
        else:
            write_db(records, dst, fields)
        print(f"Parsed {len(records)} records -> {dst}")
        if args.remove:
            src.unlink()
            print(f"Removed original file: {src}")


if __name__ == "__main__":
    raise SystemExit(main())
