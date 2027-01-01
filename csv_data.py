#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a Termux CSV utility CLI that converts CSV to JSON, reports duplicated lines per file extension, and exports the dpkg package inventory to TSV and CSV.

## Goal
Consolidate three older Termux scripts into one tool: csv2json/csv2json2 (CSV to JSON in two shapes), lcsv/ltxt (per-extension repeated-line reports), and savepkgstocsv (dpkg-query export to /sdcard/backups). Three subcommands: to-json, dup-lines, dpkg-export. Runs on Termux/Android; dpkg-export is meaningful only on Debian-based systems (Termux included).

## Interface
Module-level constants (part of the contract):
- BINARY_EXT: frozenset of binary extensions to exclude from dup-lines: .png, .jpg, .jpeg, .gif, .webp, .ico, .pdf, .zip, .tar, .gz, .xz, .bz2, .7z, .mp3, .mp4, .mkv, .pyc, .so, .o, .a, .exe, .dll, .bin, .db, .sqlite3.
- PKG_FIELDS: ordered list of 15 dpkg fields: Package, Version, Architecture, Status, Priority, Section, Installed-Size, Maintainer, Homepage, Description, Source, Essential, Multi-Arch, Origin, Bugs.
- PKG_FORMAT: the dpkg-query -f= format string emitting those 15 fields tab-separated with a trailing newline, using ${binary:Package} for Package, ${binary:Summary} for Description, and the identically named ${...} variables for the rest.

Functions:
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: os.scandir-based recursive fnmatch walker; skips symlinks and a module-private heavy-dir set (.git, caches, venvs, node_modules, site-packages, dist, build, target, IDE dirs, .gradle); patterns containing a slash delegate to Path.rglob; unreadable directories are skipped.
- csv_rows(path: Path) -> list[dict[str, str]]: read the CSV with csv.DictReader (UTF-8, newline="") and return the rows as plain dicts; header row required.
- csv_map(path: Path) -> dict[str, str]: read the first two columns via csv.reader; if the header is missing or has fewer than two columns raise SystemExit with the message "Error: CSV must have at least two columns for --mode map"; for each row with at least two cells and a non-blank first cell, map first.strip() to second.strip(); later duplicate keys overwrite earlier ones.
- cmd_to_json(args: argparse.Namespace) -> int, count_lines(path: Path) -> Counter[str], group_by_extension(root: Path, excluded: frozenset[str]) -> dict[str, list[Path]], cmd_dup_lines(args: argparse.Namespace) -> int, query_packages() -> list[list[str]], cmd_dpkg_export(args: argparse.Namespace) -> int, build_parser() -> argparse.ArgumentParser, main(argv: Sequence[str] | None = None) -> int.

CLI (argparse, subparsers dest "command", required):
- to-json: positional input (type=Path, "Input .csv file"); -o/--output type=Path default None (fallback: input with .json suffix); -m/--mode choices rows|map, default rows. Handler cmd_to_json.
- dup-lines: positional root (nargs="?", type=Path, default Path.cwd()); -f/--format choices csv|txt default csv; -M/--min-count int default 2; -e/--exclude nargs="*", default [], metavar EXT (extra extensions to skip); -o/--out-dir type=Path default Path.cwd(); -j/--workers int default 8 (reader threads). Handler cmd_dup_lines.
- dpkg-export: -o/--out-dir type=Path default Path("/sdcard/backups"). Handler cmd_dpkg_export.
- main returns int(handler(args)); entry raises SystemExit(main()).

External: dh.atomic_write(path, text, encoding=...) must write text atomically (write to a temp file in the same directory, then rename over the target) using the given encoding.

## Behavior and Invariants
- to-json: if input is not a file print "Error: file not found: {input}" to stderr and return 1. Otherwise build the payload (map mode uses csv_map; rows mode uses csv_rows), serialize with json.dumps(data, indent=2, ensure_ascii=False) plus one trailing newline, write it atomically to the output path, print "Converted: {input} -> {output} (mode={mode})", return 0.
- dup-lines: excluded set is BINARY_EXT plus the user extras, each normalized to lowercase with a leading dot. group_by_extension walks rglob(root, "*") keeping only readable regular files, skipping names starting with a dot and any path containing a ".git" part, then groups files by lowercased suffix unless the suffix is excluded. If no groups remain print "No eligible files found." and return 0 (out-dir not created in that case). Otherwise create out-dir (parents, exist_ok) and for each extension in sorted key order: count lines with a thread pool of max_workers=workers (count_lines reads UTF-8 with errors ignored, strips each line, counts only non-empty lines, and on OSError prints "warning: cannot read {path}: {exc}" to stderr, contributing nothing); keep entries with count >= min_count in most_common() order; label is the extension without its leading dot, or "no_extension" for extensionless files; write {label}.{format} into out-dir. CSV format: header row "number_of_appearance,line", then rows of [count, line]. TXT format: atomically write one line per entry. Print "{label}: {files} file(s), {kept} repeated line(s) -> {out_path}" per extension. Return 0.
- dpkg-export: query_packages runs dpkg-query -W -f=PKG_FORMAT via subprocess with check=True, capturing text output. FileNotFoundError becomes SystemExit("dpkg-query not found (not a Debian-based system)"); CalledProcessError becomes SystemExit carrying the stripped stderr. Split stdout into lines by tab; keep only lines with exactly 15 columns; sort rows by int(Installed-Size or 0) descending (largest first; blank sizes count as 0). Create out-dir, then atomically write installed.tsv (tab-joined header + one tab-joined row per package) and installed.csv (csv.writer with UTF-8 and newline="", header PKG_FIELDS, then rows). Print "Saved {n} packages:" followed by indented TSV and CSV paths. Return 0.
- Edge cases: empty CSV in rows mode yields an empty JSON list; dup-lines with --min-count above every observed count yields an empty report file for that extension; blank lines never counted.

