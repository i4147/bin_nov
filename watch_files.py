#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a stdlib-only Termux CLI tool that polls files/directories for changes, reporting created/modified/deleted events with optional copying, tailing, stop-patterns, and command hooks, plus a log-follow "tail" mode.

## Goal
A zero-dependency (pure stdlib) polling watcher for Termux/Android. It replaces several older scripts: a watchfiles one-liner, mtime-polling tailers, a watchdog-based copy tool, and a Tor-log follower that exits when the bootstrap completes. Two subcommands: "watch" (file or directory) and "tail" (log file until a pattern appears). Deliberately uses polling (mtime snapshots) instead of inotify/watchdog so no third-party packages are needed.

## Interface
Module-level constants (part of the contract):
- ARCHIVE_SUFFIXES: tuple of archive suffix strings (".tar.gz", ".whl", ".tar.xz", ".zip", ".tar.bz2", ".tgz", ".txz", ".tbz2").
- DEFAULT_UNTIL: tuple of default stop patterns: "bootstrapped 100%", "boostraped 100%" (the original typo is intentionally preserved alongside the correct spelling), "100% (done)".

Functions:
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: recursive fnmatch match under root via os.scandir; skips symlinks (never follows them) and skip_dirs (defaults to a module-private set of heavy dirs: .git, .hg, .svn, __pycache__, various caches, venvs, node_modules, site-packages, dist, build, target, IDE dirs, .gradle); patterns containing a slash delegate to Path.rglob; unreadable dirs yield nothing (OSError swallowed).
- parse_extensions(spec: str | None) -> frozenset[str] | None: parse "py,.txt" into frozenset({'.py', '.txt'}); None/empty returns None (meaning "all"); entries normalized with a leading dot and lowercased; blank entries dropped.
- suffixes_of(path: Path) -> tuple[str, ...]: every dotted suffix of the lowercased filename, longest first, e.g. ("data.tar.gz", ...) gives ".tar.gz", ".gz"; a name like ".tar.gz" yields ".tar.gz", ".gz" too (leading dot counts as a split point).
- matches(path: Path, allow: frozenset[str] | None, deny: frozenset[str] | None) -> bool: deny wins: if any suffix is in deny return False; otherwise True when allow is None or any suffix is in allow.
- snapshot(root: Path, recursive: bool) -> dict[Path, float]: map of file path to st_mtime; recursive uses rglob(root, "*"), non-recursive uses root.iterdir(); OSError per-entry is skipped.
- safe_copy(src: Path, dest_root: Path, root: Path, preserve: bool) -> Path | None: destination is dest_root/src.relative_to(root) when preserve and root is a parent of src, else dest_root/src.name; creates parent dirs, copies with shutil.copy2; on OSError prints "copy failed for {src}: {exc}" to stderr and returns None.
- tail_lines(path: Path, count: int) -> list[str]: last count lines of the file read as UTF-8 with errors replaced; unreadable file returns empty list.
- until_hit(lines: Sequence[str], patterns: Sequence[str]) -> bool: True if any pattern (case-insensitive substring) appears in the newline-joined lines.
- cmd_watch(args: argparse.Namespace) -> int, watch_single_file(args: argparse.Namespace) -> int, cmd_tail(args: argparse.Namespace) -> int, run_command(template: str, changed: Path) -> None, build_parser() -> argparse.ArgumentParser, main(argv: Sequence[str] | None = None) -> int.

CLI (prog default, argparse; subparsers dest "command", required):
- watch: positional target (nargs="?", type=Path, default Path.cwd()). Flags: -i/--interval float 1.0 (poll seconds); -n/--no-recursive store_false into dest "recursive" (default True); -c/--copy-to Path default None; -p/--preserve store_true; -s/--scan-first store_true; -e/--extensions default None (allowlist, comma separated, e.g. py,txt); -x/--exclude-extensions default None (denylist, e.g. pyc,log); -t/--tail int 0 metavar N; -u/--until append, default [], metavar TEXT; -r/--run default None, metavar CMD, where "{}" in CMD is replaced by the changed path; -o/--once store_true. Handler cmd_watch.
- tail: positional file (nargs="?", type=Path, default Path("~/.tor/tor.log").expanduser()); -i/--interval float 0.5; -U/--until append, default [], metavar TEXT. Handler cmd_tail.
- main parses argv (or sys.argv) and returns int(handler(args)). Exit behavior: entry raises SystemExit(main()).

