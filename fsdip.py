#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a fuzzy near-duplicate file finder that hashes files with ssdeep-style fuzzy hashes, groups similar files, and produces group copies, CSV/JSON reports, or a colored similarity matrix.

## Goal
Scan a directory tree, compute a fuzzy hash per file, and report files whose pairwise similarity score meets a user-supplied threshold. Four modes: copy similar files into per-group folders (originals kept), write a CSV group report, write a JSON group report, or write and print a threshold-filtered similarity matrix. Runs on Termux; the output directory is excluded from scanning so reruns stay clean.

## Interface
- Constants: MAX_MATRIX_PRINT = 50; EPILOG, a multi-line help block rendered verbatim:
examples:
  %(prog)s 80
  %(prog)s 70 csv
  %(prog)s 90 json --path ~/Photos --output ~/Reports
  %(prog)s 60 matrix --path ./docs
  %(prog)s 85 copy --dry-run

modes:
  copy    copy similar files into output/group_N (originals are kept)
  csv     write similar_report.csv
  json    write similar_report.json
  matrix  write similarity_matrix.csv and print a colored grid
- collect_files(root: Path, exclude: Path) -> list[Path]; hash_files(files: list[Path]) -> dict[Path, str]; find_groups(hashes: dict[Path, str], threshold: int) -> list[list[Path]]; copy_groups(groups: list[list[Path]], out_dir: Path, dry_run: bool) -> None; write_csv_report(groups: list[list[Path]], out_dir: Path) -> None; write_json_report(groups: list[list[Path]], out_dir: Path) -> None; build_matrix(hashes: dict[Path, str], threshold: int) -> tuple[list[Path], list[list]]; write_matrix_csv(names: list[Path], grid: list[list], out_dir: Path) -> None; colorize(score, threshold: int) -> str; print_matrix(names: list[Path], grid: list[list], threshold: int) -> None; parse_args(argv: list[str] | None) -> argparse.Namespace; main(argv: list[str] | None = None) -> int.
- CLI (description "Find near-duplicate files using fuzzy (ssdeep-style) hashes.", RawDescriptionHelpFormatter with EPILOG): positional threshold (int, "similarity score 0-100 (higher is stricter)"); positional mode (nargs "?", default "copy", choices copy/csv/json/matrix); --path (Path, default "."); --output (Path, default "output"); --dry-run (store_true, copy mode prints planned copies only). Threshold outside 0..100 -> parser.error("threshold must be between 0 and 100").
- Exit codes: 1 when the scan root is not a directory; otherwise 0 (including when no similar files are found). Module flags HAS_TABULATE / HAS_COLOR record optional-dependency availability.

## Behavior & Invariants
- Root and output are expanduser().resolve()d. collect_files walks with os.walk and prunes any subdirectory whose resolved path equals the output directory, so previous results are never re-hashed. After collection print "Found {n} files. Computing hashes...".
- hash_files uses ppdeep.hash_from_file; per-file failures print "Skipping {path}: {exc}" and are omitted, as are empty digests.
- find_groups: one greedy pass in file order; each unassigned file seeds a group and captures every later unassigned file with ppdeep.compare(first, other) >= threshold; only groups with two or more members are kept, in discovery order.
- copy mode: for group number N, target out_dir/group_N (created with parents); member k is copied with shutil.copy2 to "{k}_{original name}" so same-named files do not collide; OSError prints "Failed to copy {path}: {exc}"; --dry-run prints "[dry-run] {src} -> {dst}" and creates nothing; on success print "Copied groups to '{out_dir}'.".
- csv mode: similar_report.csv, utf-8 with newline translation disabled, header Group,File then one row per member. json mode: object mapping "group_N" to lists of path strings, indent 2. Both print where they were written.
- matrix mode: names in hash order; diagonal is 100; each unordered pair is computed once via compare and stored symmetrically only when >= threshold, otherwise the cell holds the empty string. similarity_matrix.csv has a header row of all names plus one row per file. The grid prints through tabulate (tablefmt "grid") when available, else as pipe-separated rows over a dashed separator; labels are "i:filename" and column headers are indices. colorize: empty cell -> "."; plain text without colorama; otherwise green when 100 or >= threshold + 10, yellow when >= threshold, red below. More than MAX_MATRIX_PRINT files -> CSV only plus "Matrix has {n} files; too large to print. See the CSV.".
- "Comparing files..." prints before grouping or matrix building. With no groups: "No similar files found." and return 0; otherwise "Found {n} groups of similar files." and the output directory is created (parents allowed) before any mode writes.

