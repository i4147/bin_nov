#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI tool that scans a directory tree, hashes every file with a fast exact hash and a context-triggered piecewise fuzzy hash, groups exact and fuzzy duplicates by a similarity threshold, and reports, copies, moves, or deletes those groups through three subcommands.

## Goal

fuzzy_dedup.py finds byte-identical files (xxhash xxh64 digests) and near-duplicate files (ssdeep fuzzy hashes compared with ssdeep.compare, scored 0-100). Given a root path (default: current directory), it walks files, hashes them, clusters them greedily so that every file scoring at or above the threshold against a group's seed joins that group, and then either prints a report (csv/json/similarity matrix), copies each group into a numbered output subdirectory, moves groups into numbered subdirectories, or deletes all but the first member of each group. Profiles reproduce three legacy scanners (fsim, ssdip, ssim) via preset scan options. Exit 0 on normal completion including "nothing found"; invalid thresholds abort with a message.

## Interface

CLI (description "Find and manage exact and fuzzy duplicate files."; subparsers dest "command"; each subcommand stores its runner as the "handler" default):
- scan — full pipeline with actions. Adds, via the shared argument block: positional threshold, type=int, nargs="?", default 70 ("Similarity threshold from 0 through 100."); --root (default "."), --output (default "output"); --profile choices ("fsim", "ssdip", "ssim") default "ssim"; --action choices ("copy", "move", "delete") default "copy"; --include-symlinks argparse.BooleanOptionalAction default None (tri-state: unset, --include-symlinks, --no-include-symlinks); --ignore action append default None; --min-size int default None; --max-bytes int default None; --exclude-exact store_true; --mark-on-match BooleanOptionalAction default True; --min-group-size dest min_size_for_group int default 2; --pair-report store_true; --print-exact store_true.
- report — write reports. Positional threshold (int, nargs="?", default 70); --root, --output; --format choices ("csv", "json", "matrix") default "csv"; --display store_true; --include-symlinks store_true; --ignore append default list(DEFAULT_IGNORED_DIRECTORIES); --min-size int default 0; --max-bytes int default None; --exclude-exact store_true.
- move — move groups. --root, --output, --threshold int default 60, --min-group-size int default 2, --min-size int default 0, --max-bytes int default None, --ignore append default list(DEFAULT_IGNORED_DIRECTORIES).
Exit: 0 normally; missing subcommand prints help and returns 0; out-of-range threshold raises SystemExit with "Threshold must be an integer from 0 through 100."

Module-level API:
- DEFAULT_IGNORED_DIRECTORIES: frozenset({".git", "__pycache__", "node_modules"}).
- FileHash, frozen dataclass: path: Path, exact: str, fuzzy: str.
- ScanOptions, frozen dataclass: root: Path, include_symlinks: bool, ignored_directories: frozenset[str], min_size: int, max_bytes: int or None.
- progress(values: Iterable[Path], *, total: int or None = None, description: str = "") -> Iterable[Path].
- iter_files(options: ScanOptions) -> Iterator[Path]; read_for_hash(path: Path, max_bytes: int or None) -> bytes; hash_file(path: Path, max_bytes: int or None) -> FileHash or None; hash_files(paths: Sequence[Path], *, max_bytes: int or None) -> dict[Path, FileHash].
- exact_duplicate_groups(hashes: Mapping[Path, FileHash]) -> dict[str, list[Path]].
- fuzzy_groups(hashes, threshold, *, exclude_exact_duplicates=False, mark_on_match=True, minimum_group_size=2) -> list[list[Path]].
- print_exact_duplicates(exact_groups) -> None; destination_group(output: Path, number: int, prefix: str) -> Path.
- copy_groups(groups, output: Path, *, prefix="similarity_group") -> None; move_groups(groups, output: Path, *, prefix="group", delete_rest=False) -> None.
- print_pair_report(groups, *, root: Path, hashes, threshold: int) -> None.
- write_group_report(groups, output: Path, report_format: str) -> None; score_text(score: int or str, threshold: int) -> str; write_similarity_matrix(hashes, threshold, output: Path, *, display: bool) -> None.
- make_scan_options(args, *, profile: str) -> ScanOptions.
- run_scan/run_report/run_move(args: argparse.Namespace) -> int.
- add_common_scan_arguments(parser) -> None; build_parser() -> argparse.ArgumentParser; main(argv: Sequence[str] or None = None) -> int.

