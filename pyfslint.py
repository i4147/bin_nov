#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a filesystem lint CLI for Termux ("fslint") that runs eleven independent checks over given directories — duplicate files, name lint, non-UTF-8 names, bad symlinks, empty dirs, bad UID/GID ownership, non-stripped binaries, shadowed PATH executables, junk files, world-writable items, whitespace-in-names — with colored output, per-check counts and an optional summary table.

## Goal

Scan one or more directory trees (default: current directory) and report hygiene problems, printing each finding with an optional grey note and a per-check all-clear line. Each check returns its finding count; the CLI exit code is 1 when any check found something, 0 otherwise.

## Interface

ANSI constants: RESET, BOLD, RED, YELLOW, CYAN, GREEN, GREY. Helpers: `_c(color, text) -> str` applies the escape wrap only when stdout is a tty; `header(title) -> None` prints a blank line plus a 70-character horizontal rule, the centered-ish title, and another rule (bold cyan); `found(path, note="") -> None` prints two spaces, the path in yellow, then the note in grey; `ok(msg) -> None` prints a green check-prefixed line; `warn(msg) -> None` prints a red cross-prefixed line to stderr.

`walk(roots: list[Path], *, follow_symlinks: bool = False, yield_dirs: bool = True, yield_files: bool = True) -> Generator[Path, None, None]`: os.walk over each root (resolving roots only when following symlinks), yielding the directory path then its file paths; walk errors are reported via `warn("walk error: ...")`. `CHUNK = 65536`; `_file_hash(path) -> str | None` streams sha256 in CHUNK reads, None on OSError.

The eleven check functions, each `f(roots: list[Path]) -> int` (except `findsn(_roots=None) -> int`, which ignores roots), each printing its own header line "<flag> — <Title>": `findup` (Duplicate Files), `findnl` (Name Lint), `findu8` (Non-UTF-8 Filenames), `findbl` (Bad Symlinks), `findem` (Empty Directories), `findid` (Bad UID/GID Ownership), `findns` (Non-Stripped Binaries), `findsn` (Shadowed PATH Executables), `findtf` (Temporary / Junk Files), `findwd` (World-Writable Items), `findrs` (Redundant Whitespace in Filenames). `ALL_CHECKS: dict[str, tuple[str, callable]]` preserves this flag order with a human description per check. Also `build_parser() -> argparse.ArgumentParser`, `print_summary(results: dict[str, int]) -> None`, `main(argv: list[str] | None = None) -> int`.

## Behavior and Invariants

- findup: bucket files by size (skip symlinks, zero-size files, singleton sizes), then sha256-group; print each duplicate set as a bold "Hash:" line with the first 16 hex chars, byte size, and copy count, one path per line; return total redundant copies (group size minus one); "No duplicate files found." when zero.
- findnl: flag names matching any rule — leading whitespace, trailing whitespace, consecutive spaces, control characters (0x00 to 0x1f and 0x7f), shell-special characters (brackets, semicolon, backtick, dollar, bang, ampersand, pipe, angle brackets, backslash), a lowercase-to-uppercase boundary (CamelCase), leading hyphen, trailing dot; note lists joined issue labels with " | ".
- findu8: its own os.walk over dirnames plus filenames; a name that cannot UTF-8-encode (surrogates from undecodable bytes) is reported "not valid UTF-8".
- findbl: for every symlink, resolve the raw target against the parent when relative; report cyclic (target resolution revisits a seen path) with note "cyclic -> <raw target>", else dangling when the target does not exist ("dangling -> <raw target>"). Cycle detection resolves with strict=False and tracks visited real paths recursively.
- findem: collect all directories, sort deepest-first, report directories whose iterdir is empty; PermissionError on iterdir skips silently; nested empties are all reported.
- findid: lstat each entry; compare st_uid against the set of uids from pwd.getpwall() and st_gid against grp.getgrall() gids; note "unknown uid=N" / "unknown gid=N".
- findns: skip symlinks; files starting with the ELF magic byte 0x7f followed by "ELF" are inspected via `readelf --sections --wide` (10 second timeout, captured output) for ".symtab" or ".debug_info"; if readelf is missing or times out, fall back to searching the raw bytes; findings show size in KB and "has debug symbols".
- findsn: scan each PATH directory that exists and is iterable, collecting executable files (os.access X_OK) grouped by basename; names with more than one occurrence print the first-in-PATH entry as "active" (green) and the rest as "shadowed" (red); PATH entries failing with PermissionError are skipped.
- findtf: first-match-wins name patterns (in order): trailing tilde, emacs "#...#" backups, .bak .tmp .temp .swp .swo .orig .rej .log .pid .class .o .a suffixes (case-insensitive except .pyc/.pyo), .DS_Store, Thumbs.db, desktop.ini (case-insensitive), core plus core.NUMBER, and the substrings __pycache__ and node_modules; note quotes the matched pattern.
- findwd: lstat; anything with the world-write bit set is reported as "dir" or "file" with its octal permission mode.
- findrs: names containing two consecutive spaces, or leading/trailing whitespace, or a tab; note is the repr() of the name.