## Constraints
- Shebang: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations required.
- Stdlib: argparse, csv, json, os, pathlib, shutil.
- Third-party: ppdeep (hash_from_file(path: str) -> str; compare(a: str, b: str) -> int similarity 0-100) is required; tabulate (tabulate(rows, headers=..., tablefmt="grid")) and colorama (Fore, Style, init(autoreset=True)) are optional with graceful degradation.
"""

from __future__ import annotations
import argparse
import csv
import json
import os
from pathlib import Path
import shutil


try:
    from tabulate import tabulate

    HAS_TABULATE = True
except ImportError:
    HAS_TABULATE = False

try:
    from colorama import Fore, Style, init

    init(autoreset=True)
    HAS_COLOR = True
except ImportError:
    HAS_COLOR = False

MAX_MATRIX_PRINT = 50  # larger matrices are written to CSV but not printed

EPILOG = """examples:
  %(prog)s 80
  %(prog)s 70 csv
  %(prog)s 90 json --path ~/Photos --output ~/Reports
  %(prog)s 60 matrix --path ./docs
  %(prog)s 85 copy --dry-run

modes:
  copy    copy similar files into output/group_N (originals are kept)
  csv     write similar_report.csv
  json    write similar_report.json
  matrix  write similarity_matrix.csv and print a colored grid
