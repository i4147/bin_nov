#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI that finds identical and similar Python source files by hashing AST-normalized code and scoring pairwise similarity with a process pool, writing a JSON report and printing a rich progress display.

## Goal
Scans a directory tree for .py files (size-filtered), normalizes each file's AST (docstrings, type annotations, and bare annotations stripped, then unparsed), groups exact duplicates by SHA-256 of the normalized text, and compares remaining pairs with a composite score (half difflib SequenceMatcher ratio of normalized text, half Jaccard overlap of token sets) to surface pairs at or above a threshold. Output: similarity_report.json plus an optional console summary of the top pairs.

## Interface
Class FileMetrics: frozen dataclass with path (str, resolved), size (int), exact_hash (str), normalized_code (str), tokens (frozenset of token strings).

Functions and classes:
- CodeNormalizer(ast.NodeTransformer): drops a leading string-constant docstring from Module, ClassDef, FunctionDef, and AsyncFunctionDef bodies; clears function return annotations and all parameter annotations (positional-only, positional-or-keyword, keyword-only, vararg, kwarg); converts annotated assignments with a value into plain assignments (copying the location) and deletes value-less bare annotations. generic_visit runs before the per-node fixes.
- get_tokens(source: str) -> frozenset[str]: tokenizes with tokenize.generate_tokens over keepends lines, discarding COMMENT, NL, NEWLINE, ENDMARKER, INDENT, and DEDENT tokens; tokenize failures (TokenError, IndentationError, SyntaxError) fall back to a frozenset of whitespace-split words.
- normalize_source(source: str) -> tuple[str, frozenset[str]]: removes a leading shebang line, computes tokens, then parses with ast.parse, normalizes, fixes missing locations, and unparses with ast.unparse; unparseable sources (SyntaxError, ValueError, TypeError) keep the original shebang-stripped text.
- process_file(path_text: str) -> FileMetrics | None: reads UTF-8 with a latin-1 fallback for UnicodeDecodeError, normalizes, hashes the normalized text with SHA-256, records the resolved path and on-disk size; OSError and UnicodeError print "ERROR: Could not process PATH: EXC" to stderr and return None.
- SimilarityEngine.compute(first: FileMetrics, second: FileMetrics) -> dict: equal exact hashes short-circuit to {"similarity": 100.0, "exact": True, "metrics": {}}; otherwise SequenceMatcher(None, a, b, autojunk=True).ratio() times 100, Jaccard intersection over union times 100 (0.0 for an empty union), composite as their mean, returned as {"similarity": rounded to 2, "exact": False, "metrics": {"sequence": ..., "jaccard": ...}}.
- fast_rglob(root: Path, pattern: str, skip_dirs: set[str]) -> Iterator[Path]: recursive os.scandir generator; never follows symlinks; prunes skip_dirs directory names; yields files whose names match the pattern with fnmatchcase; per-entry and per-directory OSErrors are skipped silently.
- parse_args() -> argparse.Namespace; main() -> int.

CLI: description "Find identical and similar Python source files using the AST." with an examples epilog (RawDescriptionHelpFormatter). Flags: -d/--dir (default ".", scan root); -t/--threshold (float, default 70.0, minimum similarity percentage); -o/--output (default similarity_report.json); --min-size (int, default 0); --max-size (int, default 10 MiB, i.e. 10485760); --json-only (store_true, suppresses progress and summary); -e/--exclude (nargs="*", default .git, __pycache__, .venv, venv, node_modules, build, dist); -j/--jobs (int, default None meaning the ProcessPoolExecutor default). parse_args validates with parser.error: threshold must be 0 to 100; min-size cannot be negative; max-size must be at least min-size; jobs must be at least 1 when given. Exit codes: 0 success; 1 for a missing root directory, an unwritable report, and user abort.

