#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a parallel in-place code transformer CLI that applies codeutils transform pipelines (stripping, import cleanup, formatting, sorting, annotations) to Python files, with backups, dry-run mode and dead-code reporting.

## Goal

pycodeflow applies one or more codeutils transforms to every Python file under the given paths (default: the current directory), rewriting files in place. Termux CLI; parallel via a process pool with a thread fallback because some Termux builds lack working semaphores. Report-only mode (--detect-dead-code) prints a JSON report instead of transforming.

## Interface

Module constants: SKIP_DIRS, a frozenset containing __pycache__, venv, node_modules, build, dist, .codeutils_snapshots, .tox, .git; operation names OP_REMOVE_UNUSED = "remove_unused", OP_JOIN_DEDUP = "join_dedup", OP_SORT = "sort"; TRANSFORM_FLAGS, the tuple of transform flag names in pipeline order: strip_all, remove_unused_imports, optimize_imports, sort_imports, custom_format, sort_code, strip_annotations, annotate, add_short_flags; EPILOG, the raw-text help epilog holding the usage examples.

Functions:
- build_parser() -> argparse.ArgumentParser
- collect(inputs: list[str]) -> list[str]; sorted, deduplicated file list.
- build_transforms(o: dict) -> list[cu.Transform]; o is the full options mapping (vars(namespace) minus paths, jobs and detect_dead_code).
- process_file(path: str, o: dict) -> tuple[str, bool, str | None]; (path, changed, error string or None).
- run_parallel(files: list[str], o: dict, jobs: int) -> list of the same tuples.
- main(argv: list[str] | None = None) -> int; entry point runs sys.exit(main()).

CLI: prog "pycodeflow", RawDescriptionHelpFormatter, epilog EPILOG. Positional paths nargs="*" default ["."]. Transform group: --strip-all, --remove-unused-imports, --optimize-imports, --sort-imports, --custom-format, --sort-code, --add-short-flags all store_true; --annotate and --strip-annotations are mutually exclusive store_true flags. Analysis group: --detect-dead-code store_true. Subflags: --max-line-length int default 88; --import-line-length int default 88; --alphabetical store_true; --annotate-rounds int default 1; --use-typing store_true; --strict store_true; --entry-points nargs="+" default ["main"] metavar NAME; --include-dunder store_true. Runtime group: -j/--jobs int default cpu_count() or 1; --backup store_true; --dry-run store_true.

## Behavior and Invariants

