#!/data/data/com.termux/files/usr/bin/env python
"""
find_repeated_texts.py

Detect repeated multiline texts (blocks of more than N lines, N = sys.argv[1])
in text-based files under the current directory ('.'), recursively.

Repeated blocks are saved to 'repeated_texts.txt', separated by 3 blank lines.

Usage:
    python find_repeated_texts.py <N> [output_file]

Requirements:
    pip install binaryornot
"""

import hashlib
import os
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

from dh import is_binary, TEXT_EXT

OUTPUT_NAME = "repeated_texts.txt"


def read_text_lines(path: Path):
    """Return the file's lines as a list of strings (without newline chars), or None."""
    try:
        data = path.read_bytes()
    except OSError:
        return None
    for encoding in ("utf-8", "latin-1"):
        try:
            text = data.decode(encoding)
            return text.splitlines()
        except UnicodeDecodeError:
            continue
    return None


def collect_candidate_files(root: Path):
    """Yield candidate text files under root, skipping binary files."""
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        if path.name == OUTPUT_NAME:
            continue  # never scan our own output
        suffix = path.suffix.lower()
        if suffix and suffix not in TEXT_EXT:
            try:
                if is_binary(str(path)):
                    continue
            except OSError:
                continue
        yield path


def scan_hashes(args):
    """Pass 1: return the list of window hashes found in one file."""
    path_str, window = args
    path = Path(path_str)
    lines = read_text_lines(path)
    if not lines or len(lines) <= window:
        return path_str, []
    hashes = []
    for i in range(len(lines) - window):
        block = "\n".join(lines[i:i + window])
        hashes.append(hashlib.sha256(block.encode("utf-8", "replace")).hexdigest())
    return path_str, hashes


def scan_blocks(args):
    """Pass 2: return merged repeated blocks (with text) from one file."""
    path_str, window, repeated = args
    path = Path(path_str)
    lines = read_text_lines(path)
    if not lines or len(lines) <= window:
        return []

    # collect start offsets per repeated hash in this file
    starts_by_hash = defaultdict(list)
    for i in range(len(lines) - window):
        block = "\n".join(lines[i:i + window])
        h = hashlib.sha256(block.encode("utf-8", "replace")).hexdigest()
        if h in repeated:
            starts_by_hash[h].append(i)

    blocks = []
    for starts in starts_by_hash.values():
        starts.sort()
        # merge consecutive windows into maximal blocks
        run_start = prev = starts[0]
        for s in starts[1:] + [None]:
            if s is not None and s == prev + 1:
                prev = s
                continue
            end = prev + window  # exclusive line index of merged block
            text = "\n".join(lines[run_start:end])
            blocks.append((path_str, run_start + 1, end, text))
            if s is not None:
                run_start = prev = s
    return blocks


def main():
    if len(sys.argv) < 2:
        sys.exit(f"Usage: python {Path(sys.argv[0]).name} <N> [output_file]")
    try:
        n = int(sys.argv[1])
    except ValueError:
        sys.exit(f"Error: N must be an integer, got {sys.argv[1]!r}")
    if n < 1:
        sys.exit("Error: N must be >= 1")
    window = n + 1  # "more than N lines" -> blocks of N+1 lines
    out_path = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(OUTPUT_NAME)

    root = Path(".")
    files = sorted(collect_candidate_files(root))
    if not files:
        print("No text files found.")
        return

    max_workers = min(32, (os.cpu_count() or 2) + 4)
    print(f"Scanning {len(files)} text files (blocks of > {n} lines) "
          f"with {max_workers} workers...")

    # ---- pass 1: count window hashes across all files ----
    counts = Counter()
    done = 0
    with ProcessPoolExecutor(max_workers=max_workers) as pool:
        futures = [pool.submit(scan_hashes, (str(f), window)) for f in files]
        for fut in as_completed(futures):
            try:
                _, hashes = fut.result()
                counts.update(hashes)
            except Exception as exc:  # keep going on individual failures
                print(f"\n[warn] scan failed: {exc}", file=sys.stderr)
            done += 1
            print(f"\rProgress: {done}/{len(files)} files "
                  f"({done * 100 // len(files)}%)", end="", flush=True)
    print()

    repeated = {h for h, c in counts.items() if c >= 2}
    if not repeated:
        print("No repeated multiline texts found.")
        out_path.write_text("", encoding="utf-8")
        return

    # ---- pass 2: extract merged blocks only from repeated hashes ----
    records = []
    done = 0
    with ProcessPoolExecutor(max_workers=max_workers) as pool:
        futures = [pool.submit(scan_blocks, (str(f), window, repeated)) for f in files]
        for fut in as_completed(futures):
            try:
                records.extend(fut.result())
            except Exception as exc:
                print(f"\n[warn] extraction failed: {exc}", file=sys.stderr)
            done += 1
            print(f"\rProgress: {done}/{len(files)} files "
                  f"({done * 100 // len(files)}%)", end="", flush=True)
    print()

    if not records:
        print("No repeated multiline texts found.")
        out_path.write_text("", encoding="utf-8")
        return

    # ---- dedupe: drop blocks that overlap an already-kept range in the same file
    records.sort(key=lambda r: (r[0], r[1]))
    kept = []
    covered = defaultdict(list)  # path -> list of (start, end) line ranges (1-based)
    for path_str, start, end, text in records:
        if any(start <= e and end >= s for s, e in covered[path_str]):
            continue
        covered[path_str].append((start, end))
        kept.append((path_str, start, end, text))

    # ---- write output: blocks separated by 3 blank lines ----
    sep = "\n" * 3
    parts = [
        f"--- {path_str} : lines {start}-{end} ---\n{text}"
        for path_str, start, end, text in kept
    ]
    out_path.write_text(sep.join(parts) + "\n", encoding="utf-8")
    print(f"Found {len(kept)} repeated text block(s). Saved to: {out_path}")


if __name__ == "__main__":
    main()