## Behavior & Invariants
- main imports ProcessPoolExecutor and rich (Console, Progress with SpinnerColumn, bold-blue TextColumn, BarColumn, MofNCompleteColumn, TaskProgressColumn, TimeElapsedColumn, TimeRemainingColumn) lazily; progress renders on stderr and is disabled under --json-only.
- Non-directory root prints "Error: directory not found: ROOT" to stderr and exits 1; "Scanning ROOT..." prints unless json-only.
- File collection: fast_rglob for the pattern "*.py" with the exclusion set, keeping files whose stat size (skipping stat failures) lies within min-size and max-size inclusive; no matches prints "No matching Python files found." and exits 0.
- Phase 1 parses/normalizes every file through executor.map with a progress task advancing per result; failed files are dropped from the record list.
- Phase 2 compares every unordered pair once: identical hashes are skipped (they are already grouped); pairs whose sizes differ by more than half of the larger size are skipped without scoring; otherwise a composite score at or above the threshold produces a pair record (file_a, file_b, similarity, metrics). Each pair advances the comparison progress task.
- Report structure: metadata (timestamp as YYYY-MM-DD HH:MM:SS, files_processed count, threshold, and the fixed normalization description "ast: docstrings and annotations removed; ast.unparse output"), identical (a mapping of digest to the paths sharing it, only groups larger than one), and similar (pair records sorted by similarity descending). Written as JSON with indent 2 plus a trailing newline to the output path; write failures print "Error: could not write report: EXC" to stderr and exit 1.
- Console summary (unless json-only): "Report saved to PATH", then when similar pairs exist "Top similar pairs:" listing up to 15 entries as a right-aligned 6.2f percentage, both basenames, separated by a bidirectional arrow.
- The __main__ guard catches KeyboardInterrupt, prints "Aborted by user." to stderr, and exits 1.