## Behavior and Invariants
- watch on a regular file delegates to single-file mode; on a path that is neither file nor directory prints "Error: not a file or directory: {root}" to stderr and returns exit code 1.
- Directory mode: prints "Watching {root} ({n} file(s)); Ctrl+C to stop." after the initial snapshot. If copy-to is set with scan-first, copies every existing matching file (sorted order) before looping. With --once, returns 0 right after that startup scan (or immediately if not scanning first).
- Poll loop: sleep interval seconds, take a new snapshot, then in sorted order report deletions ("[DELETED] {rel-or-abs path}") for files present before but gone now; for files new ("CREATED") or with a strictly greater mtime ("MODIFIED"): print the event, and if copy-to is set and the file matches the extension filters, copy it and print "copied -> {dest}"; if tail N > 0 print those last N lines prefixed with spaces; if until patterns are set, check them against the last (tail N or 10) lines and on a hit print "Stop pattern seen; exiting." and return 0; if run template is set, execute it. Deleted and changed paths are printed relative to root when root is a parent, otherwise absolute. Loop state is replaced by the new snapshot each iteration (a file changed twice within one interval reports once).
- Ctrl+C in any watch loop prints a blank line then "Watcher stopped." and returns 0 (never a traceback).
- Single-file mode: prints "Watching {path}; Ctrl+C to stop.", then the current last (tail N or 10) lines, records the total line count, and after each interval prints only newly appended lines; when a stop pattern appears in the newly appended lines it prints "Stop pattern seen; exiting." and returns 0. Stop patterns default to DEFAULT_UNTIL when --until was never given.
- tail subcommand: reuses single-file mode with target set to the file argument, until defaulting to DEFAULT_UNTIL, tail fixed at 5 lines, once disabled; interval default 0.5 s.
- run_command: runs the template through the shell with "{}" replaced by the changed path (string replace, not format), check=False; return code and output are ignored.
- Extension matching uses suffixes_of, so compound suffixes like .tar.gz can be allowed/denied specifically.
- Edge cases: empty directory -> snapshot empty, loop reports nothing; unreadable files/dirs are silently skipped by snapshot; tail of an unreadable file yields no lines; interval accepts floats.

## Constraints
- Shebang: #!/data/data/com.termux/files/usr/bin/env python. Include from __future__ import annotations.
- Stdlib only: argparse, collections.abc, fnmatch, os, pathlib, shutil, subprocess, sys, time, typing. No third-party imports (polling exists precisely to avoid watchfiles/watchdog).
- Keep the scandir-based rglob with its skip table and symlink exclusion rather than walking everything; keep per-path stat snapshot dict as the change-detection state; event scan per poll is O(files) sorted diff.
- Keep the historical "boostraped 100%" typo in DEFAULT_UNTIL.
"""

from __future__ import annotations
import argparse
from collections.abc import Sequence
from fnmatch import fnmatchcase
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from typing import TYPE_CHECKING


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


ARCHIVE_SUFFIXES: tuple[str, ...] = (".tar.gz", ".whl", ".tar.xz", ".zip", ".tar.bz2", ".tgz", ".txz", ".tbz2")
DEFAULT_UNTIL: tuple[str, ...] = ("bootstrapped 100%", "boostraped 100%", "100% (done)")


def parse_extensions(spec: str | None) -> frozenset[str] | None:
    """Parse ``"py,.txt"`` into ``{'.py', '.txt'}`` (None = all)."""
    if not spec:
        return None
    return frozenset((p if p.startswith(".") else "." + p).lower() for p in spec.split(",") if p.strip())


def suffixes_of(path: Path) -> tuple[str, ...]:
    """All dotted suffix candidates, longest first (``.tar.gz``, ``.gz``)."""
    name: str = path.name.lower()
    return tuple(name[i:] for i, ch in enumerate(name) if ch == ".")


def matches(path: Path, allow: frozenset[str] | None, deny: frozenset[str] | None) -> bool:
    """Extension filter used for copy decisions."""
    suffixes: tuple[str, ...] = suffixes_of(path)
    if deny and any(s in deny for s in suffixes):
        return False
    return allow is None or any(s in allow for s in suffixes)


def snapshot(root: Path, recursive: bool) -> dict[Path, float]:
    """Map every file under *root* to its mtime."""

    state: dict[Path, float] = {}
    candidates = rglob(root, "*") if recursive else root.iterdir()
    for path in candidates:
        try:
            if path.is_file():
                state[path] = path.stat().st_mtime
        except OSError:
            continue
    return state


def safe_copy(src: Path, dest_root: Path, root: Path, preserve: bool) -> Path | None:
    """Copy *src* into *dest_root*, optionally preserving relative dirs."""

    dest: Path = dest_root / (src.relative_to(root) if preserve and root in src.parents else Path(src.name))
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
        return dest
    except OSError as exc:
        print(f"copy failed for {src}: {exc}", file=sys.stderr)
        return None


def tail_lines(path: Path, count: int) -> list[str]:
    """Return the last *count* lines of a text file."""
    try:
        return path.read_text(encoding="utf-8", errors="replace").splitlines()[-count:]
    except OSError:
        return []


def until_hit(lines: Sequence[str], patterns: Sequence[str]) -> bool:
    """True if any --until pattern appears in *lines*."""
    joined: str = "\n".join(lines).lower()
    return any(pattern.lower() in joined for pattern in patterns)


def cmd_watch(args: argparse.Namespace) -> int:
    """Watch a directory (or single file) and report/copy changes."""

    root: Path = args.target
    if root.is_file():
        return watch_single_file(args)
    if not root.is_dir():
        print(f"Error: not a file or directory: {root}", file=sys.stderr)
        return 1
    allow: frozenset[str] | None = parse_extensions(args.extensions)
    deny: frozenset[str] | None = parse_extensions(args.exclude_extensions)
    state: dict[Path, float] = snapshot(root, args.recursive)
    print(f"Watching {root} ({len(state)} file(s)); Ctrl+C to stop.")
    if args.scan_first and args.copy_to is not None:
        for path in sorted(state):
            if matches(path, allow, deny):
                safe_copy(path, args.copy_to, root, args.preserve)
    if args.once:
        return 0
    try:
        while True:
            time.sleep(args.interval)
            current: dict[Path, float] = snapshot(root, args.recursive)
            for path in sorted(set(state) - set(current)):
                print(f"[DELETED]  {path.relative_to(root) if root in path.parents else path}")
            for path in sorted(current):
                old: float | None = state.get(path)
                if old is not None and current[path] <= old:
                    continue
                event: str = "CREATED" if old is None else "MODIFIED"
                print(f"[{event}] {path.relative_to(root) if root in path.parents else path}")
                if args.copy_to is not None and matches(path, allow, deny):
                    dest: Path | None = safe_copy(path, args.copy_to, root, args.preserve)
                    if dest is not None:
                        print(f"           copied -> {dest}")
                if args.tail:
                    for line in tail_lines(path, args.tail):
                        print(f"           {line}")
                if args.until and until_hit(tail_lines(path, args.tail or 10), args.until):
                    print("Stop pattern seen; exiting.")
                    return 0
                if args.run:
                    run_command(args.run, path)
            state = current
    except KeyboardInterrupt:
        print("\nWatcher stopped.")
    return 0


def watch_single_file(args: argparse.Namespace) -> int:
    """Watch one file's mtime, printing its tail on each change."""

    path: Path = args.target
    print(f"Watching {path}; Ctrl+C to stop.")
    patterns: Sequence[str] = args.until or DEFAULT_UNTIL
    shown: list[str] = tail_lines(path, args.tail or 10)
    for line in shown:
        print(line)
    last_seen: int = len(tail_lines(path, 1_000_000))
    if args.once:
        return 0
    try:
        while True:
            time.sleep(args.interval)
            all_lines: list[str] = tail_lines(path, 1_000_000)
            new: list[str] = all_lines[last_seen:]
            if new:
                for line in new:
                    print(line)
                last_seen = len(all_lines)
                if until_hit(new, patterns):
                    print("Stop pattern seen; exiting.")
                    return 0
    except KeyboardInterrupt:
        print("\nWatcher stopped.")
    return 0


