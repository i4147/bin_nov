#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a unified watchdog-based file/folder watcher for Termux that prints batched change events, optionally copies changed files to a destination tree, and can exit when a trigger string appears in a watched file's tail.

## Goal
One CLI that merges several old watchers: print-only event watching of files or directories, extension-filtered copying of changed files (e.g. archives dropped into the Termux tmp dir), delete-sync with the destination, and pattern-triggered termination (e.g. wait for a log to reach "boostraped 100%" or "100% (done)"). Returns an int exit status from `main()`; entry is `if __name__ == "__main__": raise SystemExit(main())`.

## Interface
Module constant `_RGLIB_SKIP_DIRS`: the standard heavy-dir skip set (.git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle).

Functions:
- `rglob(root, pattern="*", skip_dirs=None)` — pathlib.rglob replacement built on os.scandir. Recursively collects every entry whose name matches the fnmatch pattern, skipping symlinks (never followed) and directories named in skip_dirs (default `_RGLIB_SKIP_DIRS`). Patterns containing a slash are delegated to root.rglob(pattern). Unscannable dirs are silently ignored. Returns a list of Paths (dirs matching the pattern are included too).
- `tail_file(fname, n: int = 10) -> list[str]` — returns the last n lines of the file; on OSError prints "Error reading file: ..." to stderr and returns an empty list.
- `parse_exts(spec: str | None) -> tuple[str, ...] | None` — splits on commas, strips, lowercases, drops empties; None/empty yields None; each token gets a leading dot if missing.
- `path_matches_ext(path: Path, exts: tuple[str, ...] | None) -> bool` — None exts matches everything; else case-insensitive endswith on the file name.
- `human_size(n: int) -> str` — "123B" below 1024, then one decimal with units K, M, G, T, P (dividing by 1024; P is the final fallback).
- `build_parser() -> argparse.ArgumentParser` — CLI below; description "Unified recursive file/folder watcher.", RawDescriptionHelpFormatter, epilog is the module docstring.
- `do_initial_copy(targets: list[Path], allowed, excluded, dest_dir: Path) -> None` — for each target: a file target uses itself with parent as base; a dir target uses rglob files with the dir as base. Skips files failing the allow/exclude checks, copies with shutil.copy2 into dest/rel (mkdir parents), prints "[initial] copied src -> dst"; OSError prints "[initial-copy-error]" to stderr.
- `class ChangeHandler(FileSystemEventHandler)` with keyword-only constructor args `root, *, display_root, single_file=False, copy_enabled=False, dest_dir=None, allowed_exts=None, excluded_exts=None, interval=1.0, pattern=None, tail_n=10, stop_event=None` (stop_event defaults to a fresh threading.Event). Methods: `_rel(p)` (path relative to display_root as posix, falling back to the file name), `_should_process(src_path)` (single-file mode only accepts the root file itself; directories never processed; allow/exclude filters), `_safe_copy(src, rel)` (copy2 into dest_dir/rel with parent mkdir; OSError recorded in an internal error list with traceback), `_pattern_found(path)` (pattern is a substring of the joined tail_file(path, tail_n)), `_queue(src_path, reason)` (filter then add to a pending dict keyed by path — later events for the same path overwrite earlier reasons — and flush immediately when interval has elapsed), `flush()` (see Behavior), plus watchdog callbacks `on_created`/`on_modified`/`on_deleted`/`on_moved` for non-directory events queuing reasons "create", "change", "delete", and for moves both "moved-out" (src_path) and "moved-in" (dest_path).
- `main(argv: list[str] | None = None) -> int`.

CLI contract:
- positional `paths`, nargs="*" (default: current working directory).
- `-c/--copy` store_true: copy changed/created files to destination.
- `-d/--dest`: destination folder, default "~/tmp/tgz" when copying without -d.
- `-e/--extensions`: comma-separated allowlist (e.g. "svg,png" or ".tar.gz,.whl").
- `-x/--exclude`: comma-separated exclusion list.
- `-i/--interval` float, default 1.0: batch/flush interval in seconds (clamped to at least 0.1).
- `-p/--pattern`: exit when this string appears in the tail of a changed file.
- `-n/--tail` int, default 10: tail line count checked for --pattern.
- `--no-recursive` store_true: watch only top level.
- `--initial-copy` store_true: copy matching pre-existing files at startup (only when copy enabled).