## Behavior and Invariants

File discovery (iter_files): resolve the root; a nonexistent path raises FileNotFoundError "Search path does not exist: <root>". A file root is yielded directly unless it is a symlink and symlinks are excluded. A directory root is walked with os.walk, following links only when include_symlinks is true; ignored directory names are pruned from the pending list in place so their subtrees are never entered; symlinks are skipped unless included; each regular entry is yielded only when its size is at least min_size, with stat failures reported to stderr and the file skipped.

Hashing: read_for_hash reads the whole file, or only the first max_bytes when set. hash_file computes exact as xxhash.xxh64(data).hexdigest() and fuzzy as ssdeep.hash(data), returning None with a stderr message on OSError or any other exception. hash_files iterates through the progress wrapper (tqdm when available, otherwise a plain passthrough) with description "Hashing" and returns a path-to-FileHash dict, omitting failures.

Grouping: exact_duplicate_groups buckets paths by exact digest and keeps buckets with more than one member. fuzzy_groups first optionally excludes all members of exact-duplicate groups, then greedily clusters the remaining candidates in iteration order: each unmatched seed is compared (ssdeep.compare of fuzzy hashes, exceptions reported to stderr and the pair skipped) against every later unmatched candidate; scores at or above the threshold join the group. When mark_on_match is true, a file joined to any group cannot seed or join later groups; when a seed's group is smaller than minimum_group_size the group is discarded and (under mark_on_match) the seed is released. Comparison order follows the candidate list, so results are deterministic for a given walk order.

File actions: destination_group creates output/prefix_N (parents allowed, existing reused). copy_groups copies every member with shutil.copy2 into group directories under the prefix "similarity_group" (existing destinations are overwritten), printing "Copied <src> to <dir>" or a stderr failure. move_groups with delete_rest False moves every member (prefix "group"), skipping and warning on stderr when the destination already exists; with delete_rest True it instead deletes every member except the first of each group via unlink ("Deleted <path>" / stderr failure). All failures are per-file and never abort the batch.

Reports: print_exact_duplicates renders a "DUPLICATES (100% identical)" banner between rule lines with per-digest file lists (silent when empty). print_pair_report prints a "--- Fuzzy Duplicate Sets ---" header, then per group the seed path relative to the root and each other member with its recomputed ssdeep score. write_group_report: csv writes output/similar_report.csv with header Group,File and one row per file; json writes output/similar_report.json as {"group_N": [paths]} indented by 2; unknown formats raise ValueError. write_similarity_matrix writes output/similarity_matrix.csv: a header row of all file paths followed by a square matrix whose diagonal is 100 and whose off-diagonal cells hold the score only when it reaches the threshold, else an empty cell; prints where the matrix was written. With display, it prints the matrix through score_text coloring: green for 100 or at least threshold + 10, yellow for at least the threshold, red otherwise, plain when colorama is unavailable; tabulate renders a grid when installed, otherwise a fallback of pipe-joined rows with a dash rule and "." placeholders for empty cells.

Scan profiles (make_scan_options): fsim presets include_symlinks True, no ignored directories, min_size 0, no byte cap; ssdip presets symlinks excluded, no ignored directories, min_size 51 bytes, max_bytes 1 MiB; the default (ssim) excludes symlinks, ignores DEFAULT_IGNORED_DIRECTORIES, min_size 0, no cap. Explicit CLI values override the preset whenever they are not None (--ignore overrides the ignored set when provided).

