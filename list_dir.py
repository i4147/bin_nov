#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a three-subcommand directory-listing toolkit for Termux — stems, dirs, and ls — offering colored and icon-prefixed listings, size/time columns, git-status annotations, a tree renderer, JSON output, sorting, and recursion.

## Goal
A richer ls replacement. stems prints file stems truncated at the first hyphen; dirs prints subdirectory names prefixed with a hyphen; ls lists contents with layout, color, icons, sizes, times, git status, tree mode, JSON mode, and recursion. All output is plain text over stdout with ANSI colors.

## Interface
CLI: argparse with prog "listpy", description "Unified directory and file listing toolkit.", RawDescriptionHelpFormatter, an epilog of examples, and required subparsers (dest "command").
- stems: positional directory (nargs="?", default "."), -s/--sep (default three spaces). Prints file stems truncated at the first hyphen, joined by sep with a trailing sep when any names were printed, and no final newline. Non-files are skipped. Returns 0; 2 when listing fails ("cannot list '{root}': ..." on stderr).
- dirs: positional directory (nargs="?", default "."). Prints "-{name}" for each direct subdirectory. Same error contract.
- ls: positional paths (nargs="*", default None, meaning ["."]) plus flags: -R/--recursive (recurse into subdirectories, files only), -t/--tree, -l/--long, -j/--json, -g/--git, -i/--icons, -a/--all (include dotfiles), -e/--exclude-cache, -S/--sort-by with choices (name, size, mtime, ctime) default name, -r/--reverse, -f/--files-first, -d/--dirs-first, -L/--layout with choices (name-first, size-first) default name-first, -c/--color with choices (auto, always, never) default auto, -T/--time-format default "%H:%M".
main(argv: Sequence[str] | None = None) -> int dispatches stems/dirs/ls (unknown command: print help, return 2).

Public API: build_parser() -> argparse.ArgumentParser; run_stems, run_dirs, run_ls(args: argparse.Namespace) -> int; dataclass LsOptions with fields recursive=False, sort_by="name", reverse=False, files_first=False, dirs_first=False, exclude_cache=False, all_=False, color=True, layout="name-first", long=False, json=False, git=False, icons=False, time_format="%H:%M"; class Entry(path: str, name: str, st: os.stat_result, link_target: str | None = None, git: str | None = None); helpers effective_size(e) -> int, colorize(text: str, st_mode: int, enabled: bool) -> str, visible_len(s: str) -> int, format_time(ts: float, fmt: str) -> str, icon_for(e) -> str, resolve_color(mode: str) -> bool, git_status_map(directory: Path) -> dict[str, str], list_entries(directory: Path, opts) -> list[Entry], sort_entries(entries, opts) -> list[Entry], render_flat/render_long/render_json(entries, opts) -> None, dispatch_render(entries, opts) -> None, render_tree(directory: Path, opts, prefix: str = "", is_root: bool = True) -> None, recursive_ls(root: Path, opts) -> None, rglob(root, pattern="*", skip_dirs=None) -> list[Path].

Constants: SKIP_DIRS frozenset {".mypy_cache", ".ruff_cache", ".git", "__pycache__"}; ICON_IMAGE_EXTS {png, jpg, jpeg, gif, webp}; ICON_CODE_EXTS {py, sh}; ICON_ARCHIVE_EXTS {zip, tar, gz, bz2, xz}; colors RESET (escape sequence 0m), C_DIR (bold blue 1;34), C_LINK (cyan 36), C_EXEC (bold green 1;32); ANSI_RE matching ANSI color escape sequences.

## Behavior & Invariants
Entry stats come from lstat (symlinks are never followed); symlink targets are captured with os.readlink when possible. Dotfiles are hidden unless -a; -e filters SKIP_DIRS basenames. Unreadable directories print "cannot open '{directory}': ..." on stderr and yield no entries.

git_status_map runs "git -C <dir> status --porcelain=v2 -z" with stderr suppressed, returning {} when git is missing or the call fails; it parses "1 "-prefixed records into {path: XY} using the second field and the last space-separated token.

Sorting: name (case-insensitive), size (st_size), mtime, or ctime; -r reverses; -f then stably sorts files before directories, -d directories before files. Tree rendering always sorts directories first by lowercase name.

Flat rendering: one line per entry, name column padded using ANSI-stripped widths, size column right-justified, then time (mtime, or ctime when sorting by ctime) formatted with -T, then " [XY]" when a git flag exists. Sizes come from effective_size: directories show the dh.gsz recursive tree size, files their st_size, both formatted by dh.fsz. Layout "size-first" places the size column before the name.

