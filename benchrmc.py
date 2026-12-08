#!/data/data/com.termux/files/usr/bin/env python

"""
Benchmark the comment/docstring stripper of rmc3 on a tree of Python files. Copies the discovered sources into a temporary directory, runs the rmc3 transform pipeline over the copies with MAX_WORKERS processes and prints files/s, MiB/s and the error count, so the throughput of the cleaner can be measured without touching the originals.

Usage:
    benchrmc [PATH]

Positional arguments:
    path

Examples:
    $ benchrmc ~/code/bin

Command-line script:
    run python benchrmc.py or the benchrmc command.

"""

from __future__ import annotations


def main() -> int:
    import argparse
    import shutil
    import tempfile
    import time
    from pathlib import Path

    from dh import MAX_WORKERS

    import rmc3 as sc

    parser = argparse.ArgumentParser()
    parser.add_argument("path", nargs="?", type=Path, default=Path.cwd())
    args = parser.parse_args()
    sources = list(sc.discover([args.path]))
    if not sources:
        parser.error("no Python files found")
    options = sc.Options(
        strip_comments=True,
        strip_docstrings=True,
        strip_all=True,
        remove_module_docstring=True,
        dry_run=False,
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
