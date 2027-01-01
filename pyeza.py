#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux-style directory lister in the spirit of eza/ls, showing files and directories with icons, ANSI colors, a long format with permissions and human-readable sizes, git status marks, JSON output, column mode, recursion, and a tree view.

## Goal
A drop-in `ls` replacement for the Termux CLI: given one or more paths, list their entries with rich formatting. Default output is a two-column layout; -l switches to a long listing; -R recurses into subdirectories; --tree draws a tree; --json emits machine-readable records; --icons prefixes emoji icons; --git decorates entries with git status; --no-color disables ANSI colors; -a shows hidden entries.

## Interface
- colorize(text: str, mode: int, link_target: str | None = None) -> str: wrap text in ANSI codes by file mode: directories bold blue, symlinks cyan, user-executable files green, otherwise unstyled. (link_target is accepted but unused.)
- detect_icon(name: str, mode: int) -> str: directories get a folder emoji, symlinks a link emoji; otherwise by lowercased extension: images (png, jpg, jpeg, gif, webp) a picture emoji, code (py, sh) a snake emoji, archives (zip, tar, gz, bz2, xz) a package emoji, default a document emoji.
- get_git_status_for_dir(path: str) -> dict[str, dict[str, str]]: run "git -C <path> status --porcelain=v2 -z" capturing bytes with stderr suppressed and check=False; if the git executable is missing return an empty dict. Parse NUL-separated records starting with the digit-record marker, extract the two status characters and the final path component, and map filename to {"index": X, "work": Y, "raw": XY}.
- class Entry: __init__(self, path: str, name: str, stat_obj, link_target=None, git=None) -> None storing those five attributes (self.stat holds the lstat result).
- mode_to_string(mode: int) -> str: ten-character permission string (d, l, or dash, then three rwx triads).
- output_long(entries: list[Entry], icons=False, colors=True, human=True) -> None: one line per entry: mode string, link count (width 2), owner name (width 8, via pwd.getpwuid), group name (width 8, via grp.getgrgid), size right-aligned in width 6 formatted with dh.fsz when human else raw bytes, modification time as "%Y-%m-%d %H:%M", then the name (icon prefix, then colorization), then a space and the raw XY git mark when the entry has git info.
- output_columns(entries: list[Entry], icons=False, colors=True, width=None) -> None: two columns. Column width is half of width, which defaults to the COLUMNS environment variable when numeric, else shutil.get_terminal_size().columns, else 48; minimum 20. Entries longer than the column width are truncated: ANSI codes stripped and the text cut to width-minus-one characters with an ellipsis appended. Rows are padded to the column width using visible length (ANSI-stripped length) and printed.
- print_tree(base: str | Path, prefix: str = "", icons=False, colors=True) -> None: sorted children of base; on PermissionError print the prefix plus " [permission denied]"; per entry print the tree connector (branch glyph or last-item glyph) plus the colored/iconified name (lstat, skipping entries that vanished); recurse into directories with a continuation prefix.
- list_recursive(base: str | Path, args: Namespace, depth=0) -> None: print a "base:" header (preceded by a blank line) for every level except the first; list entries as in main (hidden filtered unless -a, git map when --git, symlink targets resolved); print them; then recurse into each directory entry.
- print_entries(entries: list[Entry], args: Namespace) -> None: --json prints a JSON array (indent 2) of records with keys name, size (st_size), mode (mode_to_string), mtime (st_mtime), git (mapping or None), and type ("dir", "link", or "file"); -l uses output_long(icons=args.icons, colors=not no_color); otherwise output_columns.
- main() -> None: the driver.

CLI (argparse, prog default): positional paths, nargs "*", default ["."], "Files or directories"; -l/--long, -a/--all, -R/--recursive, --tree, --icons, --json, --git, --no-color, all store_true.

## Behavior and Invariants
- For each requested path: with multiple paths, print "path:" as a header first. --tree takes precedence and prints a tree; -R recurses; a single file or symlink argument is listed via print_entries as a one-entry list (lstat, optional git lookup in the parent directory); a directory is listed from sorted iterdir: PermissionError prints "Permission denied: <path>" and continues; dotfiles are hidden unless -a; vanished entries are skipped; symlinks get their readlink target stored (None on OSError); git status is fetched once per directory when --git.
- All stat calls use lstat semantics; entries are always sorted by name; recursion in -R and --tree is unbounded depth.
- Hidden entries are also excluded from recursion when not shown.
- Colors are applied unless --no-color; icons only with --icons; --json ignores icons and colors and prints one record per listed entry.
- Missing git binary, unreadable directories, and races (entry disappearing between listing and stat) are handled without aborting the run.
- Exit status is 0 (main returns None, wrapped by SystemExit).