- Validation via parser.error: no transform flag and no --detect-dead-code gives "no transform or analysis flag given; see --help"; --alphabetical requires --sort-code; --use-typing, --strict or a non-default --annotate-rounds require --annotate.
- collect: a file path counts only with a .py suffix (otherwise "skipping non-Python file: {p}" on stderr); a directory is walked with os.walk, pruning SKIP_DIRS entries and any directory starting with a dot, collecting non-symlink .py files; a missing path prints "path not found: {p}" to stderr.
- With no files, print "no Python files found" to stderr and return 0.
- Transform pipeline order is fixed as in TRANSFORM_FLAGS, built as: cu.LibCstStripper(strip_comments=True, strip_inline_comments=True, strip_docstrings=True, preserve_todos=False) for --strip-all; cu.ImportHelper(OP_REMOVE_UNUSED); cu.ImportHelper(OP_JOIN_DEDUP, line_length=import_line_length); cu.ImportHelper(OP_SORT, line_length=import_line_length); cu.CodeFormatter(max_line_length=max_line_length); cu.CodeSorter(alphabetical=alphabetical); cu.Unnotate(params=True, returns=True, variables=True) for --strip-annotations; cu.Annotator(rounds=annotate_rounds, use_typing=use_typing, strict=strict); cu.ArgHelper() for --add-short-flags. Every transform receives the common kwargs backup=False, dry_run=o["dry_run"], silent=True, encoding="utf-8", on_error="raise". Backup is handled once per file, never per transform.
- process_file: when --backup and not --dry-run, shutil.copy2 to path plus ".bak" before any transform; run each transform's run(path); changed is the OR of each cu.Result.changed; any exception is caught and returned as the error string "TypeName: message" so one file's failure never aborts the run.
- run_parallel: sequential when jobs is 1 or fewer or there is a single file; otherwise ProcessPoolExecutor(max_workers=jobs) with ex.map over files, chunksize max(1, len(files) // (jobs * 4)); on OSError, NotImplementedError or PermissionError fall back to ThreadPoolExecutor with the same worker count (Termux semaphore limitation).
- Reporting: after transforms print "{would change|changed} {n} of {m} file(s)" to stderr (word depends on --dry-run); per-file errors are listed at the end as "error: {path}: {err}" to stderr. --detect-dead-code prints json.dumps(cu.DeadCodeDetector(files, entry_points=o["entry_points"], include_dunder=o["include_dunder"]), indent=2, default=str) to stdout and does not require transform flags. Exit 1 only when per-file transform errors occurred, else 0.

## Constraints


- Stdlib: argparse, concurrent.futures, itertools, json, os, pathlib, shutil, sys. Third-party: codeutils imported as cu — Transform base with run(path) returning a Result carrying a changed attribute; LibCstStripper, ImportHelper(op, line_length), CodeFormatter, CodeSorter, Unnotate, Annotator, ArgHelper and DeadCodeDetector are called exactly as specified above.
"""

from __future__ import annotations
import argparse
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from itertools import repeat
import json
import os
from pathlib import Path
import shutil
import sys

import codeutils as cu


SKIP_DIRS = frozenset({"__pycache__", "venv", "node_modules", "build", "dist", ".codeutils_snapshots", ".tox", ".git"})

# ImportHelper operation names: confirm these against your codeutils build.
OP_REMOVE_UNUSED = "remove_unused"
OP_JOIN_DEDUP = "join_dedup"
OP_SORT = "sort"

TRANSFORM_FLAGS = (
    "strip_all",
    "remove_unused_imports",
    "optimize_imports",
    "sort_imports",
    "custom_format",
    "sort_code",
    "strip_annotations",
    "annotate",
    "add_short_flags",
)

EPILOG = """\
examples:
  pycodeflow --sort-imports                         recurse current folder
  pycodeflow --remove-unused-imports src/ tests/    recurse given dirs
  pycodeflow --strip-all --custom-format --max-line-length 100 a.py b.py
  pycodeflow --annotate --annotate-rounds 2 --use-typing pkg/
  pycodeflow --detect-dead-code --entry-points main run cli.py
  pycodeflow --sort-code --alphabetical --dry-run --backup .
"""


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="pycodeflow",
        description="Apply codeutils transforms to Python files in place, in parallel.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("paths", nargs="*", default=["."], help="files or directories (default: current directory)")

    g = p.add_argument_group("transforms")
    g.add_argument("--strip-all", action="store_true", help="remove comments and docstrings")
    g.add_argument("--remove-unused-imports", action="store_true", help="drop unused imports")
    g.add_argument("--optimize-imports", action="store_true", help="join and deduplicate imports")
    g.add_argument("--sort-imports", action="store_true", help="sort imports into groups")
    g.add_argument("--custom-format", action="store_true", help="reformat code")
    g.add_argument("--sort-code", action="store_true", help="reorder top-level definitions")
    annot = g.add_mutually_exclusive_group()
    annot.add_argument("--annotate", action="store_true", help="infer and add type hints")
    annot.add_argument("--strip-annotations", action="store_true", help="remove type hints")
    g.add_argument("--add-short-flags", action="store_true", help="add short argparse aliases")

    a = p.add_argument_group("analysis (report only)")
    a.add_argument("--detect-dead-code", action="store_true", help="report unreferenced definitions")

    s = p.add_argument_group("subflags")
    s.add_argument("--max-line-length", type=int, default=88, help="with --custom-format")
    s.add_argument("--import-line-length", type=int, default=88, help="with import flags")
    s.add_argument("--alphabetical", action="store_true", help="with --sort-code")
    s.add_argument("--annotate-rounds", type=int, default=1, help="with --annotate")
    s.add_argument("--use-typing", action="store_true", help="with --annotate: typing.List style")
    s.add_argument("--strict", action="store_true", help="with --annotate: fail on unknown types")
    s.add_argument("--entry-points", nargs="+", default=["main"], metavar="NAME", help="with --detect-dead-code")
    s.add_argument("--include-dunder", action="store_true", help="with --detect-dead-code")

    r = p.add_argument_group("runtime")
    r.add_argument("-j", "--jobs", type=int, default=os.cpu_count() or 1, help="worker count")
    r.add_argument("--backup", action="store_true", help="write .bak copy before rewriting")
    r.add_argument("--dry-run", action="store_true", help="compute changes without writing")
    return p


def collect(inputs: list[str]) -> list[str]:
    found: set[str] = set()
    for raw in inputs:
        p = Path(raw)
        if p.is_file():
            if p.suffix == ".py":
                found.add(str(p))
            else:
                print(f"skipping non-Python file: {p}", file=sys.stderr)
        elif p.is_dir():
            for dirpath, dirnames, filenames in os.walk(p):
                dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
                for name in filenames:
                    fp = os.path.join(dirpath, name)
                    if name.endswith(".py") and not os.path.islink(fp):
                        found.add(fp)
        else:
            print(f"path not found: {p}", file=sys.stderr)
    return sorted(found)


def build_transforms(o: dict) -> list[cu.Transform]:
    # backup is handled once per file in process_file, not per transform,
    # otherwise each transform would overwrite the original .bak copy.
    common = dict(backup=False, dry_run=o["dry_run"], silent=True, encoding="utf-8", on_error="raise")
    ts: list[cu.Transform] = []
    if o["strip_all"]:
        ts.append(
            cu.LibCstStripper(
                strip_comments=True, strip_inline_comments=True, strip_docstrings=True, preserve_todos=False, **common
            )
        )
    if o["remove_unused_imports"]:
        ts.append(cu.ImportHelper(OP_REMOVE_UNUSED, **common))
    if o["optimize_imports"]:
        ts.append(cu.ImportHelper(OP_JOIN_DEDUP, line_length=o["import_line_length"], **common))
    if o["sort_imports"]:
        ts.append(cu.ImportHelper(OP_SORT, line_length=o["import_line_length"], **common))
    if o["custom_format"]:
        ts.append(cu.CodeFormatter(max_line_length=o["max_line_length"], **common))
    if o["sort_code"]:
        ts.append(cu.CodeSorter(alphabetical=o["alphabetical"], **common))
    if o["strip_annotations"]:
        ts.append(cu.Unnotate(params=True, returns=True, variables=True, **common))
    if o["annotate"]:
        ts.append(cu.Annotator(rounds=o["annotate_rounds"], use_typing=o["use_typing"], strict=o["strict"], **common))
    if o["add_short_flags"]:
        ts.append(cu.ArgHelper(**common))
    return ts


def process_file(path: str, o: dict) -> tuple[str, bool, str | None]:
    try:
        if o["backup"] and not o["dry_run"]:
            shutil.copy2(path, path + ".bak")
        changed = False
        for t in build_transforms(o):
            res = t.run(path)
            if isinstance(res, cu.Result) and res.changed:
                changed = True
        return path, changed, None
    except Exception as exc:  # isolate per-file failures
        return path, False, f"{type(exc).__name__}: {exc}"


def run_parallel(files: list[str], o: dict, jobs: int) -> list[tuple[str, bool, str | None]]:
    if jobs <= 1 or len(files) <= 1:
        return [process_file(f, o) for f in files]
    chunk = max(1, len(files) // (jobs * 4))
    try:
        with ProcessPoolExecutor(max_workers=jobs) as ex:
            return list(ex.map(process_file, files, repeat(o), chunksize=chunk))
    except (OSError, NotImplementedError, PermissionError):
        # Some Termux builds lack working semaphores; fall back to threads.
        with ThreadPoolExecutor(max_workers=jobs) as ex:
            return list(ex.map(process_file, files, repeat(o)))


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    o = vars(args).copy()
    paths = o.pop("paths")
    jobs = max(1, o.pop("jobs"))
    detect = o.pop("detect_dead_code")

    run_transforms = any(o[f] for f in TRANSFORM_FLAGS)
    if not run_transforms and not detect:
        parser.error("no transform or analysis flag given; see --help")
    if o["alphabetical"] and not o["sort_code"]:
        parser.error("--alphabetical requires --sort-code")
    if (o["use_typing"] or o["strict"] or o["annotate_rounds"] != 1) and not o["annotate"]:
        parser.error("--use-typing, --strict and --annotate-rounds require --annotate")

    files = collect(paths)
    if not files:
        print("no Python files found", file=sys.stderr)
        return 0

    errors: list[tuple[str, str]] = []
    changed = 0
    if run_transforms:
        for path, did_change, err in sorted(run_parallel(files, o, jobs)):
            if err:
                errors.append((path, err))
            elif did_change:
                changed += 1
        verb = "would change" if o["dry_run"] else "changed"
        print(f"{verb} {changed} of {len(files)} file(s)", file=sys.stderr)

    if detect:
        report = cu.DeadCodeDetector(files, entry_points=o["entry_points"], include_dunder=o["include_dunder"])
        print(json.dumps(report, indent=2, default=str))

    for path, err in errors:
        print(f"error: {path}: {err}", file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
