#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement benchrmc.py, a benchmark harness that measures the throughput of the rmc3 comment and docstring stripper on a tree of Python files without touching the originals.

## Goal
Discover Python files under a given path, copy them into a temporary directory, run the rmc3 transform pipeline over the copies with multiple workers, and print files processed, bytes, elapsed seconds, and throughput in files per second and MiB per second plus the error count.

## Interface
- main() -> int: the whole benchmark; returns 2 when any file errored, else 0.
Script entry: run main() and exit with its integer return.
argparse: no explicit prog; one positional path, nargs ?, type Path, default Path.cwd().

## Behavior and Invariants
- Discover sources via rmc3 (imported as sc): sc.discover([path]) returns the file list; an empty result calls parser.error with the message no Python files found (exit 2).
- Options: sc.Options with strip_comments, strip_docstrings, strip_all, and remove_module_docstring all true and dry_run false.
- Inside a tempfile.TemporaryDirectory, copy every source with shutil.copyfile to a destination named by its zero-based index plus the original suffix, preserving order.
- Time only the transform loop with time.perf_counter: results are [sc.process_file(copy, options) for each copy]. A result's error attribute is None on success.
- Totals: error count from non-None errors; byte total from the copies' read_bytes lengths; rates are totals divided by elapsed time, infinite when elapsed time is zero.
- Output, exactly two lines: files=<n> bytes=<total> seconds=<elapsed with three decimals>, then throughput=<rate with one decimal> files/s, <mib rate with one decimal> MiB/s, errors=<count>.
- The temporary directory (and thus all copies) is removed on exit.

## Constraints
Shebang: Termux env python; from __future__ import annotations first. Stdlib: argparse, pathlib, shutil, tempfile, time. External pinned: rmc3 exposing discover, Options (keyword fields as listed), and process_file(file, options) returning an object with an error attribute.

## Spec Gaps
None.
"""

from __future__ import annotations
import argparse
from pathlib import Path
import shutil
import tempfile
import time

import rmc3 as sc


def main() -> int:

    parser = argparse.ArgumentParser()
    parser.add_argument("path", nargs="?", type=Path, default=Path.cwd())
    args = parser.parse_args()
    sources = list(sc.discover([args.path]))
    if not sources:
        parser.error("no Python files found")
    options = sc.Options(
        strip_comments=True, strip_docstrings=True, strip_all=True, remove_module_docstring=True, dry_run=False
    )
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        copies = []
        for number, source in enumerate(sources):
            destination = root / f"{number}{source.suffix}"
            shutil.copyfile(source, destination)
            copies.append(destination)
        started = time.perf_counter()
        results = [sc.process_file(copy, options) for copy in copies]
        elapsed = time.perf_counter() - started
    errors = sum(result.error is not None for result in results)
    total_bytes = sum(len(c.read_bytes()) for c in copies)
    rate = len(results) / elapsed if elapsed else float("inf")
    mib_rate = total_bytes / (1024 * 1024) / elapsed if elapsed else float("inf")
    print(f"files={len(results)} bytes={total_bytes} seconds={elapsed:.3f}")
    print(f"throughput={rate:.1f} files/s, {mib_rate:.1f} MiB/s, errors={errors}")
    return 2 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
