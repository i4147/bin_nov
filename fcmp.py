#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement dircmp-tool, a recursive directory comparison CLI that reports only-in-left, only-in-right, differing, mismatched and erroneous entries with text, JSON or quiet output and meaningful exit codes.

## Goal
Compare a left directory (default: the current working directory) against a right directory recursively using filecmp.dircmp, flattening the whole tree into one report.

## Interface
Constants: EXIT_IDENTICAL 0, EXIT_DIFFERENT 1, EXIT_ERROR 2; EPILOG with usage examples using %(prog)s (compare the cwd against ../backup, -l to pick the left side, -i to skip names, --no-default-ignores, --max-depth, --include-same, --json redirection, -q exit-status usage).

- class Report (dataclass): fields left: str, right: str, then only_left, only_right, diff_files, type_mismatch, errors, same_files (list[str], default empty). has_differences property: any of the first five buckets non-empty. to_dict() -> dict: the dataclass asdict plus has_differences.
- non_negative_int(value: str) -> int: argparse type; non-integers raise ArgumentTypeError "expected an integer, got ..."; negatives raise "must be zero or greater".
- parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace: prog "dircmp-tool", RawDescriptionHelpFormatter. Positional other (Path). -l/--left (Path, default None meaning the cwd). -i/--ignore (append, metavar NAME, repeatable exact names to skip). --no-default-ignores (store_true). -d/--max-depth (non_negative_int, default None meaning unlimited). --include-same. Mutually exclusive --json and -q/--quiet. --version prints "%(prog)s 2.0".
- iter_nodes(root: dircmp, max_depth: int | None) -> Iterator[tuple[str, dircmp]]: parents-first traversal with an explicit stack (no recursion-limit issues); subdirectory pairs deduplicate by realpath pairs so symlink cycles terminate; depth is capped when max_depth is set; relative paths use "/" separators without a leading slash.
- _prefixed(rel: str, names: Sequence[str]) -> list[str]: rel/name or bare name.
- build_report(left: Path, right: Path, ignore: Sequence[str], max_depth: int | None) -> Report: dircmp(left, right, ignore=list(ignore), hide=[os.curdir, os.pardir]); per node extend only_left, only_right, diff_files, type_mismatch (from common_funny), errors (from funny_files) and same_files; every bucket is finally sorted.
- render_text(report: Report, include_same: bool) -> str: header "Comparing <left> <-> <right>"; sections in order Only in left, Only in right, Differing files, Type mismatches, Comparison errors (plus Identical files when include_same), each with a "(N)" count and two-space indented items; "No differences found." when clean; otherwise a trailing "Identical files: N (use --include-same to list them)".
- main(argv: Sequence[str] | None = None) -> int. Guard: sys.exit(main()) inside a try that catches BrokenPipeError (output piped into a command that exited early), redirects stdout to devnull and exits EXIT_ERROR.

## Behavior & Invariants
Left defaults to Path.cwd(). Either side missing or not a directory prints "error: <left|right> directory not found or not a directory: <p>" on stderr and exits 2. The default ignores are filecmp.DEFAULT_IGNORES unless --no-default-ignores, always extended by the -i names. OSError during report building prints the error and exits 2; KeyboardInterrupt prints "interrupted" and exits 130. --quiet prints nothing; --json prints the report dict indented; the default prints the text render. Exit 1 when has_differences, else 0.

## Constraints
; from __future__ import annotations. Stdlib only: argparse, dataclasses, filecmp (DEFAULT_IGNORES, dircmp), json, os, pathlib, sys, typing.
"""

from __future__ import annotations
import argparse
from dataclasses import asdict, dataclass, field
from filecmp import DEFAULT_IGNORES, dircmp
import json
import os
from pathlib import Path
import sys
from typing import Iterator, Sequence


EXIT_IDENTICAL = 0
EXIT_DIFFERENT = 1
EXIT_ERROR = 2

EPILOG = """\
examples:
  %(prog)s ../backup                     compare the current directory with ../backup
  %(prog)s ~/photos -l /sdcard/photos    compare /sdcard/photos (left) with ~/photos (right)
  %(prog)s ../old -i build -i .cache     also skip entries named exactly 'build' or '.cache'
  %(prog)s ../old --no-default-ignores   stop skipping .git, __pycache__, etc.
  %(prog)s ../old --max-depth 2          descend at most two directory levels
  %(prog)s ../old --include-same         also list identical files
  %(prog)s ../old --json > diff.json     machine-readable output
  %(prog)s ../old -q && echo same        exit status only: 0 identical, 1 different, 2 error
