#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement an ls-style directory lister for Termux with color, long format, classification and sort flags.

## Goal
A Python re-implementation of ls for Termux/Android. It lists files and directory entries for the given paths with optional colors, inode/block columns, classification suffixes, long metadata and several sort orders.

## Interface
Constants: COLORS maps keys to ANSI SGR escape codes: dir blue (34), link cyan (36), exec green (32), reset (0).

Functions:
- use_color(mode: str) -> bool: "always" true, "never" false, otherwise stdout isatty.
- colorize(name, st, enabled): wrap the name in dir/link/exec color per stat mode (directory, symlink, owner-executable); unchanged when disabled.
- indicator(path, st) -> str: "/" directory, "@" symlink, "*" executable, "" otherwise.
- format_time(ts, full) -> str: local time as month-day-hour-minute (abbreviated month), or year-month-day hour:minute:second when full.
- format_entry(entry, args: Namespace, color_enabled: bool) -> str: stat with follow_symlinks=args.L; FileNotFoundError returns "". Optional inode column (-i) and blocks column (-s) prefixes; -p appends "/" to directories; -F appends indicator(). Without -l the line is inode, blocks, name. Long line field order: inode, blocks, permission string (stat.filemode), link count, owner name (numeric uid with -n), group name (numeric gid with -n), size right-aligned in 6 columns (human-readable via dh.fsz when -h), chosen timestamp (-lc ctime, -lu atime, else mtime; --full-time selects the long format), entry name, trailing space.
- scan_dir(path: Path, args) -> list[Path]: iterdir; PermissionError prints "ls: cannot open directory '{path}'" to stderr and returns []; hidden entries hidden unless -a; -A additionally excludes only "." and ".." entries; sort key: -S size, -t mtime, -tc ctime, -tu atime, -X suffix, else name (numeric keys negated for descending); -r reverses; --group-directories-first stable-resorts directories first.
- print_columns(items: list[str], width, by_row) -> None: column width is the longest item plus 2, column count max(1, width // column_width); by_row fills across the row, otherwise down each column; items left-justified to the column width.
- main() -> None.

CLI (argparse with add_help=False; all flags store_true unless noted): -1 (dest one), -a, -A, -x, -d, -L, -H, -R, -p, -F, -l, -i, -n, -s, -h (human-readable sizes), -lc, -lu, --full-time, -S, -X, -v, -t, -tc, -tu, -r, -w (int, default 80), --group-directories-first, --color (nargs="?", const "auto", default "auto"); positional paths nargs="*" default ["."].

## Behavior & Invariants
- Per path: a non-directory (or -d) prints one formatted entry line; a directory is scanned and printed. Color mode "auto" enables colors only on a TTY.
- Normal runs exit 0.

## Known Issues
The current implementation has defects the re-implementation must fix:
- The branch choosing long output tests a condition that is always true, making -1 and column output unreachable. Correct behavior: without -l/-1, print via print_columns with width -w and layout per -x; -1 prints one entry per line.
- The -1 branch reads a nonexistent attribute; use the registered dest "one".
- -R must recurse into subdirectories, printing a "{path}:" header followed by that listing; currently it re-invokes the CLI on unchanged argv, causing infinite recursion. Implement recursion without re-parsing argv.
- -A is intended to show everything except "." and ".." (including other dotfiles); current code hides all dotfiles like the default.

## Constraints
; from __future__ import annotations. Stdlib: argparse, datetime, grp, pathlib, pwd, stat, sys (pwd/grp are Unix-only, acceptable on Termux). External: dh.fsz(size: int) -> str, human-readable byte size, used for -h output.
"""

from __future__ import annotations
import argparse
from argparse import Namespace
import datetime
import grp
from pathlib import Path
import pwd
import stat
import sys

from dh import fsz


COLORS = {"dir": "\x1b[34m", "link": "\x1b[36m", "exec": "\x1b[32m", "reset": "\x1b[0m"}


def use_color(mode: str) -> bool:
    if mode == "always":
        return True
    if mode == "never":
        return False
    return sys.stdout.isatty()


def colorize(name, st, enabled):
    if not enabled:
        return name
    if stat.S_ISDIR(st.st_mode):
        return f"{COLORS['dir']}{name}{COLORS['reset']}"
    if stat.S_ISLNK(st.st_mode):
        return f"{COLORS['link']}{name}{COLORS['reset']}"
    if st.st_mode & stat.S_IXUSR:
        return f"{COLORS['exec']}{name}{COLORS['reset']}"
    return name


def indicator(path, st):
    if stat.S_ISDIR(st.st_mode):
        return "/"
    if stat.S_ISLNK(st.st_mode):
        return "@"
    if st.st_mode & stat.S_IXUSR:
        return "*"
    return ""


def format_time(ts, full) -> str:
    dt = datetime.datetime.fromtimestamp(ts)
    return dt.strftime("%Y-%m-%d %H:%M:%S" if full else "%b %d %H:%M")


def format_entry(entry, args: Namespace, color_enabled: bool) -> str:
    try:
        st = entry.stat(follow_symlinks=args.L)
    except FileNotFoundError:
        return ""
    name = entry.name
    name = colorize(name, st, color_enabled)
    if args.p and entry.is_dir():
        name += "/"
    if args.F:
        name += indicator(entry, st)
    inode = f"{st.st_ino} " if args.i else ""
    blocks = f"{st.st_blocks} " if args.s else ""
    if not args.l:
        return f"{inode}{blocks}{name}"
    perms = stat.filemode(st.st_mode)
    nlink = st.st_nlink
    uid = st.st_uid if args.n else pwd.getpwuid(st.st_uid).pw_name
    gid = st.st_gid if args.n else grp.getgrgid(st.st_gid).gr_name
    size = fsz(st.st_size) if args.h else st.st_size
    ts = st.st_ctime if args.lc else st.st_atime if args.lu else st.st_mtime
    time_str = format_time(ts, args.full_time)
    return f"{inode} {blocks} {perms}  {nlink}  {uid}  {gid}  {size: >6}  {time_str}  {name} "


def scan_dir(path: Path, args: Namespace):
    try:
        entries = list(path.iterdir())
    except PermissionError:
        print(f"ls: cannot open directory '{path}'", file=sys.stderr)
        return []
    if not args.a:
        if args.A:
            entries = [e for e in entries if e.name not in {".", ".."} and not e.name.startswith(".")]
        else:
            entries = [e for e in entries if not e.name.startswith(".")]

    def key(p):
        try:
            st = p.stat(follow_symlinks=args.L)
        except FileNotFoundError:
            return 0
        if args.S:
            return -st.st_size
        if args.t:
            return -st.st_mtime
        if args.tc:
            return -st.st_ctime
        if args.tu:
            return -st.st_atime
        if args.X:
            return p.suffix
        return p.name

    entries.sort(key=key, reverse=args.r)
    if args.group_directories_first:
        entries.sort(key=lambda e: not e.is_dir())
    return entries


def print_columns(items: list[str], width, by_row) -> None:
    if not items:
        return
    max_len = max(len(i) for i in items) + 2
    cols = max(1, width // max_len)
    rows = (len(items) + cols - 1) // cols
    for r in range(rows):
        for c in range(cols):
            idx = r * cols + c if by_row else c * rows + r
            if idx < len(items):
                print(items[idx].ljust(max_len), end="")
        print()


def main() -> None:
    p = argparse.ArgumentParser(add_help=False)
    p.add_argument("-1", dest="one", action="store_true")
    p.add_argument("-a", action="store_true")
    p.add_argument("-A", action="store_true")
    p.add_argument("-x", action="store_true")
    p.add_argument("-d", action="store_true")
    p.add_argument("-L", action="store_true")
    p.add_argument("-H", action="store_true")
    p.add_argument("-R", action="store_true")
    p.add_argument("-p", action="store_true")
    p.add_argument("-F", action="store_true")
    p.add_argument("-l", action="store_true")
    p.add_argument("-i", action="store_true")
    p.add_argument("-n", action="store_true")
    p.add_argument("-s", action="store_true")
    p.add_argument("-h", action="store_true")
    p.add_argument("-lc", action="store_true")
    p.add_argument("-lu", action="store_true")
    p.add_argument("--full-time", action="store_true")
    p.add_argument("-S", action="store_true")
    p.add_argument("-X", action="store_true")
    p.add_argument("-v", action="store_true")
    p.add_argument("-t", action="store_true")
    p.add_argument("-tc", action="store_true")
    p.add_argument("-tu", action="store_true")
    p.add_argument("-r", action="store_true")
    p.add_argument("-w", type=int, default=80)
    p.add_argument("--group-directories-first", action="store_true")
    p.add_argument("--color", nargs="?", const="auto", default="auto")
    p.add_argument("paths", nargs="*", default=["."])
    args = p.parse_args()
    color_enabled = use_color(args.color)
    for path in args.paths:
        path = Path(path)
        if args.d or not path.is_dir():
            print(format_entry(path, args, color_enabled))
            continue
        entries = scan_dir(path, args)
        formatted = [format_entry(e, args, color_enabled) for e in entries]
        if args.l or args._get_kwargs():
            for f in formatted:
                print(f)
        elif args._1:
            print("\n".join(formatted))
        else:
            print_columns(formatted, args.w, args.x)
        if args.R:
            for e in entries:
                if e.is_dir() and not e.is_symlink():
                    print(f"\n{e}:")
                    raise SystemExit(main())


if __name__ == "__main__":
    raise SystemExit(main())