def cmd_tail(args: argparse.Namespace) -> int:
    """Follow a log file until a pattern appears (fwatcher behaviour)."""
    args.target = args.file
    args.until = args.until or list(DEFAULT_UNTIL)
    args.tail = 5
    args.once = False
    return watch_single_file(args)


def run_command(template: str, changed: Path) -> None:
    """Run a shell command template where ``{}`` is the changed path."""

    subprocess.run(template.replace("{}", str(changed)), shell=True, check=False)


def build_parser() -> argparse.ArgumentParser:
    """Create the command-line parser."""

    parser = argparse.ArgumentParser(description="Polling file/directory watcher (stdlib only).")
    sub = parser.add_subparsers(dest="command", required=True)
    wa = sub.add_parser("watch", help="Watch a file or directory for changes")
    wa.add_argument("target", nargs="?", type=Path, default=Path.cwd())
    wa.add_argument("-i", "--interval", type=float, default=1.0, help="Poll seconds (default: 1.0)")
    wa.add_argument("-n", "--no-recursive", dest="recursive", action="store_false", help="Top level only")
    wa.add_argument("-c", "--copy-to", type=Path, default=None, help="Copy changed files here")
    wa.add_argument("-p", "--preserve", action="store_true", help="Preserve relative dirs when copying")
    wa.add_argument("-s", "--scan-first", action="store_true", help="Copy existing matches at startup")
    wa.add_argument("-e", "--extensions", default=None, help="Allowlist, e.g. py,txt (copy only)")
    wa.add_argument("-x", "--exclude-extensions", default=None, help="Denylist, e.g. pyc,log")
    wa.add_argument("-t", "--tail", type=int, default=0, metavar="N", help="Print last N lines of changed files")
    wa.add_argument("-u", "--until", action="append", default=[], metavar="TEXT", help="Exit when seen in tail")
    wa.add_argument("-r", "--run", default=None, metavar="CMD", help="Run CMD on change ({} = path)")
    wa.add_argument("-o", "--once", action="store_true", help="Single scan (with --scan-first) then exit")
    wa.set_defaults(handler=cmd_watch, recursive=True)
    ta = sub.add_parser("tail", help="Follow a log until a pattern appears")
    ta.add_argument("file", nargs="?", type=Path, default=Path("~/.tor/tor.log").expanduser())
    ta.add_argument("-i", "--interval", type=float, default=0.5)
    ta.add_argument("-U", "--until", action="append", default=[], metavar="TEXT")
    ta.set_defaults(handler=cmd_tail)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point."""

    args: argparse.Namespace = build_parser().parse_args(argv)
    return int(args.handler(args))


if __name__ == "__main__":
    raise SystemExit(main())