## Constraints
- ; from __future__ import annotations; typed signatures.
- Stdlib: argparse, datetime, grp, json, os (getenv), pathlib, pwd, re, shutil, stat, subprocess. Third-party: dh (only fsz, a human-readable byte-size formatter used for the size column). pwd and grp are Unix-only stdlib and expected to work on Termux.
- Keep the design: single Entry record flowing through three renderers (long, columns, json), lstat everywhere, per-directory single git invocation, plain iterative printing (no buffering).
- Entrypoint: under if __name__ == "__main__", raise SystemExit(main()).

## Spec Gaps
- --tree on a plain file path has no defined behavior in the original; treat directories as the only meaningful tree input and keep any failure non-critical.
- The symlink target value is captured but never rendered in the long format; preserving the parameter is enough.
"""

from __future__ import annotations
import argparse
from argparse import Namespace
import datetime
import grp
import json
from os import getenv
from pathlib import Path
import pwd
import re
import shutil
import stat
import subprocess

from dh import fsz


def colorize(text: str, mode: int, link_target: str | None = None) -> str:
    if stat.S_ISDIR(mode):
        return f"\x1b[34;1m{text}\x1b[0m"
    if stat.S_ISLNK(mode):
        return f"\x1b[36m{text}\x1b[0m"
    if mode & stat.S_IXUSR:
        return f"\x1b[32m{text}\x1b[0m"
    return text


def detect_icon(name: str, mode: int) -> str:
    if stat.S_ISDIR(mode):
        return "📁"
    if stat.S_ISLNK(mode):
        return "🔗"
    ext = name.lower().split(".")[-1]
    if ext in {"png", "jpg", "jpeg", "gif", "webp"}:
        return "🖼️"
    if ext in {"py", "sh"}:
        return "🐍"
    if ext in {"zip", "tar", "gz", "bz2", "xz"}:
        return "📦"
    return "📄"


def get_git_status_for_dir(path: str) -> dict[str, dict[str, str]]:
    try:
        p = subprocess.run(
            ["git", "-C", path, "status", "--porcelain=v2", "-z"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=False,
            check=False,
        )
    except FileNotFoundError:
        return {}
    out = p.stdout
    result = {}
    records = out.split(b"\x00")
    for rec in records:
        if not rec.startswith(b"1 "):
            continue
        parts = rec.split(b" ")
        if len(parts) < 8:
            continue
        xy = parts[1].decode("utf-8")
        x, y = xy[0], xy[1]
        filename = parts[-1].decode("utf-8", errors="ignore")
        result[filename] = {"index": x, "work": y, "raw": xy}
    return result


class Entry:
    def __init__(self, path: str, name: str, stat_obj, link_target=None, git=None) -> None:
        self.path = path
        self.name = name
        self.stat = stat_obj
        self.link_target = link_target
        self.git = git


def mode_to_string(mode: int) -> str:
    chars = []
    chars.append("d" if stat.S_ISDIR(mode) else "l" if stat.S_ISLNK(mode) else "-")
    perms = [
        (stat.S_IRUSR, "r"),
        (stat.S_IWUSR, "w"),
        (stat.S_IXUSR, "x"),
        (stat.S_IRGRP, "r"),
        (stat.S_IWGRP, "w"),
        (stat.S_IXGRP, "x"),
        (stat.S_IROTH, "r"),
        (stat.S_IWOTH, "w"),
        (stat.S_IXOTH, "x"),
    ]
    for bit, ch in perms:
        chars.append(ch if mode & bit else "-")
    return "".join(chars)


def output_long(entries: list[Entry], icons=False, colors=True, human=True) -> None:
    for e in entries:
        st = e.stat
        mode_s = mode_to_string(st.st_mode)
        nlink = st.st_nlink
        user = pwd.getpwuid(st.st_uid).pw_name
        group = grp.getgrgid(st.st_gid).gr_name
        size = fsz(st.st_size) if human else str(st.st_size)
        mtime = datetime.datetime.fromtimestamp(st.st_mtime)
        tstr = mtime.strftime("%Y-%m-%d %H:%M")
        name = e.name
        if icons:
            name = f"{detect_icon(e.name, st.st_mode)} {name}"
        if colors:
            name = colorize(name, st.st_mode, e.link_target)
        gitmark = ""
        if e.git:
            gitmark = f" {e.git['raw']}"
        print(f"{mode_s} {nlink:2} {user:8} {group:8} {size:>6} {tstr} {name}{gitmark}")


def output_columns(entries: list[Entry], icons=False, colors=True, width=None) -> None:
    if width is None:
        env_cols = getenv("COLUMNS")
        if env_cols and env_cols.isdigit():
            width = int(env_cols)
        else:
            try:
                width = shutil.get_terminal_size().columns
            except Exception:
                width = 48
    width = max(20, width)
    cols = 2
    col_width = width // cols

    def real_len(s: str) -> int:

        return len(re.sub(r"\x1b\[[0-9;]*m", "", s))

    def truncate(text: str, max_len: int) -> str:
        if real_len(text) <= max_len:
            return text

        plain = re.sub(r"\x1b\[[0-9;]*m", "", text)
        return plain[: max_len - 1] + "…"

    rendered = []
    for e in entries:
        txt = e.name
        if icons:
            txt = f"{detect_icon(e.name, e.stat.st_mode)} {txt}"
        if colors:
            txt = colorize(txt, e.stat.st_mode, e.link_target)
        txt = truncate(txt, col_width - 1)
        rendered.append(txt)
    for i in range(0, len(rendered), cols):
        row = rendered[i : i + cols]
        padded = [(r + " " * (col_width - real_len(r))) for r in row]
        print("".join(padded))


def print_tree(base: str | Path, prefix: str = "", icons=False, colors=True) -> None:
    base_path = Path(base)
    try:
        entries = sorted(base_path.iterdir(), key=lambda e: e.name)
    except PermissionError:
        print(prefix + " [permission denied]")
        return
    for i, entry in enumerate(entries):
        is_last = i == len(entries) - 1
        connector = "└── " if is_last else "├── "
        try:
            st = entry.lstat()
        except FileNotFoundError:
            continue
        txt = entry.name
        if icons:
            txt = f"{detect_icon(entry.name, st.st_mode)} {txt}"
        if colors:
            txt = colorize(txt, st.st_mode)
        print(prefix + connector + txt)
        if stat.S_ISDIR(st.st_mode):
            new_prefix = prefix + ("    " if is_last else "│   ")
            print_tree(entry, new_prefix, icons, colors)


def list_recursive(base: str | Path, args: Namespace, depth=0) -> None:
    base_path = Path(base)
    if depth > 0:
        print(f"\n{base}:")
    try:
        entries_iter = list(base_path.iterdir())
    except PermissionError:
        print("Permission denied:", base)
        return
    entries_iter = sorted(entries_iter, key=lambda e: e.name)
    gitmap = get_git_status_for_dir(str(base_path)) if args.git else {}
    entries = []
    for entry in entries_iter:
        n = entry.name
        if not args.all and n.startswith("."):
            continue
        try:
            st = entry.lstat()
        except FileNotFoundError:
            continue
        link_t = None
        if stat.S_ISLNK(st.st_mode):
            try:
                link_t = entry.readlink()
            except OSError:
                link_t = None
        git = gitmap.get(n)
        entries.append(Entry(str(entry), n, st, link_t, git))
    print_entries(entries, args)
    for e in entries:
        if stat.S_ISDIR(e.stat.st_mode):
            list_recursive(e.path, args, depth + 1)


def print_entries(entries: list[Entry], args: Namespace) -> None:
    if args.json:
        out = [
            {
                "name": e.name,
                "size": e.stat.st_size,
                "mode": mode_to_string(e.stat.st_mode),
                "mtime": e.stat.st_mtime,
                "git": e.git,
                "type": "dir" if stat.S_ISDIR(e.stat.st_mode) else "link" if stat.S_ISLNK(e.stat.st_mode) else "file",
            }
            for e in entries
        ]
        print(json.dumps(out, indent=2))
        return
    if args.long:
        output_long(entries, icons=args.icons, colors=not args.no_color)
        return
    output_columns(entries, icons=args.icons, colors=not args.no_color)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("paths", nargs="*", default=["."], help="Files or directories")
    p.add_argument("-l", "--long", action="store_true")
    p.add_argument("-a", "--all", action="store_true")
    p.add_argument("-R", "--recursive", action="store_true")
    p.add_argument("--tree", action="store_true")
    p.add_argument("--icons", action="store_true")
    p.add_argument("--json", action="store_true")
    p.add_argument("--git", action="store_true")
    p.add_argument("--no-color", action="store_true")
    args = p.parse_args()
    for path_str in args.paths:
        path = Path(path_str)
        if len(args.paths) > 1:
            print(f"{path_str}:")
        if args.tree:
            print_tree(path, icons=args.icons, colors=not args.no_color)
            continue
        if args.recursive:
            list_recursive(path, args)
            continue
        if path.is_file() or path.is_symlink():
            try:
                st = path.lstat()
            except FileNotFoundError:
                continue
            git = None
            if args.git:
                gitmap = get_git_status_for_dir(str(path.parent))
                git = gitmap.get(path.name)
            e = Entry(str(path.parent), path.name, st, git=git)
            print_entries([e], args)
            continue
        try:
            entries_iter = list(path.iterdir())
        except PermissionError:
            print("Permission denied:", path_str)
            continue
        entries_iter = sorted(entries_iter, key=lambda e: e.name)
        gitmap = get_git_status_for_dir(str(path)) if args.git else {}
        entries = []
        for entry in entries_iter:
            n = entry.name
            if not args.all and n.startswith("."):
                continue
            try:
                st = entry.lstat()
            except FileNotFoundError:
                continue
            link_t = None
            if stat.S_ISLNK(st.st_mode):
                try:
                    link_t = entry.readlink()
                except OSError:
                    link_t = None
            entries.append(Entry(str(entry), n, st, link_t, gitmap.get(n)))
        print_entries(entries, args)


if __name__ == "__main__":
    raise SystemExit(main())