"""


def collect_files(root: Path, exclude: Path) -> list[Path]:
    """Recursively list files under root, skipping the output directory."""
    files: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        current = Path(dirpath).resolve()
        # Prune the output directory so reruns don't hash previous results.
        dirnames[:] = [d for d in dirnames if (current / d).resolve() != exclude]
        files.extend(Path(dirpath, name) for name in filenames)
    return files


def hash_files(files: list[Path]) -> dict[Path, str]:
    """Compute a fuzzy hash for each file, skipping unreadable or empty ones."""
    from ppdeep import hash_from_file

    hashes: dict[Path, str] = {}
    for path in files:
        try:
            digest = hash_from_file(str(path))
        except Exception as exc:
            print(f"Skipping {path}: {exc}")
            continue
        if digest:
            hashes[path] = digest
    return hashes


def find_groups(hashes: dict[Path, str], threshold: int) -> list[list[Path]]:
    """Greedily group files whose pairwise score meets the threshold."""
    from ppdeep import compare

    paths = list(hashes)
    assigned: set[Path] = set()
    groups: list[list[Path]] = []
    for i, first in enumerate(paths):
        if first in assigned:
            continue
        group = [first]
        assigned.add(first)
        for second in paths[i + 1 :]:
            if second in assigned:
                continue
            if compare(hashes[first], hashes[second]) >= threshold:
                group.append(second)
                assigned.add(second)
        if len(group) > 1:
            groups.append(group)
    return groups


def copy_groups(groups: list[list[Path]], out_dir: Path, dry_run: bool) -> None:
    """Copy each group into its own folder, prefixing names to avoid collisions."""
    for group_no, group in enumerate(groups, start=1):
        target = out_dir / f"group_{group_no}"
        if not dry_run:
            target.mkdir(parents=True, exist_ok=True)
        for index, path in enumerate(group, start=1):
            destination = target / f"{index}_{path.name}"
            if dry_run:
                print(f"[dry-run] {path} -> {destination}")
                continue
            try:
                shutil.copy2(path, destination)
            except OSError as exc:
                print(f"Failed to copy {path}: {exc}")
    if not dry_run:
        print(f"Copied groups to '{out_dir}'.")


def write_csv_report(groups: list[list[Path]], out_dir: Path) -> None:
    report = out_dir / "similar_report.csv"
    with report.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["Group", "File"])
        for group_no, group in enumerate(groups, start=1):
            for path in group:
                writer.writerow([group_no, str(path)])
    print(f"CSV report written to {report}")


def write_json_report(groups: list[list[Path]], out_dir: Path) -> None:
    report = out_dir / "similar_report.json"
    data = {f"group_{n}": [str(p) for p in group] for n, group in enumerate(groups, start=1)}
    with report.open("w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2)
    print(f"JSON report written to {report}")


def build_matrix(hashes: dict[Path, str], threshold: int) -> tuple[list[Path], list[list]]:
    """Build a symmetric score grid, computing each pair only once."""
    from ppdeep import compare

    names = list(hashes)
    size = len(names)
    grid: list[list] = [[""] * size for _ in range(size)]
    for i in range(size):
        grid[i][i] = 100
        for j in range(i + 1, size):
            score = compare(hashes[names[i]], hashes[names[j]])
            if score >= threshold:
                grid[i][j] = grid[j][i] = score
    return names, grid


def write_matrix_csv(names: list[Path], grid: list[list], out_dir: Path) -> None:
    report = out_dir / "similarity_matrix.csv"
    with report.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["File", *map(str, names)])
        for name, row in zip(names, grid):
            writer.writerow([str(name), *row])
    print(f"Threshold-filtered similarity matrix written to {report}")


def colorize(score, threshold: int) -> str:
    if score == "":
        return "."
    text = str(score)
    if not HAS_COLOR:
        return text
    if score == 100 or score >= threshold + 10:
        color = Fore.GREEN
    elif score >= threshold:
        color = Fore.YELLOW
    else:
        color = Fore.RED
    return color + text + Style.RESET_ALL


def print_matrix(names: list[Path], grid: list[list], threshold: int) -> None:
    labels = [f"{i}:{p.name}" for i, p in enumerate(names)]
    headers = ["file", *[str(i) for i in range(len(names))]]
    rows = [[label, *[colorize(v, threshold) for v in row]] for label, row in zip(labels, grid)]
    if HAS_TABULATE:
        print(tabulate(rows, headers=headers, tablefmt="grid"))
    else:
        print(" | ".join(headers))
        print("-" * len(" | ".join(headers)))
        for row in rows:
            print(" | ".join(row))


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Find near-duplicate files using fuzzy (ssdeep-style) hashes.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("threshold", type=int, help="similarity score 0-100 (higher is stricter)")
    parser.add_argument(
        "mode",
        nargs="?",
        default="copy",
        choices=["copy", "csv", "json", "matrix"],
        help="what to produce (default: copy)",
    )
    parser.add_argument("--path", type=Path, default=Path("."), help="directory to scan (default: current)")
    parser.add_argument("--output", type=Path, default=Path("output"), help="where groups and reports go")
    parser.add_argument("--dry-run", action="store_true", help="copy mode: print planned copies only")
    args = parser.parse_args(argv)
    if not 0 <= args.threshold <= 100:
        parser.error("threshold must be between 0 and 100")
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    root = args.path.expanduser().resolve()
    out_dir = args.output.expanduser().resolve()
    if not root.is_dir():
        print(f"Not a directory: {root}")
        return 1

    files = collect_files(root, out_dir)
    print(f"Found {len(files)} files. Computing hashes...")
    hashes = hash_files(files)

    if args.mode == "matrix":
        out_dir.mkdir(parents=True, exist_ok=True)
        print("Comparing files...")
        names, grid = build_matrix(hashes, args.threshold)
        write_matrix_csv(names, grid, out_dir)
        if len(names) <= MAX_MATRIX_PRINT:
            print_matrix(names, grid, args.threshold)
        else:
            print(f"Matrix has {len(names)} files; too large to print. See the CSV.")
        return 0

    print("Comparing files...")
    groups = find_groups(hashes, args.threshold)
    if not groups:
        print("No similar files found.")
        return 0
    print(f"Found {len(groups)} groups of similar files.")

    out_dir.mkdir(parents=True, exist_ok=True)
    if args.mode == "copy":
        copy_groups(groups, out_dir, args.dry_run)
    elif args.mode == "csv":
        write_csv_report(groups, out_dir)
    elif args.mode == "json":
        write_json_report(groups, out_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