CLI: prog "fslint"; parser description comes from the module docstring with RawDescriptionHelpFormatter; positional `paths` nargs "*" type Path default [cwd]; `--all`/`-a` (dest run_all) forces every check; `--summary`/`-s` prints the summary table; an argument group "checks" exposes one `--<flag>` store_true per ALL_CHECKS entry. main validates paths (missing or non-directory paths warn and are skipped, then resolved); with no valid roots: exit 1 with a warning unless --findsn was requested (findsn needs no roots and falls back to cwd). When no check flag is given, all checks run. Per-check exceptions (other than KeyboardInterrupt, which prints "Interrupted." and returns 130) warn as "<flag> failed: <exc>" and record a count of -1. Exit code 1 when any count is positive; otherwise 0. The summary box (42-wide border table, flag, description, right-justified count colored red when positive / green when zero) prints when --summary is given or more than one check ran.

## Constraints

Shebang `#!/data/data/com.termux/files/usr/bin/env python`; `from __future__ import annotations`. Stdlib only: argparse, collections (defaultdict), contextlib, grp, hashlib, os, pathlib, pwd, re, stat, subprocess, sys, collections.abc. Keep the size-then-hash duplicate strategy, the deepest-first empty-dir ordering, the single subprocess call per binary with a byte-scan fallback, and tty-conditional coloring.

## Known Issues