## Behavior and Invariants
- Startup: every path is expanduser'd; a nonexistent path prints an error to stderr and returns exit code 2. Paths are resolved. Print a header listing each target as [file] or [dir], copy destination or "Copy disabled (print only).", sorted allowed/excluded extension tuples when set, exit pattern (with tail line count), flush interval, and a Ctrl+C hint.
- A file target is watched via its parent directory with single_file=True (only that exact path is processed, non-recursive); a directory is watched recursively unless --no-recursive. All targets share one Observer and one stop_event.
- Event batching: events accumulate in the pending dict; the main loop sleeps interval seconds then calls flush on every handler, so output is batched. flush() also fires opportunistically from _queue when the interval has elapsed.
- flush(): for each pending path, if it exists and is a file print "-  /rel | reason | size" (size via human_size, "?" on stat failure), then perform copy (if enabled) and pattern check. If the file no longer exists print "-  /rel | reason | deleted" and, when copying is enabled, unlink the stale copy in the destination (printing a removal line; errors recorded). If the pattern is found in the tail, print a success banner and set stop_event. Directory events and events for directories are skipped. Any per-path exception is recorded, never fatal. After processing, the pending dict is cleared, errors are printed in an "[errors]" block followed by a 40-dash separator and cleared, and the last-flush timestamp is refreshed even when nothing was pending.
- Copies mirror the relative directory structure under the destination; delete events mirror deletions. Pattern detection reads only the last tail_n lines of the current file content.
- Shutdown: on stop_event or KeyboardInterrupt print "Stopping...", flush each handler once (exceptions suppressed), stop and join the Observer, print "Watcher stopped.", return 0.