Runners: run_scan validates the threshold, walks and hashes ("Found N files. Computing hashes..."), optionally prints exact groups and the pairwise report, prints "No similar files found." (exit 0) or "Found N groups of similar files.", performs the chosen action, and ends with "Processed N similarity groups.". run_report validates the threshold, hashes, clusters with minimum group size 2, and for matrix format writes the similarity matrix (returning immediately), otherwise prints "No similar files found." before writing the group report when there are no groups — an empty report file is still produced. run_move validates the threshold, always excludes symlinks, prints "Scanning for fuzzy duplicates in: <resolved root>", clusters without mark-on-match using --min-group-size, prints "No groups of similar files found that met the criteria." (exit 0) when empty, otherwise moves groups under prefix "group" and reports "Moved N files into M groups." and "Similar files have been moved to: <output>". main prints help and returns 0 when no subcommand was given, initializes colorama when available, mirrors the --min-group-size value into the min_group_size_for_group attribute, and returns the handler's integer result.

## Constraints

- First line exactly: #!/data/data/com.termux/files/usr/bin/env python
- Begin with from __future__ import annotations.
- Stdlib: argparse, collections, csv, dataclasses, hashlib, json, os, pathlib, shutil, sys, typing.
- Required third parties (hard failures with "Missing dependency: <name>. Install it with: pip install <name>" at import time): ssdeep (hash(data) -> str, compare(a, b) -> int 0-100) and xxhash (xxh64(data).hexdigest()). Optional with graceful degradation to plain output: colorama (Fore/Style/init), tabulate (tabulate(rows, headers, tablefmt="grid")), tqdm (tqdm(iterable, total, desc)).
- Keep these design decisions: frozen dataclasses for hashes and options; two-level detection (exact digest first, fuzzy second); single-threaded streaming hash loop with a progress wrapper; greedy first-match clustering with an optional matched-file blacklist; numbered group directories under one output root; per-file error resilience on stderr. Guard the entry point with if __name__ == "__main__" and raise SystemExit(main()).

## Known Issues