The findup "redundant copies" summary line in the original ends with a stray character ("found.r"); the correct output text ends at "found."
"""

from __future__ import annotations
import argparse
from collections import defaultdict
from collections.abc import Generator
import contextlib
import grp
import hashlib
import os
from pathlib import Path
import pwd
import re
import stat
import subprocess
import sys


RESET = "\x1b[0m"
BOLD = "\x1b[1m"
RED = "\x1b[31m"
YELLOW = "\x1b[33m"
CYAN = "\x1b[36m"
GREEN = "\x1b[32m"
GREY = "\x1b[90m"


def _c(color: str, text: str) -> str:
    if sys.stdout.isatty():
        return f"{color}{text}{RESET}"
    return text


def header(title: str) -> None:
    width = 70
    print("\n" + _c(BOLD + CYAN, "━" * width))
    print(_c(BOLD + CYAN, f"  {title}"))
    print(_c(BOLD + CYAN, "━" * width))


def found(path: str | Path, note: str = "") -> None:
    note_str = f"  {_c(GREY, note)}" if note else ""
    print(f"  {_c(YELLOW, str(path))}{note_str}")


def ok(msg: str) -> None:
    print(_c(GREEN, f"  ✔  {msg}"))


def warn(msg: str) -> None:
    print(_c(RED, f"  ✘  {msg}"), file=sys.stderr)


def walk(
    roots: list[Path], *, follow_symlinks: bool = False, yield_dirs: bool = True, yield_files: bool = True
) -> Generator[Path, None, None]:
    for root in roots:
        root = root.resolve() if follow_symlinks else root
        for dirpath, _dirnames, filenames in os.walk(root, followlinks=follow_symlinks, onerror=_walk_err):
            dp = Path(dirpath)
            if yield_dirs:
                yield dp
            if yield_files:
                for fn in filenames:
                    yield (dp / fn)


def _walk_err(exc: OSError) -> None:
    warn(f"walk error: {exc}")


CHUNK = 65536


def _file_hash(path: Path) -> str | None:
    h = hashlib.sha256()
    try:
        with path.open("rb") as fh:
            while chunk := fh.read(CHUNK):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def findup(roots: list[Path]) -> int:
    header("findup — Duplicate Files")
    size_map: dict[int, list[Path]] = defaultdict(list)
    for p in walk(roots, yield_dirs=False):
        if p.is_symlink():
            continue
        with contextlib.suppress(OSError):
            size_map[p.stat().st_size].append(p)
    groups: dict[str, list[Path]] = defaultdict(list)
    for size, paths in size_map.items():
        if size == 0 or len(paths) < 2:
            continue
        for p in paths:
            h = _file_hash(p)
            if h:
                groups[h].append(p)
    total = 0
    for digest, paths in sorted(groups.items()):
        if len(paths) < 2:
            continue
        size = paths[0].stat().st_size
        print(f"\n  {_c(BOLD, 'Hash:')} {digest[:16]}…  {_c(GREY, f'({size:,} bytes × {len(paths)})')}")
        for p in paths:
            found(p)
        total += len(paths) - 1
    if total == 0:
        ok("No duplicate files found.")
    else:
        print(f"\n  {_c(RED, f'{total} redundant copy/copies found.r')}")
    return total


_NL_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("leading whitespace", re.compile(r"^\s")),
    ("trailing whitespace", re.compile(r"\s$")),
    ("consecutive spaces", re.compile("  ")),
    ("control character", re.compile(r"[\x00-\x1f\x7f]")),
    ("shell-special character", re.compile(r"\[\;\`\$\!\&\|\<\>\\\]")),
    ("mixed case (CamelCase)", re.compile(r"(?<=[a-z])(?=[A-Z])")),
    ("starts with hyphen", re.compile(r"^-")),
    ("trailing dot", re.compile(r"\.$")),
]


def findnl(roots: list[Path]) -> int:
    header("findnl — Name Lint")
    total = 0
    for p in walk(roots):
        name = p.name
        if not name:
            continue
        issues = [label for label, rx in _NL_RULES if rx.search(name)]
        if issues:
            found(p, " | ".join(issues))
            total += 1
    if total == 0:
        ok("All filenames look clean.")
    return total


def findu8(roots: list[Path]) -> int:
    header("findu8 — Non-UTF-8 Filenames")
    total = 0
    for root in roots:
        for dirpath, dirnames, filenames in os.walk(root, onerror=_walk_err):
            all_names = dirnames + filenames
            for raw in all_names:
                try:
                    raw.encode("utf-8")
                except (UnicodeEncodeError, UnicodeDecodeError):
                    found(Path(dirpath) / raw, "not valid UTF-8")
                    total += 1
    if total == 0:
        ok("All filenames are valid UTF-8.")
    return total


def _symlink_is_cyclic(path: Path, visited: set[Path] | None = None) -> bool:
    if visited is None:
        visited = set()
    try:
        real = path.resolve(strict=False)
    except OSError:
        return False
    if real in visited:
        return True
    visited.add(real)
    if real.is_symlink():
        return _symlink_is_cyclic(real, visited)
    return False


def findbl(roots: list[Path]) -> int:
    header("findbl — Bad Symlinks")
    total = 0
    for p in walk(roots, yield_files=True, yield_dirs=True):
        if not p.is_symlink():
            continue
        target = Path(os.readlink(p))
        if not target.is_absolute():
            target = p.parent / target
        if _symlink_is_cyclic(p):
            found(p, f"cyclic → {os.readlink(p)}")
            total += 1
        elif not target.exists():
            found(p, f"dangling → {os.readlink(p)}")
            total += 1
    if total == 0:
        ok("No bad symlinks found.")
    return total


def findem(roots: list[Path]) -> int:
    header("findem — Empty Directories")
    total = 0
    all_dirs: list[Path] = []
    for p in walk(roots, yield_files=False, yield_dirs=True):
        all_dirs.append(p)
    all_dirs.sort(key=lambda p: len(p.parts), reverse=True)
    reported: set[Path] = set()
    for d in all_dirs:
        if d in reported:
            continue
        try:
            entries = list(d.iterdir())
        except PermissionError:
            continue
        if len(entries) == 0:
            found(d)
            reported.add(d)
            total += 1
    if total == 0:
        ok("No empty directories found.")
    return total


def _valid_uids() -> set[int]:
    return {entry.pw_uid for entry in pwd.getpwall()}


def _valid_gids() -> set[int]:
    return {entry.gr_gid for entry in grp.getgrall()}


def findid(roots: list[Path]) -> int:
    header("findid — Bad UID/GID Ownership")
    valid_uids = _valid_uids()
    valid_gids = _valid_gids()
    total = 0
    for p in walk(roots):
        try:
            st = p.lstat()
        except OSError:
            continue
        issues = []
        if st.st_uid not in valid_uids:
            issues.append(f"unknown uid={st.st_uid}")
        if st.st_gid not in valid_gids:
            issues.append(f"unknown gid={st.st_gid}")
        if issues:
            found(p, " | ".join(issues))
            total += 1
    if total == 0:
        ok("All files have valid UID/GID.")
    return total


ELF_MAGIC = b"\x7fELF"


def _is_elf(path: Path) -> bool:
    try:
        with path.open("rb") as fh:
            return fh.read(4) == ELF_MAGIC
    except OSError:
        return False


def _has_debug_symbols(path: Path) -> bool:
    try:
        result = subprocess.run(
            ["readelf", "--sections", "--wide", str(path)], capture_output=True, text=True, timeout=10
        )
        output = result.stdout
        return ".symtab" in output or ".debug_info" in output
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass
    try:
        data = path.read_bytes()
        return b".symtab" in data or b".debug_info" in data
    except OSError:
        return False


def findns(roots: list[Path]) -> int:
    header("findns — Non-Stripped Binaries")
    total = 0
    for p in walk(roots, yield_dirs=False):
        if p.is_symlink():
            continue
        if not _is_elf(p):
            continue
        if _has_debug_symbols(p):
            try:
                size_kb = p.stat().st_size // 1024
            except OSError:
                size_kb = 0
            found(p, f"{size_kb:,} KB, has debug symbols")
            total += 1
    if total == 0:
        ok("No non-stripped binaries found.")
    return total


def findsn(_roots: list[Path] | None = None) -> int:
    header("findsn — Shadowed PATH Executables")
    path_env = os.environ.get("PATH", "")
    path_dirs = [Path(d) for d in path_env.split(os.pathsep) if d]
    seen: dict[str, list[Path]] = defaultdict(list)
    for d in path_dirs:
        if not d.is_dir():
            continue
        try:
            for entry in d.iterdir():
                if entry.is_file() and os.access(entry, os.X_OK):
                    seen[entry.name].append(entry)
        except PermissionError:
            pass
    total = 0
    for name, paths in sorted(seen.items()):
        if len(paths) < 2:
            continue
        print(f"\n  {_c(BOLD, name)}")
        for i, p in enumerate(paths):
            label = "active" if i == 0 else "shadowed"
            color = GREEN if i == 0 else RED
            print(f"    {_c(color, label):<20} {p}")
        total += len(paths) - 1
    if total == 0:
        ok("No shadowed PATH executables found.")
    return total


_TF_PATTERNS: list[re.Pattern[str]] = [
    re.compile("~$"),
    re.compile("^#.*#$"),
    re.compile(r"\.bak$", re.IGNORECASE),
    re.compile(r"\.tmp$", re.IGNORECASE),
    re.compile(r"\.temp$", re.IGNORECASE),
    re.compile(r"\.swp$", re.IGNORECASE),
    re.compile(r"\.swo$", re.IGNORECASE),
    re.compile(r"^\.DS_Store$"),
    re.compile(r"^Thumbs\.db$", re.IGNORECASE),
    re.compile(r"^desktop\.ini$", re.IGNORECASE),
    re.compile(r"\.orig$", re.IGNORECASE),
    re.compile(r"\.rej$", re.IGNORECASE),
    re.compile(r"core\.\d+$"),
    re.compile("^core$"),
    re.compile(r"\.log$", re.IGNORECASE),
    re.compile(r"\.pid$", re.IGNORECASE),
    re.compile("__pycache__"),
    re.compile(r"\.pyc$"),
    re.compile(r"\.pyo$"),
    re.compile("node_modules"),
    re.compile(r"\.class$"),
    re.compile(r"\.o$"),
    re.compile(r"\.a$"),
]


def findtf(roots: list[Path]) -> int:
    header("findtf — Temporary / Junk Files")
    total = 0
    for p in walk(roots):
        name = p.name
        for rx in _TF_PATTERNS:
            if rx.search(name):
                found(p, f"matches pattern: {rx.pattern!r}")
                total += 1
                break
    if total == 0:
        ok("No temporary files found.")
    return total


def findwd(roots: list[Path]) -> int:
    header("findwd — World-Writable Items")
    total = 0
    for p in walk(roots):
        try:
            mode = p.lstat().st_mode
        except OSError:
            continue
        if mode & stat.S_IWOTH:
            kind = "dir" if stat.S_ISDIR(mode) else "file"
            perms = oct(stat.S_IMODE(mode))
            found(p, f"{kind}, mode={perms}")
            total += 1
    if total == 0:
        ok("No world-writable items found.")
    return total


_RS_RE = re.compile(r"  |^\s|\s$|\t")


def findrs(roots: list[Path]) -> int:
    header("findrs — Redundant Whitespace in Filenames")
    total = 0
    for p in walk(roots):
        if _RS_RE.search(p.name):
            visible = repr(p.name)
            found(p, f"name repr: {visible}")
            total += 1
    if total == 0:
        ok("No redundant whitespace in filenames found.")
    return total


ALL_CHECKS: dict[str, tuple[str, callable]] = {
    "findup": ("Duplicate files", findup),
    "findnl": ("Name lint", findnl),
    "findu8": ("Non-UTF-8 filenames", findu8),
    "findbl": ("Bad symlinks", findbl),
    "findem": ("Empty directories", findem),
    "findid": ("Bad UID/GID ownership", findid),
    "findns": ("Non-stripped binaries", findns),
    "findsn": ("Shadowed PATH executables", findsn),
    "findtf": ("Temporary / junk files", findtf),
    "findwd": ("World-writable items", findwd),
    "findrs": ("Redundant whitespace names", findrs),
}


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="fslint", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument(
        "paths",
        nargs="*",
        type=Path,
        default=[Path.cwd()],
        metavar="PATH",
        help="Directory/directories to scan (default: current directory)",
    )
    p.add_argument(
        "--all", "-a", action="store_true", dest="run_all", help="Run all checks (default when no check flag is given)"
    )
    p.add_argument("--summary", "-s", action="store_true", help="Print a one-line summary table at the end")
    group = p.add_argument_group("checks")
    for flag, (desc, _fn) in ALL_CHECKS.items():
        group.add_argument(f"--{flag}", action="store_true", default=False, help=desc)
    return p


def print_summary(results: dict[str, int]) -> None:
    width = 42
    print("\n" + _c(BOLD, "┌" + "─" * width + "┐"))
    print(_c(BOLD, f"│{'SUMMARY':^{width}}│"))
    print(_c(BOLD, "├" + "─" * 28 + "┬" + "─" * (width - 29) + "┤"))
    for flag, count in results.items():
        desc = ALL_CHECKS[flag][0]
        color = RED if count > 0 else GREEN
        count_str = _c(color, str(count).rjust(6))
        print(f"│ {_c(BOLD, flag):<18} {desc:<22} │ {count_str} │")
    print(_c(BOLD, "└" + "─" * 28 + "┴" + "─" * (width - 29) + "┘"))


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    roots: list[Path] = []
    for p in args.paths:
        if not p.exists():
            warn(f"Path does not exist: {p}")
            continue
        if not p.is_dir():
            warn(f"Not a directory: {p}")
            continue
        roots.append(p.resolve())
    if not roots:
        if not args.findsn:
            warn("No valid paths to scan.")
            return 1
        roots = [Path.cwd()]
    requested = [flag for flag in ALL_CHECKS if getattr(args, flag, False)]
    if args.run_all or not requested:
        requested = list(ALL_CHECKS.keys())
    print(_c(BOLD + CYAN, "\nFSLint — Filesystem Lint Tool"))
    print(_c(GREY, f"Scanning: {', '.join(str(r) for r in roots)}"))
    print(_c(GREY, f"Checks:   {', '.join(requested)}"))
    results: dict[str, int] = {}
    exit_code = 0
    for flag in requested:
        _desc, fn = ALL_CHECKS[flag]
        try:
            count = fn(roots) if flag != "findsn" else fn()
        except KeyboardInterrupt:
            print("\nInterrupted.", file=sys.stderr)
            return 130
        except Exception as exc:
            warn(f"{flag} failed: {exc}")
            count = -1
        results[flag] = count
        if count > 0:
            exit_code = 1
    if args.summary or len(requested) > 1:
        print_summary(results)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