## Constraints
- Stdlib: argparse, contextlib, fnmatch (fnmatchcase), os, pathlib, shutil, sys, threading, time, traceback.
- Third-party: watchdog — use FileSystemEventHandler subclass with on_created/on_modified/on_deleted/on_moved receiving events with is_directory, src_path, dest_path attributes; and watchdog.observers.Observer with schedule(handler, path, recursive=...), start/stop/join (import Observer inside main). No other third parties.
- Style: shebang `#!/data/data/com.termux/files/usr/bin/env python`; `from __future__ import annotations` present; module docstring documents the merged watcher lineage and usage examples (used as epilog).
"""

from __future__ import annotations
import argparse
import contextlib
from fnmatch import fnmatchcase
import os
from pathlib import Path
import shutil
import sys
import threading
import time
import traceback

from watchdog.events import FileSystemEventHandler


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


def tail_file(fname, n: int = 10) -> list[str]:
    try:
        with open(fname) as f:
            lines = f.readlines()
    except OSError as e:
        print(f"Error reading file: {e}", file=sys.stderr)
        return []
    return lines[-n:] if lines else []


def parse_exts(spec: str | None) -> tuple[str, ...] | None:
    if not spec:
        return None
    parts = [p.strip().lower() for p in spec.split(",") if p.strip()]
    if not parts:
        return None
    return tuple(p if p.startswith(".") else "." + p for p in parts)


def path_matches_ext(path: Path, exts: tuple[str, ...] | None) -> bool:
    if exts is None:
        return True
    name = path.name.lower()
    return any(name.endswith(ext) for ext in exts)


def human_size(n: int) -> str:
    if n < 1024:
        return f"{n}B"
    for unit in ("K", "M", "G", "T"):
        n /= 1024.0
        if n < 1024:
            return f"{n:.1f}{unit}"
    return f"{n:.1f}P"


class ChangeHandler(FileSystemEventHandler):
    def __init__(
        self,
        root: Path,
        *,
        display_root: Path,
        single_file: bool = False,
        copy_enabled: bool = False,
        dest_dir: Path | None = None,
        allowed_exts: tuple[str, ...] | None = None,
        excluded_exts: tuple[str, ...] | None = None,
        interval: float = 1.0,
        pattern: str | None = None,
        tail_n: int = 10,
        stop_event: threading.Event | None = None,
    ) -> None:
        super().__init__()
        self.root = root
        self.display_root = display_root
        self.single_file = single_file
        self.copy_enabled = copy_enabled
        self.dest_dir = dest_dir
        self.allowed_exts = allowed_exts
        self.excluded_exts = excluded_exts
        self.interval = interval
        self.pattern = pattern
        self.tail_n = tail_n
        self.stop_event = stop_event or threading.Event()

        self._pending: dict[Path, str] = {}
        self._last_flush = time.time()
        self._errors: list[str] = []

    def _rel(self, p: Path) -> str:
        try:
            return p.relative_to(self.display_root).as_posix()
        except ValueError:
            return p.name

    def _should_process(self, src_path: Path) -> bool:
        if self.single_file and src_path != self.root:
            return False
        if src_path.exists() and src_path.is_dir():
            return False
        if self.allowed_exts is not None and not path_matches_ext(src_path, self.allowed_exts):
            return False
        if self.excluded_exts is not None and path_matches_ext(src_path, self.excluded_exts):
            return False
        return True

    def _safe_copy(self, src: Path, rel: str) -> None:
        try:
            dst = self.dest_dir / rel  # type: ignore[operator]
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
        except OSError as e:
            self._errors.append(f"[copy-error] {src} -> {self.dest_dir / rel}\n{e}\n{traceback.format_exc()}")

    def _pattern_found(self, path: Path) -> bool:
        if not self.pattern:
            return False
        return self.pattern in "".join(tail_file(path, self.tail_n))

    def _queue(self, src_path: Path, reason: str) -> None:
        if not self._should_process(src_path):
            return
        self._pending[src_path] = reason
        if time.time() - self._last_flush >= self.interval:
            self.flush()

    def flush(self) -> None:
        if not self._pending:
            self._last_flush = time.time()
            return

        for src_path, reason in list(self._pending.items()):
            try:
                rel = self._rel(src_path)
                if src_path.exists() and src_path.is_file():
                    try:
                        size_str = human_size(src_path.stat().st_size)
                    except OSError:
                        size_str = "?"
                    print(f"-  /{rel} | {reason} | {size_str}")

                    if self.copy_enabled and self.dest_dir is not None:
                        self._safe_copy(src_path, rel)

                    if self.pattern and self._pattern_found(src_path):
                        print(f"\n✓ Pattern {self.pattern!r} detected! Exiting...\n")
                        self.stop_event.set()

                elif not src_path.exists():
                    print(f"-  /{rel} | {reason} | deleted")
                    if self.copy_enabled and self.dest_dir is not None:
                        dst_file = self.dest_dir / rel
                        if dst_file.exists():
                            try:
                                dst_file.unlink()
                                print(f"  → removed from destination: /{rel}")
                            except OSError as e:
                                self._errors.append(f"[delete-error] {dst_file}\n{e}")

            except Exception as e:  # noqa: BLE001 - we want to keep going
                self._errors.append(f"[processing-error] {src_path}\n{e}")

        self._pending.clear()
        self._last_flush = time.time()

        if self._errors:
            print("\n[errors]")
            for msg in self._errors:
                print(msg)
            print("-" * 40)
            self._errors.clear()

    def on_created(self, event) -> None:
        if not event.is_directory:
            self._queue(Path(event.src_path), "create")

    def on_modified(self, event) -> None:
        if not event.is_directory:
            self._queue(Path(event.src_path), "change")

    def on_deleted(self, event) -> None:
        if not event.is_directory:
            self._queue(Path(event.src_path), "delete")

    def on_moved(self, event) -> None:
        if not event.is_directory:
            self._queue(Path(event.src_path), "moved-out")
            self._queue(Path(event.dest_path), "moved-in")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Unified recursive file/folder watcher.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    p.add_argument("paths", nargs="*", help="Files or folders to watch (default: current working directory).")
    p.add_argument("-c", "--copy", action="store_true", help="Copy changed/created files to the destination folder.")
    p.add_argument("-d", "--dest", default=None, help="Destination folder for copies (default: ~/tmp/tgz).")
    p.add_argument(
        "-e",
        "--extensions",
        default=None,
        help=(
            "Comma-separated allowlist of file extensions "
            "(e.g. 'svg,png' or '.tar.gz,.whl'). If omitted, all types match."
        ),
    )
    p.add_argument("-x", "--exclude", default=None, help="Comma-separated list of file extensions to exclude.")
    p.add_argument("-i", "--interval", type=float, default=1.0, help="Batch/flush interval in seconds (default: 1.0).")
    p.add_argument("-p", "--pattern", default=None, help="Exit when this string appears in the tail of a changed file.")
    p.add_argument(
        "-n", "--tail", type=int, default=10, help="Number of tail lines checked for --pattern (default: 10)."
    )
    p.add_argument(
        "--no-recursive", action="store_true", help="Watch only the top-level of each folder (no subdirectories)."
    )
    p.add_argument(
        "--initial-copy",
        action="store_true",
        help="Copy matching files that already exist at startup (wtmp.py behaviour).",
    )
    return p


def do_initial_copy(
    targets: list[Path], allowed: tuple[str, ...] | None, excluded: tuple[str, ...] | None, dest_dir: Path
) -> None:
    for t in targets:
        if t.is_file():
            paths = [t]
            base = t.parent
        else:
            paths = [p for p in rglob(t, "*") if p.is_file()]
            base = t
        for path in paths:
            if not path_matches_ext(path, allowed):
                continue
            if excluded is not None and path_matches_ext(path, excluded):
                continue
            try:
                rel = path.relative_to(base)
            except ValueError:
                rel = Path(path.name)
            dst = dest_dir / rel
            try:
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, dst)
                print(f"[initial] copied {path} -> {dst}")
            except OSError as e:
                print(f"[initial-copy-error] {path}: {e}", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    from watchdog.observers import Observer

    args = build_parser().parse_args(argv)

    raw_paths = args.paths or [str(Path.cwd())]
    targets: list[Path] = []
    for raw in raw_paths:
        p = Path(raw).expanduser()
        if not p.exists():
            print(f"Error: path does not exist: {p}", file=sys.stderr)
            return 2
        targets.append(p.resolve())

    allowed = parse_exts(args.extensions)
    excluded = parse_exts(args.exclude)
    interval = max(0.1, float(args.interval))

    dest_dir: Path | None = None
    if args.copy:
        dest_dir = Path(args.dest).expanduser().resolve() if args.dest else (Path.home() / "tmp" / "tgz")
        dest_dir.mkdir(parents=True, exist_ok=True)

    print(f"Watching ({'non-' if args.no_recursive else ''}recursive):")
    for t in targets:
        kind = "file" if t.is_file() else "dir"
        print(f"  [{kind}] {t}")
    if args.copy:
        print(f"Copy destination: {dest_dir}")
    else:
        print("Copy disabled (print only).")
    if allowed is not None:
        print(f"Allowed extensions: {sorted(allowed)}")
    if excluded is not None:
        print(f"Excluded extensions: {sorted(excluded)}")
    if args.pattern:
        print(f"Exit pattern: {args.pattern!r} (checked in last {args.tail} lines)")
    print(f"Flush interval: {interval}s")
    print("(Press Ctrl+C to exit)\n")

    if args.initial_copy and args.copy and dest_dir is not None:
        do_initial_copy(targets, allowed, excluded, dest_dir)

    stop_event = threading.Event()
    observer = Observer()
    handlers: list[ChangeHandler] = []

    for t in targets:
        single_file = t.is_file()
        if single_file:
            watch_dir = t.parent
            display_root = t
            recursive = False
        else:
            watch_dir = t
            display_root = t
            recursive = not args.no_recursive

        handler = ChangeHandler(
            root=t,
            display_root=display_root,
            single_file=single_file,
            copy_enabled=args.copy,
            dest_dir=dest_dir,
            allowed_exts=allowed,
            excluded_exts=excluded,
            interval=interval,
            pattern=args.pattern,
            tail_n=args.tail,
            stop_event=stop_event,
        )
        observer.schedule(handler, str(watch_dir), recursive=recursive)
        handlers.append(handler)

    observer.start()
    try:
        while not stop_event.is_set():
            time.sleep(interval)
            for h in handlers:
                h.flush()
    except KeyboardInterrupt:
        print("\nStopping...")
    finally:
        for h in handlers:
            with contextlib.suppress(Exception):
                h.flush()
        observer.stop()
        observer.join()
        print("Watcher stopped.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