- The report subcommand's --include-symlinks is a plain store_true flag while scan uses the tri-state BooleanOptionalAction; report constructs ScanOptions directly from the flag. Keep both shapes as specified.
- The delete action keeps only group[0] (the walk-order first file) and unlinks the other members; it routes through move_groups(delete_rest=True).
- copy_groups overwrites same-named files in group directories; move_groups refuses. This asymmetry is intentional behavior.
"""

from __future__ import annotations
import argparse
from collections import defaultdict
import csv
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
from typing import DefaultDict, Iterable, Iterator, Mapping, Sequence


try:
    import ssdeep
except ImportError as exc:
    raise SystemExit("Missing dependency: ssdeep. Install it with: pip install ssdeep") from exc

try:
    import xxhash
except ImportError as exc:
    raise SystemExit("Missing dependency: xxhash. Install it with: pip install xxhash") from exc

try:
    from colorama import (
        Fore,
        Style,
        init as colorama_init,
    )
except ImportError:
    Fore = None
    Style = None
    colorama_init = None

try:
    from tabulate import tabulate
except ImportError:
    tabulate = None

try:
    from tqdm import tqdm
except ImportError:
    tqdm = None

DEFAULT_IGNORED_DIRECTORIES: frozenset[str] = frozenset({".git", "__pycache__", "node_modules"})


@dataclass(frozen=True)
class FileHash:
    path: Path
    exact: str
    fuzzy: str


@dataclass(frozen=True)
class ScanOptions:
    root: Path
    include_symlinks: bool
    ignored_directories: frozenset[str]
    min_size: int
    max_bytes: int | None


def progress(values: Iterable[Path], *, total: int | None = None, description: str = "") -> Iterable[Path]:
    if tqdm is None:
        return values
    return tqdm(values, total=total, desc=description)


def iter_files(options: ScanOptions) -> Iterator[Path]:
    root = options.root.resolve()

    if not root.exists():
        raise FileNotFoundError(f"Search path does not exist: {root}")

    if root.is_file():
        if options.include_symlinks or not root.is_symlink():
            yield root
        return

    for current, directories, filenames in os.walk(root, followlinks=options.include_symlinks):
        directories[:] = [name for name in directories if name not in options.ignored_directories]

        current_path = Path(current)

        for filename in filenames:
            path = current_path / filename

            if not options.include_symlinks and path.is_symlink():
                continue

            try:
                if path.stat().st_size >= options.min_size:
                    yield path
            except OSError as exc:
                print(f"Error accessing {path}: {exc}", file=sys.stderr)


def read_for_hash(path: Path, max_bytes: int | None) -> bytes:
    with path.open("rb") as file:
        if max_bytes is None:
            return file.read()
        return file.read(max_bytes)


def hash_file(path: Path, max_bytes: int | None) -> FileHash | None:
    try:
        data = read_for_hash(path, max_bytes)
        exact = xxhash.xxh64(data).hexdigest()
        fuzzy = ssdeep.hash(data)
        return FileHash(path=path, exact=exact, fuzzy=fuzzy)
    except OSError as exc:
        print(f"Error reading file {path}: {exc}", file=sys.stderr)
    except Exception as exc:
        print(f"Error hashing file {path}: {exc}", file=sys.stderr)

    return None


def hash_files(paths: Sequence[Path], *, max_bytes: int | None) -> dict[Path, FileHash]:
    result: dict[Path, FileHash] = {}

    for path in progress(paths, total=len(paths), description="Hashing"):
        hashed = hash_file(path, max_bytes)
        if hashed is not None:
            result[path] = hashed

    return result


def exact_duplicate_groups(hashes: Mapping[Path, FileHash]) -> dict[str, list[Path]]:
    groups: defaultdict[str, list[Path]] = defaultdict(list)

    for item in hashes.values():
        groups[item.exact].append(item.path)

    return {digest: paths for digest, paths in groups.items() if len(paths) > 1}


def fuzzy_groups(
    hashes: Mapping[Path, FileHash],
    threshold: int,
    *,
    exclude_exact_duplicates: bool = False,
    mark_on_match: bool = True,
    minimum_group_size: int = 2,
) -> list[list[Path]]:
    exact_groups = exact_duplicate_groups(hashes)
    excluded: set[Path] = set()

    if exclude_exact_duplicates:
        excluded = {path for paths in exact_groups.values() for path in paths}

    candidates = [path for path in hashes if path not in excluded]

    matched: set[Path] = set()
    groups: list[list[Path]] = []

    for index, first in enumerate(progress(candidates, total=len(candidates), description="Finding similarities")):
        if first in matched:
            continue

        group = [first]
        local_matches: set[Path] = {first}
        first_hash = hashes[first].fuzzy

        for other in candidates[index + 1 :]:
            if other in matched:
                continue

            try:
                score = ssdeep.compare(first_hash, hashes[other].fuzzy)
            except Exception as exc:
                print(f"Error comparing {first} and {other}: {exc}", file=sys.stderr)
                continue

            if score >= threshold:
                group.append(other)
                local_matches.add(other)
                if mark_on_match:
                    matched.add(other)

        if len(group) >= minimum_group_size:
            groups.append(group)
            matched.update(local_matches)
        elif mark_on_match:
            matched.discard(first)

    return groups


def print_exact_duplicates(exact_groups: Mapping[str, Sequence[Path]]) -> None:
    if not exact_groups:
        return

    print("=" * 40)
    print("DUPLICATES (100% identical)")

    for digest, paths in exact_groups.items():
        print(f"Hash: {digest}")
        for path in paths:
            print(f"- {path}")

    print("-" * 40)


def destination_group(output: Path, number: int, prefix: str) -> Path:
    directory = output / f"{prefix}_{number}"
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def copy_groups(groups: Sequence[Sequence[Path]], output: Path, *, prefix: str = "similarity_group") -> None:
    output.mkdir(parents=True, exist_ok=True)

    for number, group in enumerate(groups, start=1):
        directory = destination_group(output, number, prefix)

        for source in group:
            destination = directory / source.name

            try:
                shutil.copy2(source, destination)
                print(f"Copied {source} to {directory}")
            except OSError as exc:
                print(f"Failed to copy {source}: {exc}", file=sys.stderr)


def move_groups(
    groups: Sequence[Sequence[Path]], output: Path, *, prefix: str = "group", delete_rest: bool = False
) -> None:
    output.mkdir(parents=True, exist_ok=True)

    for number, group in enumerate(groups, start=1):
        directory = destination_group(output, number, prefix)

        selected = group[1:] if delete_rest else group

        for source in selected:
            if delete_rest:
                try:
                    source.unlink()
                    print(f"Deleted {source}")
                except OSError as exc:
                    print(f"Failed to delete {source}: {exc}", file=sys.stderr)
                continue

            destination = directory / source.name

            if destination.exists():
                print(f"Skipping existing destination: {destination}", file=sys.stderr)
                continue

            try:
                shutil.move(str(source), str(destination))
                print(f"Moved {source} to {directory}")
            except OSError as exc:
                print(f"Failed to move {source}: {exc}", file=sys.stderr)


def print_pair_report(
    groups: Sequence[Sequence[Path]], *, root: Path, hashes: Mapping[Path, FileHash], threshold: int
) -> None:
    print("\n--- Fuzzy Duplicate Sets ---")

    for group in groups:
        first = group[0]
        print(f"\nFile: {first.relative_to(root)}")

        for other in group[1:]:
            score = ssdeep.compare(hashes[first].fuzzy, hashes[other].fuzzy)
            print(f"- Similar: {other.relative_to(root)} (Score: {score})")


def write_group_report(groups: Sequence[Sequence[Path]], output: Path, report_format: str) -> None:
    output.mkdir(parents=True, exist_ok=True)

    if report_format == "csv":
        report_path = output / "similar_report.csv"

        with report_path.open("w", encoding="utf-8", newline="") as file:
            writer = csv.writer(file)
            writer.writerow(["Group", "File"])

            for number, group in enumerate(groups, start=1):
                for path in group:
                    writer.writerow([number, str(path)])

        print(f"CSV report written to {report_path}")
        return

    if report_format == "json":
        report_path = output / "similar_report.json"
        payload = {f"group_{number}": [str(path) for path in group] for number, group in enumerate(groups, start=1)}

        with report_path.open("w", encoding="utf-8") as file:
            json.dump(payload, file, indent=2)

        print(f"JSON report written to {report_path}")
        return

    raise ValueError(f"Unsupported report format: {report_format}")


def score_text(score: int | str, threshold: int) -> str:
    text = str(score)

    if Fore is None or Style is None:
        return text

    if score == 100 or (isinstance(score, int) and score >= threshold + 10):
        return f"{Fore.GREEN}{text}{Style.RESET_ALL}"

    if isinstance(score, int) and score >= threshold:
        return f"{Fore.YELLOW}{text}{Style.RESET_ALL}"

    return f"{Fore.RED}{text}{Style.RESET_ALL}"


def write_similarity_matrix(hashes: Mapping[Path, FileHash], threshold: int, output: Path, *, display: bool) -> None:
    output.mkdir(parents=True, exist_ok=True)
    paths = list(hashes)
    rows: list[list[str | int]] = [["File", *[str(path) for path in paths]]]

    for first in paths:
        row: list[str | int] = [str(first)]

        for second in paths:
            if first == second:
                score: int | str = 100
            else:
                value = ssdeep.compare(hashes[first].fuzzy, hashes[second].fuzzy)
                score = value if value >= threshold else ""

            row.append(score)

        rows.append(row)

    matrix_path = output / "similarity_matrix.csv"

    with matrix_path.open("w", encoding="utf-8", newline="") as file:
        csv.writer(file).writerows(rows)

    print(f"Threshold-filtered similarity matrix written to {matrix_path}")

    if not display:
        return

    display_rows = [[row[0], *[score_text(value, threshold) for value in row[1:]]] for row in rows[1:]]

    if tabulate is not None:
        print(tabulate(display_rows, headers=rows[0], tablefmt="grid"))
        return

    print("|".join(str(value) for value in rows[0]))
    print("-" * len("|".join(str(value) for value in rows[0])))

    for row in display_rows:
        print("|".join(str(value) if value else "." for value in row))


def make_scan_options(args: argparse.Namespace, *, profile: str) -> ScanOptions:
    if profile == "fsim":
        include_symlinks = True
        ignored = frozenset()
        min_size = 0
        max_bytes = None
    elif profile == "ssdip":
        include_symlinks = False
        ignored = frozenset()
        min_size = 51
        max_bytes = 1024 * 1024
    else:
        include_symlinks = False
        ignored = DEFAULT_IGNORED_DIRECTORIES
        min_size = 0
        max_bytes = None

    if args.include_symlinks is not None:
        include_symlinks = args.include_symlinks

    if args.ignore is not None:
        ignored = frozenset(args.ignore)

    if args.min_size is not None:
        min_size = args.min_size

    if args.max_bytes is not None:
        max_bytes = args.max_bytes

    return ScanOptions(
        root=Path(args.root),
        include_symlinks=include_symlinks,
        ignored_directories=ignored,
        min_size=min_size,
        max_bytes=max_bytes,
    )


def run_scan(args: argparse.Namespace) -> int:
    if not 0 <= args.threshold <= 100:
        raise SystemExit("Threshold must be an integer from 0 through 100.")

    options = make_scan_options(args, profile=args.profile)
    paths = list(iter_files(options))

    print(f"Found {len(paths)} files. Computing hashes...")
    hashes = hash_files(paths, max_bytes=options.max_bytes)

    exact_groups = exact_duplicate_groups(hashes)

    if args.print_exact:
        print_exact_duplicates(exact_groups)

    groups = fuzzy_groups(
        hashes,
        args.threshold,
        exclude_exact_duplicates=args.exclude_exact,
        mark_on_match=args.mark_on_match,
        minimum_group_size=args.min_group_size_for_group,
    )

    if args.pair_report:
        print_pair_report(groups, root=options.root.resolve(), hashes=hashes, threshold=args.threshold)

    if not groups:
        print("No similar files found.")
        return 0

    print(f"Found {len(groups)} groups of similar files.")

    if args.action == "copy":
        copy_groups(groups, Path(args.output))
    elif args.action == "move":
        move_groups(groups, Path(args.output))
    elif args.action == "delete":
        move_groups(groups, Path(args.output), delete_rest=True)

    print(f"Processed {len(groups)} similarity groups.")
    return 0


def run_report(args: argparse.Namespace) -> int:
    if not 0 <= args.threshold <= 100:
        raise SystemExit("Threshold must be an integer from 0 through 100.")

    options = ScanOptions(
        root=Path(args.root),
        include_symlinks=args.include_symlinks,
        ignored_directories=frozenset(args.ignore),
        min_size=args.min_size,
        max_bytes=args.max_bytes,
    )

    paths = list(iter_files(options))
    print(f"Found {len(paths)} files. Computing hashes...")
    hashes = hash_files(paths, max_bytes=options.max_bytes)

    groups = fuzzy_groups(hashes, args.threshold, exclude_exact_duplicates=args.exclude_exact, minimum_group_size=2)

    if args.format == "matrix":
        write_similarity_matrix(hashes, args.threshold, Path(args.output), display=args.display)
        return 0

    if not groups:
        print("No similar files found.")

    write_group_report(groups, Path(args.output), args.format)
    return 0


def run_move(args: argparse.Namespace) -> int:
    if not 0 <= args.threshold <= 100:
        raise SystemExit("Threshold must be an integer from 0 through 100.")

    options = ScanOptions(
        root=Path(args.root),
        include_symlinks=False,
        ignored_directories=frozenset(args.ignore),
        min_size=args.min_size,
        max_bytes=args.max_bytes,
    )

    paths = list(iter_files(options))
    print(f"Scanning for fuzzy duplicates in: {options.root.resolve()}")
    hashes = hash_files(paths, max_bytes=options.max_bytes)

    groups = fuzzy_groups(hashes, args.threshold, mark_on_match=False, minimum_group_size=args.min_group_size)

    if not groups:
        print("No groups of similar files found that met the criteria.")
        return 0

    move_groups(groups, Path(args.output), prefix="group")

    moved_count = sum(len(group) for group in groups)
    print(f"Moved {moved_count} files into {len(groups)} groups.")
    print(f"Similar files have been moved to: {Path(args.output)}")
    return 0


def add_common_scan_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("threshold", type=int, nargs="?", default=70, help="Similarity threshold from 0 through 100.")
    parser.add_argument("--root", default=".", help="Directory or file to scan.")
    parser.add_argument("--output", default="output", help="Output directory.")
    parser.add_argument(
        "--profile",
        choices=("fsim", "ssdip", "ssim"),
        default="ssim",
        help="Compatibility profile for the original scanners.",
    )
    parser.add_argument(
        "--action", choices=("copy", "move", "delete"), default="copy", help="Action for matched groups."
    )
    parser.add_argument(
        "--include-symlinks", action=argparse.BooleanOptionalAction, default=None, help="Include symbolic links."
    )
    parser.add_argument(
        "--ignore", action="append", default=None, help="Directory name to ignore. Repeat for multiple names."
    )
    parser.add_argument("--min-size", type=int, default=None, help="Minimum file size in bytes.")
    parser.add_argument("--max-bytes", type=int, default=None, help="Maximum number of bytes read from each file.")
    parser.add_argument("--exclude-exact", action="store_true", help="Do not fuzzy-compare byte-identical files.")
    parser.add_argument(
        "--mark-on-match",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Prevent already matched files from entering later groups.",
    )
    parser.add_argument(
        "--min-group-size",
        dest="min_size_for_group",
        type=int,
        default=2,
        help="Minimum number of files in a reported group.",
    )
    parser.add_argument("--pair-report", action="store_true", help="Print pair-wise fuzzy matches.")
    parser.add_argument("--print-exact", action="store_true", help="Print exact duplicate groups.")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Find and manage exact and fuzzy duplicate files.")
    subparsers = parser.add_subparsers(dest="command")

    scan_parser = subparsers.add_parser("scan", help="Scan, compare, and optionally copy, move, or delete groups.")
    add_common_scan_arguments(scan_parser)
    scan_parser.set_defaults(handler=run_scan, min_size_for_group=2)

    report_parser = subparsers.add_parser("report", help="Generate CSV, JSON, or matrix reports.")
    report_parser.add_argument("threshold", type=int, nargs="?", default=70)
    report_parser.add_argument("--root", default=".")
    report_parser.add_argument("--output", default="output")
    report_parser.add_argument("--format", choices=("csv", "json", "matrix"), default="csv")
    report_parser.add_argument("--display", action="store_true")
    report_parser.add_argument("--include-symlinks", action="store_true")
    report_parser.add_argument("--ignore", action="append", default=list(DEFAULT_IGNORED_DIRECTORIES))
    report_parser.add_argument("--min-size", type=int, default=0)
    report_parser.add_argument("--max-bytes", type=int, default=None)
    report_parser.add_argument("--exclude-exact", action="store_true")
    report_parser.set_defaults(handler=run_report)

    move_parser = subparsers.add_parser("move", help="Move fuzzy groups into numbered output directories.")
    move_parser.add_argument("--root", default=".")
    move_parser.add_argument("--output", default="output")
    move_parser.add_argument("--threshold", type=int, default=60)
    move_parser.add_argument("--min-group-size", type=int, default=2)
    move_parser.add_argument("--min-size", type=int, default=0)
    move_parser.add_argument("--max-bytes", type=int, default=None)
    move_parser.add_argument("--ignore", action="append", default=list(DEFAULT_IGNORED_DIRECTORIES))
    move_parser.set_defaults(handler=run_move)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if not hasattr(args, "handler"):
        parser.print_help()
        return 0

    if colorama_init is not None:
        colorama_init()

    if hasattr(args, "min_size_for_group"):
        args.min_group_size_for_group = args.min_size_for_group

    return int(args.handler(args))


if __name__ == "__main__":
    raise SystemExit(main())