Long rendering: "mode nlink user group size time name[ -> target][ XY]" with stat.filemode mode strings, nlink right-justified in 2, user and group left-justified in 8 resolved via pwd/grp with numeric uid/gid fallback on lookup failure or platforms lacking those modules, size right-justified in 8 via fsz(st_size).

JSON rendering: an array of objects {name, size (st_size), mode (filemode string), mtime (float), git (null when absent), type ("dir"/"link"/"file")}, dumped with indent 2.

Icons (prefix "icon space" before the name, before coloring): folder U+1F4C1 for directories, link U+1F517 for symlinks, framed picture U+1F5BC for image extensions, snake U+1F40D for py/sh, package U+1F4E6 for archive extensions, page U+1F4C4 otherwise.

Colors: directories bold blue, symlinks cyan, user-executable files bold green; -c auto colors only when stdout is a tty; -c never/always force off/on. ANSI codes never affect column padding (visible_len strips them).

Tree: prints the root path, then box-drawing connectors — U+251C U+2500 U+2500 for non-last entries, U+2514 U+2500 U+2500 for the last — recursing into non-symlink directories with continuation prefixes of U+2502 plus spaces, or four spaces for last entries.

Recursive ls (-R): rglob collects every non-directory path under the root using a scandir walk matching fnmatch patterns against basenames, never following symlinks, and pruning the heavy-directory skip table (.git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle); -e additionally drops paths containing a SKIP_DIRS component and -a applies to basenames; results render through the normal pipeline as one sorted list.

run_ls: with multiple paths it prints "{path}:" headers separated by blank lines; a missing path prints "cannot access '{path}': No such file or directory" on stderr, sets exit code 2, and continues; an explicitly named file or symlink renders as a single entry; for directories -t takes precedence over -R, which takes precedence over the plain listing.