## Constraints
Stdlib: argparse, ast, collections, dataclasses, difflib, fnmatch, hashlib, json, os, pathlib, sys, time, tokenize, typing; concurrent.futures imported lazily. Third-party: rich (pinned; required at runtime for the progress display). from __future__ import annotations required. Shebang: #!/data/data/com.termux/files/usr/bin/env python. Keep the two-phase pool design (map for parsing, in-process pair loop for comparison), the 50 percent size gate before scoring, and the scandir generator walk. Entry point under a __main__ guard calling SystemExit(main()).
"""

from __future__ import annotations
import argparse
import ast
from collections import defaultdict
from dataclasses import dataclass
import difflib
from fnmatch import fnmatchcase
import hashlib
import json
import os
from pathlib import Path
import sys
import time
import tokenize
from typing import Any, Iterator


@dataclass(frozen=True)
class FileMetrics:
    path: str
    size: int
    exact_hash: str
    normalized_code: str
    tokens: frozenset[str]


class CodeNormalizer(ast.NodeTransformer):
    """Remove docstrings and type annotations from a parsed Python module."""

    @staticmethod
    def _is_docstring_statement(node: ast.stmt) -> bool:
        return isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)

    def _strip_docstring(self, node: ast.AST) -> ast.AST:
        body = getattr(node, "body", None)
        if body and self._is_docstring_statement(body[0]):
            node.body = body[1:]
        return node

    def visit_Module(self, node: ast.Module) -> ast.Module:
        self.generic_visit(node)
        return self._strip_docstring(node)  # type: ignore[return-value]

    def visit_ClassDef(self, node: ast.ClassDef) -> ast.ClassDef:
        self.generic_visit(node)
        return self._strip_docstring(node)  # type: ignore[return-value]

    def visit_FunctionDef(self, node: ast.FunctionDef) -> ast.FunctionDef:
        self.generic_visit(node)
        self._strip_function_annotations(node)
        return self._strip_docstring(node)  # type: ignore[return-value]

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> ast.AsyncFunctionDef:
        self.generic_visit(node)
        self._strip_function_annotations(node)
        return self._strip_docstring(node)  # type: ignore[return-value]

    @staticmethod
    def _strip_function_annotations(node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        node.returns = None

        args = node.args
        for arg in (
            args.posonlyargs
            + args.args
            + args.kwonlyargs
            + [arg for arg in (args.vararg, args.kwarg) if arg is not None]
        ):
            arg.annotation = None

    def visit_AnnAssign(self, node: ast.AnnAssign) -> ast.AST | None:
        self.generic_visit(node)

        # `name: Type = value` becomes `name = value`.
        # A bare annotation has no runtime assignment, so it is removed.
        if node.value is None:
            return None

        assignment = ast.Assign(targets=[node.target], value=node.value, type_comment=None)
        return ast.copy_location(assignment, node)


def get_tokens(source: str) -> frozenset[str]:
    """Return source tokens, excluding comments and layout-only tokens."""
    ignored = {tokenize.COMMENT, tokenize.NL, tokenize.NEWLINE, tokenize.ENDMARKER, tokenize.INDENT, tokenize.DEDENT}

    try:
        return frozenset(
            token.string
            for token in tokenize.generate_tokens(iter(source.splitlines(keepends=True)).__next__)
            if token.type not in ignored
        )
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return frozenset(source.split())


def normalize_source(source: str) -> tuple[str, frozenset[str]]:
    lines = source.splitlines()
    if lines and lines[0].startswith("#!"):
        lines = lines[1:]
    source = "\n".join(lines)

    tokens = get_tokens(source)

    try:
        tree = ast.parse(source)
        normalized_tree = CodeNormalizer().visit(tree)
        ast.fix_missing_locations(normalized_tree)
        normalized = ast.unparse(normalized_tree)
    except (SyntaxError, ValueError, TypeError):
        # Keep the original text if it cannot be parsed or unparsed.
        normalized = source

    return normalized, tokens


def process_file(path_text: str) -> FileMetrics | None:
    path = Path(path_text)

    try:
        try:
            source = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            source = path.read_text(encoding="latin-1")

        normalized, tokens = normalize_source(source)
        digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()

        return FileMetrics(
            path=str(path.resolve()),
            size=path.stat().st_size,
            exact_hash=digest,
            normalized_code=normalized,
            tokens=tokens,
        )
    except (OSError, UnicodeError) as exc:
        print(f"ERROR: Could not process {path}: {exc}", file=sys.stderr)
        return None


class SimilarityEngine:
    @staticmethod
    def compute(first: FileMetrics, second: FileMetrics) -> dict[str, Any]:
        if first.exact_hash == second.exact_hash:
            return {"similarity": 100.0, "exact": True, "metrics": {}}

        sequence_score = (
            difflib.SequenceMatcher(None, first.normalized_code, second.normalized_code, autojunk=True).ratio() * 100
        )

        union = first.tokens | second.tokens
        jaccard_score = len(first.tokens & second.tokens) / len(union) * 100 if union else 0.0

        composite = (sequence_score + jaccard_score) / 2

        return {
            "similarity": round(composite, 2),
            "exact": False,
            "metrics": {"sequence": round(sequence_score, 2), "jaccard": round(jaccard_score, 2)},
        }


def fast_rglob(root: Path, pattern: str, skip_dirs: set[str]) -> Iterator[Path]:
    """Walk a directory tree without following symlinks."""
    try:
        with os.scandir(root) as entries:
            for entry in entries:
                try:
                    if entry.is_symlink():
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        if entry.name not in skip_dirs:
                            yield from fast_rglob(Path(entry.path), pattern, skip_dirs)
                    elif entry.is_file(follow_symlinks=False) and fnmatchcase(entry.name, pattern):
                        yield Path(entry.path)
                except OSError:
                    continue
    except OSError:
        return


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Find identical and similar Python source files using the AST.",
        epilog=(
            "Examples:\n"
            "  python sim.py --dir ./src --threshold 80 --output report.json\n"
            "  python sim.py -d . --min-size 100 --max-size 1048576 --json-only"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("-d", "--dir", default=".", help="Root directory to scan (default: current directory)")
    parser.add_argument(
        "-t", "--threshold", type=float, default=70.0, help="Minimum similarity percentage to report (default: 70)"
    )
    parser.add_argument(
        "-o", "--output", default="similarity_report.json", help="Output JSON file (default: similarity_report.json)"
    )
    parser.add_argument("--min-size", type=int, default=0, help="Minimum file size in bytes (default: 0)")
    parser.add_argument(
        "--max-size", type=int, default=10 * 1024 * 1024, help="Maximum file size in bytes (default: 10 MiB)"
    )
    parser.add_argument("--json-only", action="store_true", help="Suppress progress and summary output")
    parser.add_argument(
        "-e",
        "--exclude",
        nargs="*",
        default=[".git", "__pycache__", ".venv", "venv", "node_modules", "build", "dist"],
        help="Directory names to exclude",
    )
    parser.add_argument(
        "-j", "--jobs", type=int, default=None, help="Number of worker processes (default: ProcessPoolExecutor default)"
    )

    args = parser.parse_args()

    if not 0 <= args.threshold <= 100:
        parser.error("--threshold must be between 0 and 100")
    if args.min_size < 0:
        parser.error("--min-size cannot be negative")
    if args.max_size < args.min_size:
        parser.error("--max-size must be greater than or equal to --min-size")
    if args.jobs is not None and args.jobs < 1:
        parser.error("--jobs must be at least 1")

    return args


def main() -> int:
    from concurrent.futures import ProcessPoolExecutor
    from rich.console import Console
    from rich.progress import (
        BarColumn,
        MofNCompleteColumn,
        Progress,
        SpinnerColumn,
        TaskProgressColumn,
        TextColumn,
        TimeElapsedColumn,
        TimeRemainingColumn,
    )

    args = parse_args()
    root = Path(args.dir).resolve()

    if not root.is_dir():
        print(f"Error: directory not found: {root}", file=sys.stderr)
        return 1

    if not args.json_only:
        print(f"Scanning {root}...")

    files: list[str] = []
    for path in fast_rglob(root, "*.py", set(args.exclude)):
        try:
            size = path.stat().st_size
        except OSError:
            continue
        if args.min_size <= size <= args.max_size:
            files.append(str(path))

    if not files:
        print("No matching Python files found.")
        return 0

    progress = Progress(
        SpinnerColumn(),
        TextColumn("[bold blue]{task.description}"),
        BarColumn(),
        MofNCompleteColumn(),
        TaskProgressColumn(),
        TimeElapsedColumn(),
        TimeRemainingColumn(),
        console=Console(stderr=True),
        disable=args.json_only,
    )

    with progress:
        # ---- Phase 1: parse / normalize every file ----
        with ProcessPoolExecutor(max_workers=args.jobs) as executor:
            proc_task = progress.add_task("Processing files", total=len(files))
            results: list[FileMetrics | None] = []
            for result in executor.map(process_file, files):
                results.append(result)
                progress.update(proc_task, advance=1)

        records = [record for record in results if record is not None]

        if not args.json_only:
            progress.console.print(f"Processed {len(records)} files. Comparing normalized source...")

        identical_groups: dict[str, list[str]] = defaultdict(list)
        for record in records:
            identical_groups[record.exact_hash].append(record.path)

        similar_pairs: list[dict[str, Any]] = []

        # ---- Phase 2: O(n^2) pairwise comparison ----
        total_pairs = len(records) * (len(records) - 1) // 2
        cmp_task = progress.add_task("Comparing files", total=total_pairs)

        for i, first in enumerate(records):
            for second in records[i + 1 :]:
                if first.exact_hash != second.exact_hash:
                    largest_size = max(first.size, second.size)
                    if not (largest_size and abs(first.size - second.size) > largest_size * 0.5):
                        result = SimilarityEngine.compute(first, second)
                        if result["similarity"] >= args.threshold:
                            similar_pairs.append({
                                "file_a": first.path,
                                "file_b": second.path,
                                "similarity": result["similarity"],
                                "metrics": result["metrics"],
                            })
                progress.update(cmp_task, advance=1)

    report = {
        "metadata": {
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "files_processed": len(records),
            "threshold": args.threshold,
            "normalization": "ast: docstrings and annotations removed; ast.unparse output",
        },
        "identical": {digest: paths for digest, paths in identical_groups.items() if len(paths) > 1},
        "similar": sorted(similar_pairs, key=lambda pair: pair["similarity"], reverse=True),
    }

    try:
        output_path = Path(args.output)
        with output_path.open("w", encoding="utf-8") as output_file:
            json.dump(report, output_file, indent=2)
            output_file.write("\n")
    except OSError as exc:
        print(f"Error: could not write report: {exc}", file=sys.stderr)
        return 1

    if not args.json_only:
        print(f"Report saved to {output_path}")
        if similar_pairs:
            print("\nTop similar pairs:")
            for pair in similar_pairs[:15]:
                name_a = Path(pair["file_a"]).name
                name_b = Path(pair["file_b"]).name
                print(f"  {pair['similarity']:6.2f}%  {name_a}  ↔  {name_b}")

    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\nAborted by user.", file=sys.stderr)
        raise SystemExit(1)