"""


@dataclass
class Report:
    """Flattened comparison results across the whole directory tree."""

    left: str
    right: str
    only_left: list[str] = field(default_factory=list)
    only_right: list[str] = field(default_factory=list)
    diff_files: list[str] = field(default_factory=list)
    type_mismatch: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    same_files: list[str] = field(default_factory=list)

    @property
    def has_differences(self) -> bool:
        return any((self.only_left, self.only_right, self.diff_files, self.type_mismatch, self.errors))

    def to_dict(self) -> dict:
        data = asdict(self)
        data["has_differences"] = self.has_differences
        return data


def non_negative_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected an integer, got {value!r}")
    if number < 0:
        raise argparse.ArgumentTypeError("must be zero or greater")
    return number


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="dircmp-tool",
        description="Recursively compare a directory (left) with another directory (right).",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("other", type=Path, help="right-hand directory to compare against")
    parser.add_argument(
        "-l", "--left", type=Path, default=None, help="left-hand directory (default: current working directory)"
    )
    parser.add_argument(
        "-i",
        "--ignore",
        action="append",
        default=[],
        metavar="NAME",
        help="exact file or directory name to skip (repeatable)",
    )
    parser.add_argument(
        "--no-default-ignores", action="store_true", help=f"do not skip the default names: {', '.join(DEFAULT_IGNORES)}"
    )
    parser.add_argument(
        "-d",
        "--max-depth",
        type=non_negative_int,
        default=None,
        metavar="N",
        help="maximum subdirectory depth to descend (default: unlimited)",
    )
    parser.add_argument("--include-same", action="store_true", help="list identical files in text output")

    output = parser.add_mutually_exclusive_group()
    output.add_argument("--json", action="store_true", help="print the report as JSON")
    output.add_argument(
        "-q", "--quiet", action="store_true", help="print nothing; communicate the result through the exit status"
    )

    parser.add_argument("--version", action="version", version="%(prog)s 2.0")
    return parser.parse_args(argv)


def iter_nodes(root: dircmp, max_depth: int | None) -> Iterator[tuple[str, dircmp]]:
    """Yield (relative_path, comparison) for every compared directory, parents first.

    An explicit stack avoids recursion limits on deep trees. A set of resolved
    (left, right) pairs prevents infinite loops caused by symlink cycles.
    """
    seen: set[tuple[str, str]] = {(os.path.realpath(root.left), os.path.realpath(root.right))}
    stack: list[tuple[str, dircmp, int]] = [("", root, 0)]

    while stack:
        rel, node, depth = stack.pop()
        yield rel, node

        if max_depth is not None and depth >= max_depth:
            continue

        # Reverse so that popping yields names in ascending order.
        for name, sub in sorted(node.subdirs.items(), reverse=True):
            key = (os.path.realpath(sub.left), os.path.realpath(sub.right))
            if key in seen:
                continue
            seen.add(key)
            child_rel = f"{rel}/{name}" if rel else name
            stack.append((child_rel, sub, depth + 1))


def _prefixed(rel: str, names: Sequence[str]) -> list[str]:
    return [f"{rel}/{name}" if rel else name for name in names]


def build_report(left: Path, right: Path, ignore: Sequence[str], max_depth: int | None) -> Report:
    root = dircmp(left, right, ignore=list(ignore), hide=[os.curdir, os.pardir])
    report = Report(left=str(left), right=str(right))

    for rel, node in iter_nodes(root, max_depth):
        report.only_left.extend(_prefixed(rel, node.left_only))
        report.only_right.extend(_prefixed(rel, node.right_only))
        report.diff_files.extend(_prefixed(rel, node.diff_files))
        report.type_mismatch.extend(_prefixed(rel, node.common_funny))
        report.errors.extend(_prefixed(rel, node.funny_files))
        report.same_files.extend(_prefixed(rel, node.same_files))

    for bucket in (
        report.only_left,
        report.only_right,
        report.diff_files,
        report.type_mismatch,
        report.errors,
        report.same_files,
    ):
        bucket.sort()
    return report


def render_text(report: Report, include_same: bool) -> str:
    lines = [f"Comparing {report.left} <-> {report.right}"]

    sections = [
        ("Only in left", report.only_left),
        ("Only in right", report.only_right),
        ("Differing files", report.diff_files),
        ("Type mismatches", report.type_mismatch),
        ("Comparison errors", report.errors),
    ]
    if include_same:
        sections.append(("Identical files", report.same_files))

    for title, items in sections:
        if items:
            lines.append(f"\n{title} ({len(items)}):")
            lines.extend(f"  {item}" for item in items)

    if not report.has_differences:
        lines.append("\nNo differences found.")
    if not include_same:
        lines.append(f"\nIdentical files: {len(report.same_files)} (use --include-same to list them)")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    left = args.left or Path.cwd()
    right = args.other

    for label, directory in (("left", left), ("right", right)):
        if not directory.is_dir():
            print(f"error: {label} directory not found or not a directory: {directory}", file=sys.stderr)
            return EXIT_ERROR

    ignore = [] if args.no_default_ignores else list(DEFAULT_IGNORES)
    ignore.extend(args.ignore)

    try:
        report = build_report(left, right, ignore, args.max_depth)
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_ERROR
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        return 130

    if args.quiet:
        pass
    elif args.json:
        print(json.dumps(report.to_dict(), indent=2))
    else:
        print(render_text(report, args.include_same))

    return EXIT_DIFFERENT if report.has_differences else EXIT_IDENTICAL


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BrokenPipeError:
        # Output was piped into a command that exited early, e.g. `| head`.
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, sys.stdout.fileno())
        sys.exit(EXIT_ERROR)