## Constraints
Required stdlib: argparse, dataclasses, datetime, fnmatch, grp, json, os, pathlib, pwd, re, stat, subprocess, sys, typing. Third-party exactly: dh (fsz(size: int) -> str human-readable two-decimal size; gsz(path: Path) -> int recursive byte size of a directory tree). Keep the lstat-based Entry pipeline, the sort-then-render split, the scandir rglob with its skip table, and ANSI-width-safe padding. Shebang "#!/data/data/com.termux/files/usr/bin/env python"; "from __future__ import annotations"; no third-party terminal libraries (plain print plus ANSI codes).
"""

from __future__ import annotations
import argparse
from dataclasses import dataclass
import datetime as dt
from fnmatch import fnmatchcase
import grp as _grp
import json as jsonlib
import os
from pathlib import Path
import pwd as _pwd
import re
import stat as statlib
import subprocess
import sys
from typing import TYPE_CHECKING, Sequence

from dh import fsz, gsz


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


SKIP_DIRS: frozenset[str] = frozenset({".mypy_cache", ".ruff_cache", ".git", "__pycache__"})
ICON_IMAGE_EXTS: frozenset[str] = frozenset({"png", "jpg", "jpeg", "gif", "webp"})
ICON_CODE_EXTS: frozenset[str] = frozenset({"py", "sh"})
ICON_ARCHIVE_EXTS: frozenset[str] = frozenset({"zip", "tar", "gz", "bz2", "xz"})
RESET: str = "\x1b[0m"
C_DIR: str = "\x1b[1;34m"
C_LINK: str = "\x1b[36m"
C_EXEC: str = "\x1b[1;32m"
ANSI_RE: re.Pattern[str] = re.compile(r"\x1b\[[0-9;]*m")


@dataclass(slots=True)
class LsOptions:
    recursive: bool = False
    sort_by: str = "name"
    reverse: bool = False
    files_first: bool = False
    dirs_first: bool = False
    exclude_cache: bool = False
    all_: bool = False
    color: bool = True
    layout: str = "name-first"
    long: bool = False
    json: bool = False
    git: bool = False
    icons: bool = False
    time_format: str = "%H:%M"


class Entry:
    __slots__ = ("git", "link_target", "name", "path", "st")

    def __init__(
        self, path: str, name: str, st: os.stat_result, link_target: str | None = None, git: str | None = None
    ) -> None:
        self.path = path
        self.name = name
        self.st = st
        self.link_target = link_target
        self.git = git


def effective_size(e: Entry) -> int:

    if statlib.S_ISDIR(e.st.st_mode):
        return gsz(Path(e.path))
    return e.st.st_size


def colorize(text: str, st_mode: int, enabled: bool) -> str:

    if not enabled:
        return text
    if statlib.S_ISDIR(st_mode):
        return f"{C_DIR}{text}{RESET}"
    if statlib.S_ISLNK(st_mode):
        return f"{C_LINK}{text}{RESET}"
    if st_mode & statlib.S_IXUSR:
        return f"{C_EXEC}{text}{RESET}"
    return text


def visible_len(s: str) -> int:
    return len(ANSI_RE.sub("", s))


def format_time(ts: float, fmt: str) -> str:

    return dt.datetime.fromtimestamp(ts).strftime(fmt)


def icon_for(e: Entry) -> str:

    m = e.st.st_mode
    if statlib.S_ISDIR(m):
        return "\U0001f4c1"
    if statlib.S_ISLNK(m):
        return "\U0001f517"
    name = e.name.lower()
    ext = name.rsplit(".", 1)[-1] if "." in name else ""
    if ext in ICON_IMAGE_EXTS:
        return "\U0001f5bc"
    if ext in ICON_CODE_EXTS:
        return "\U0001f40d"
    if ext in ICON_ARCHIVE_EXTS:
        return "\U0001f4e6"
    return "\U0001f4c4"


def resolve_color(mode: str) -> bool:

    if mode == "always":
        return True
    if mode == "never":
        return False
    return sys.stdout.isatty()


def git_status_map(directory: Path) -> dict[str, str]:

    try:
        proc = subprocess.run(
            ["git", "-C", str(directory), "status", "--porcelain=v2", "-z"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    except (FileNotFoundError, OSError):
        return {}
    result: dict[str, str] = {}
    for chunk in proc.stdout.split(b"\x00"):
        if not chunk.startswith(b"1 "):
            continue
        parts = chunk.split(b" ")
        if len(parts) < 8:
            continue
        xy = parts[1].decode("utf-8", errors="ignore")
        name = parts[-1].decode("utf-8", errors="ignore")
        result[name] = xy
    return result


def list_entries(directory: Path, opts: LsOptions) -> list[Entry]:

    try:
        raw = list(directory.iterdir())
    except (PermissionError, OSError) as exc:
        print(f"cannot open '{directory}': {exc}", file=sys.stderr)
        return []
    git_map = git_status_map(directory) if opts.git else {}
    entries: list[Entry] = []
    for p in raw:
        name = p.name
        if not opts.all_ and name.startswith("."):
            continue
        if opts.exclude_cache and name in SKIP_DIRS:
            continue
        try:
            st = p.lstat()
        except (FileNotFoundError, OSError):
            continue
        link_target: str | None = None
        if statlib.S_ISLNK(st.st_mode):
            try:
                link_target = os.readlink(p)
            except OSError:
                link_target = None
        entries.append(Entry(str(p), name, st, link_target, git_map.get(name)))
    return entries


def sort_entries(entries: list[Entry], opts: LsOptions) -> list[Entry]:

    keyfuncs = {
        "name": lambda e: e.name.lower(),
        "size": lambda e: e.st.st_size,
        "mtime": lambda e: e.st.st_mtime,
        "ctime": lambda e: e.st.st_ctime,
    }
    key = keyfuncs[opts.sort_by]
    result = sorted(entries, key=key, reverse=opts.reverse)
    if opts.files_first:
        result = sorted(result, key=lambda e: statlib.S_ISDIR(e.st.st_mode))
    elif opts.dirs_first:
        result = sorted(result, key=lambda e: not statlib.S_ISDIR(e.st.st_mode))
    return result


def render_flat(entries: list[Entry], opts: LsOptions) -> None:

    if not entries:
        return
    rows: list[tuple[str, str, str, str]] = []
    for e in entries:
        name = e.name
        if opts.icons:
            name = f"{icon_for(e)} {name}"
        colored = colorize(name, e.st.st_mode, opts.color)
        size_str = fsz(effective_size(e))
        ts = e.st.st_ctime if opts.sort_by == "ctime" else e.st.st_mtime
        time_str = format_time(ts, opts.time_format)
        git_str = f" [{e.git}]" if e.git else ""
        rows.append((colored, size_str, time_str, git_str))
    name_w = max(visible_len(r[0]) for r in rows)
    size_w = max(len(r[1]) for r in rows)
    for colored, size_str, time_str, git_str in rows:
        pad = " " * (name_w - visible_len(colored))
        if opts.layout == "size-first":
            print(f"{size_str.rjust(size_w)}  {colored}{pad}  {time_str}{git_str}")
        else:
            print(f"{colored}{pad}  {size_str.rjust(size_w)}  {time_str}{git_str}")


def render_long(entries: list[Entry], opts: LsOptions) -> None:

    pwd = None
    grp = None
    try:
        pwd = _pwd
        grp = _grp
    except ImportError:
        pass
    for e in entries:
        st = e.st
        mode = statlib.filemode(st.st_mode)
        nlink = st.st_nlink
        if pwd is not None:
            try:
                uname = pwd.getpwuid(st.st_uid).pw_name
            except (KeyError, OSError):
                uname = str(st.st_uid)
        else:
            uname = str(st.st_uid)
        if grp is not None:
            try:
                gname = grp.getgrgid(st.st_gid).gr_name
            except (KeyError, OSError):
                gname = str(st.st_gid)
        else:
            gname = str(st.st_gid)
        size_str = fsz(st.st_size)
        ts = st.st_ctime if opts.sort_by == "ctime" else st.st_mtime
        time_str = format_time(ts, opts.time_format)
        name = e.name
        if opts.icons:
            name = f"{icon_for(e)} {name}"
        name = colorize(name, st.st_mode, opts.color)
        if e.link_target:
            name += f" -> {e.link_target}"
        suffix = f" {e.git}" if e.git else ""
        print(f"{mode} {nlink:>2} {uname:<8} {gname:<8} {size_str:>8} {time_str} {name}{suffix}")


def render_json(entries: list[Entry], opts: LsOptions) -> None:

    out = []
    for e in entries:
        m = e.st.st_mode
        if statlib.S_ISDIR(m):
            kind = "dir"
        elif statlib.S_ISLNK(m):
            kind = "link"
        else:
            kind = "file"
        out.append({
            "name": e.name,
            "size": e.st.st_size,
            "mode": statlib.filemode(m),
            "mtime": e.st.st_mtime,
            "git": e.git,
            "type": kind,
        })
    print(jsonlib.dumps(out, indent=2))


def dispatch_render(entries: list[Entry], opts: LsOptions) -> None:
    if opts.json:
        render_json(entries, opts)
    elif opts.long:
        render_long(entries, opts)
    else:
        render_flat(entries, opts)


def render_tree(directory: Path, opts: LsOptions, prefix: str = "", is_root: bool = True) -> None:

    if is_root:
        print(f"{directory}")
    entries = list_entries(directory, opts)
    entries.sort(key=lambda e: (not statlib.S_ISDIR(e.st.st_mode), e.name.lower()))
    for i, e in enumerate(entries):
        last = i == len(entries) - 1
        connector = "\u2514\u2500\u2500 " if last else "\u251c\u2500\u2500 "
        name = e.name
        if opts.icons:
            name = f"{icon_for(e)} {name}"
        name = colorize(name, e.st.st_mode, opts.color)
        print(prefix + connector + name)
        if statlib.S_ISDIR(e.st.st_mode) and not statlib.S_ISLNK(e.st.st_mode):
            child_prefix = prefix + ("    " if last else "\u2502   ")
            render_tree(Path(e.path), opts, child_prefix, is_root=False)


def recursive_ls(root: Path, opts: LsOptions) -> None:

    all_entries: list[Entry] = []
    try:
        iterator = rglob(root, "*")
    except OSError:
        return
    for p in iterator:
        try:
            rel_parts = p.relative_to(root).parts
        except ValueError:
            continue
        if opts.exclude_cache and any(part in SKIP_DIRS for part in rel_parts):
            continue
        if not opts.all_ and p.name.startswith("."):
            continue
        try:
            st = p.lstat()
        except (FileNotFoundError, OSError):
            continue
        if statlib.S_ISDIR(st.st_mode):
            continue
        link: str | None = None
        if statlib.S_ISLNK(st.st_mode):
            try:
                link = os.readlink(p)
            except OSError:
                link = None
        all_entries.append(Entry(str(p), p.name, st, link))
    all_entries = sort_entries(all_entries, opts)
    dispatch_render(all_entries, opts)


def run_stems(args: argparse.Namespace) -> int:

    root = Path(args.directory)
    try:
        entries = list(root.glob("*"))
    except OSError as exc:
        print(f"cannot list '{root}': {exc}", file=sys.stderr)
        return 2
    names: list[str] = []
    for p in entries:
        try:
            if not p.is_file():
                continue
        except OSError:
            continue
        stem = p.stem
        idx = stem.find("-")
        if idx >= 0:
            stem = stem[:idx]
        names.append(stem)
    sys.stdout.write(args.sep.join(names))
    if names:
        sys.stdout.write(args.sep)
    return 0


def run_dirs(args: argparse.Namespace) -> int:

    root = Path(args.directory)
    try:
        entries = list(root.glob("*"))
    except OSError as exc:
        print(f"cannot list '{root}': {exc}", file=sys.stderr)
        return 2
    for p in entries:
        try:
            if p.is_dir():
                print(f"-{p.name}")
        except OSError:
            continue
    return 0


def run_ls(args: argparse.Namespace) -> int:

    opts = LsOptions(
        recursive=args.recursive,
        sort_by=args.sort_by,
        reverse=args.reverse,
        files_first=args.files_first,
        dirs_first=args.dirs_first,
        exclude_cache=args.exclude_cache,
        all_=args.all,
        color=resolve_color(args.color),
        layout=args.layout,
        long=args.long,
        json=args.json,
        git=args.git,
        icons=args.icons,
        time_format=args.time_format,
    )
    paths = [Path(p) for p in (args.paths or ["."])]
    multiple = len(paths) > 1
    exit_code = 0
    for i, path in enumerate(paths):
        if multiple:
            if i > 0:
                print()
            print(f"{path}:")
        if not path.exists() and not path.is_symlink():
            print(f"cannot access '{path}': No such file or directory", file=sys.stderr)
            exit_code = 2
            continue
        try:
            is_single_file = path.is_file() or path.is_symlink()
        except OSError:
            is_single_file = False
        if is_single_file:
            try:
                st = path.lstat()
            except (FileNotFoundError, OSError):
                continue
            link: str | None = None
            if statlib.S_ISLNK(st.st_mode):
                try:
                    link = os.readlink(path)
                except OSError:
                    link = None
            dispatch_render([Entry(str(path), path.name, st, link)], opts)
            continue
        if args.tree:
            render_tree(path, opts)
        elif opts.recursive:
            recursive_ls(path, opts)
        else:
            dispatch_render(sort_entries(list_entries(path, opts), opts), opts)
    return exit_code


def build_parser() -> argparse.ArgumentParser:

    parser = argparse.ArgumentParser(
        prog="listpy",
        description="Unified directory and file listing toolkit.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  listpy stems\n"
            "  listpy dirs /tmp\n"
            "  listpy ls -R --sort-by mtime --exclude-cache\n"
            "  listpy ls --long --all --git\n"
            "  listpy ls --tree --icons\n"
            "  listpy ls --json src/\n"
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True)
    p_stems = sub.add_parser("stems", help="Print file stems, truncated at the first '-'")
    p_stems.add_argument("directory", nargs="?", default=".")
    p_stems.add_argument("-s", "--sep", default="   ", help="Separator (default: 3 spaces)")
    p_dirs = sub.add_parser("dirs", help="Print directory names prefixed with '-'")
    p_dirs.add_argument("directory", nargs="?", default=".")
    p_ls = sub.add_parser("ls", help="List directory contents")
    p_ls.add_argument("paths", nargs="*", default=None)
    p_ls.add_argument("-R", "--recursive", action="store_true", help="Recurse into subdirectories (files only)")
    p_ls.add_argument("-t", "--tree", action="store_true", help="Print a tree")
    p_ls.add_argument("-l", "--long", action="store_true", help="Long listing")
    p_ls.add_argument("-j", "--json", action="store_true", help="JSON output")
    p_ls.add_argument("-g", "--git", action="store_true", help="Annotate entries with git status flags")
    p_ls.add_argument("-i", "--icons", action="store_true", help="Prefix icons")
    p_ls.add_argument("-a", "--all", action="store_true", help="Include dotfiles")
    p_ls.add_argument(
        "-e", "--exclude-cache", action="store_true", help="Skip .git/__pycache__/.mypy_cache/.ruff_cache"
    )
    p_ls.add_argument("-S", "--sort-by", choices=("name", "size", "mtime", "ctime"), default="name")
    p_ls.add_argument("-r", "--reverse", action="store_true")
    p_ls.add_argument("-f", "--files-first", action="store_true")
    p_ls.add_argument("-d", "--dirs-first", action="store_true")
    p_ls.add_argument("-L", "--layout", choices=("name-first", "size-first"), default="name-first")
    p_ls.add_argument("-c", "--color", choices=("auto", "always", "never"), default="auto")
    p_ls.add_argument("-T", "--time-format", default="%H:%M")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "stems":
        return run_stems(args)
    if args.command == "dirs":
        return run_dirs(args)
    if args.command == "ls":
        return run_ls(args)
    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