## Constraints
- Shebang: #!/data/data/com.termux/files/usr/bin/env python. Include from __future__ import annotations.
- Stdlib modules: argparse, collections (Counter, defaultdict), collections.abc, csv, fnmatch, json, os, pathlib, subprocess, sys, typing; concurrent.futures imported lazily inside cmd_dup_lines for the ThreadPoolExecutor.
- External dependency: dh (device-side helper lib), used only for atomic_write as described above.
- Keep the design decisions: scandir-based rglob with the heavy-dir skip table, thread-pool line counting (I/O-bound work), one report file per extension, dpkg rows filtered to exactly 15 columns before sorting.
"""

from __future__ import annotations
import argparse
from collections import Counter, defaultdict
from collections.abc import Sequence
import csv
from fnmatch import fnmatchcase
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import TYPE_CHECKING

from dh import atomic_write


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


BINARY_EXT: frozenset[str] = frozenset({
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".ico",
    ".pdf",
    ".zip",
    ".tar",
    ".gz",
    ".xz",
    ".bz2",
    ".7z",
    ".mp3",
    ".mp4",
    ".mkv",
    ".pyc",
    ".so",
    ".o",
    ".a",
    ".exe",
    ".dll",
    ".bin",
    ".db",
    ".sqlite3",
})
PKG_FIELDS: list[str] = [
    "Package",
    "Version",
    "Architecture",
    "Status",
    "Priority",
    "Section",
    "Installed-Size",
    "Maintainer",
    "Homepage",
    "Description",
    "Source",
    "Essential",
    "Multi-Arch",
    "Origin",
    "Bugs",
]
PKG_FORMAT: str = (
    "${binary:Package}\t${Version}\t${Architecture}\t${Status}\t${Priority}\t"
    "${Section}\t${Installed-Size}\t${Maintainer}\t${Homepage}\t${binary:Summary}\t"
    "${Source}\t${Essential}\t${Multi-Arch}\t${Origin}\t${Bugs}\n"
)


# ---------------------------------------------------------------- to-json
def csv_rows(path: Path) -> list[dict[str, str]]:
    """Read a CSV file as a list of row dicts (header row required)."""

    with path.open(newline="", encoding="utf-8") as handle:
        return [dict(row) for row in csv.DictReader(handle)]


def csv_map(path: Path) -> dict[str, str]:
    """Read the first two columns of a CSV file as a dict."""

    result: dict[str, str] = {}
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.reader(handle)
        header: list[str] | None = next(reader, None)
        if not header or len(header) < 2:
            msg = "Error: CSV must have at least two columns for --mode map"
            raise SystemExit(msg)
        for row in reader:
            if len(row) >= 2 and row[0].strip():
                result[row[0].strip()] = row[1].strip()
    return result


def cmd_to_json(args: argparse.Namespace) -> int:
    """Run the ``to-json`` subcommand."""

    if not args.input.is_file():
        print(f"Error: file not found: {args.input}", file=sys.stderr)
        return 1
    output: Path = args.output or args.input.with_suffix(".json")
    data: object = csv_map(args.input) if args.mode == "map" else csv_rows(args.input)
    atomic_write(output, json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Converted: {args.input} -> {output} (mode={args.mode})")
    return 0


# ------------------------------------------------------------- dup-lines
def count_lines(path: Path) -> Counter[str]:
    """Count non-empty stripped lines in one text file."""

    counter: Counter[str] = Counter()
    try:
        for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
            stripped: str = line.strip()
            if stripped:
                counter[stripped] += 1
    except OSError as exc:
        print(f"warning: cannot read {path}: {exc}", file=sys.stderr)
    return counter


def group_by_extension(root: Path, excluded: frozenset[str]) -> dict[str, list[Path]]:
    """Group readable files under *root* by extension."""

    groups: dict[str, list[Path]] = defaultdict(list)
    for path in rglob(root, "*"):
        if not path.is_file() or path.name.startswith(".") or ".git" in path.parts:
            continue
        ext: str = path.suffix.lower()
        if ext not in excluded:
            groups[ext].append(path)
    return dict(groups)


def cmd_dup_lines(args: argparse.Namespace) -> int:
    """Report lines that occur at least --min-count times, per extension."""

    from concurrent.futures import ThreadPoolExecutor

    excluded: frozenset[str] = BINARY_EXT | {(e if e.startswith(".") else "." + e).lower() for e in args.exclude}
    groups: dict[str, list[Path]] = group_by_extension(args.root, excluded)
    if not groups:
        print("No eligible files found.")
        return 0
    args.out_dir.mkdir(parents=True, exist_ok=True)
    for ext, files in sorted(groups.items()):
        total: Counter[str] = Counter()
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            for counter in pool.map(count_lines, files):
                total.update(counter)
        kept: list[tuple[str, int]] = [(ln, n) for ln, n in total.most_common() if n >= args.min_count]
        label: str = ext.lstrip(".") or "no_extension"
        out_path: Path = args.out_dir / f"{label}.{args.format}"
        if args.format == "csv":
            with out_path.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.writer(handle)
                writer.writerow(["number_of_appearance", "line"])
                writer.writerows([n, ln] for ln, n in kept)
        else:
            atomic_write(out_path, "".join(ln + "\n" for ln, _ in kept), encoding="utf-8")
        print(f"{label}: {len(files)} file(s), {len(kept)} repeated line(s) -> {out_path}")
    return 0


# ------------------------------------------------------------ dpkg export
def query_packages() -> list[list[str]]:
    """Return installed dpkg packages sorted by installed size (largest first)."""

    try:
        proc = subprocess.run(["dpkg-query", "-W", f"-f={PKG_FORMAT}"], check=True, capture_output=True, text=True)
    except FileNotFoundError:
        msg = "dpkg-query not found (not a Debian-based system)"
        raise SystemExit(msg) from None
    except subprocess.CalledProcessError as exc:
        raise SystemExit(exc.stderr.strip()) from None
    rows: list[list[str]] = []
    for line in proc.stdout.splitlines():
        cols: list[str] = line.split("\t")
        if len(cols) == len(PKG_FIELDS):
            rows.append(cols)
    rows.sort(key=lambda row: int(row[6] or 0), reverse=True)
    return rows


def cmd_dpkg_export(args: argparse.Namespace) -> int:
    """Write installed.tsv / installed.csv for all dpkg packages."""

    rows: list[list[str]] = query_packages()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    tsv: Path = args.out_dir / "installed.tsv"
    csv_out: Path = args.out_dir / "installed.csv"
    atomic_write(tsv, "\t".join(PKG_FIELDS) + "\n" + "".join("\t".join(r) + "\n" for r in rows), encoding="utf-8")
    with csv_out.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(PKG_FIELDS)
        writer.writerows(rows)
    print(f"Saved {len(rows)} packages:\n  TSV: {tsv}\n  CSV: {csv_out}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Create the command-line parser."""

    parser = argparse.ArgumentParser(description="CSV conversion and reporting utilities.")
    sub = parser.add_subparsers(dest="command", required=True)

    tj = sub.add_parser("to-json", help="Convert CSV to JSON")
    tj.add_argument("input", type=Path, help="Input .csv file")
    tj.add_argument("-o", "--output", type=Path, default=None, help="Output (default: input with .json)")
    tj.add_argument(
        "-m",
        "--mode",
        choices=("rows", "map"),
        default="rows",
        help="rows: list of dicts; map: first two columns as object",
    )
    tj.set_defaults(handler=cmd_to_json)

    dl = sub.add_parser("dup-lines", help="Per-extension repeated-line report")
    dl.add_argument("root", nargs="?", type=Path, default=Path.cwd(), help="Root dir (default: .)")
    dl.add_argument("-f", "--format", choices=("csv", "txt"), default="csv")
    dl.add_argument("-M", "--min-count", type=int, default=2, help="Minimum occurrences (default: 2)")
    dl.add_argument("-e", "--exclude", nargs="*", default=[], metavar="EXT", help="Extra extensions to skip")
    dl.add_argument("-o", "--out-dir", type=Path, default=Path.cwd(), help="Report directory")
    dl.add_argument("-j", "--workers", type=int, default=8, help="Reader threads (default: 8)")
    dl.set_defaults(handler=cmd_dup_lines)

    dp = sub.add_parser("dpkg-export", help="Export dpkg package list to TSV+CSV")
    dp.add_argument(
        "-o",
        "--out-dir",
        type=Path,
        default=Path("/sdcard/backups"),
        help="Output dir (original default: /sdcard/backups)",
    )
    dp.set_defaults(handler=cmd_dpkg_export)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point."""

    args: argparse.Namespace = build_parser().parse_args(argv)
    return int(args.handler(args))


if __name__ == "__main__":
    raise SystemExit(main())
