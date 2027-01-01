#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux Python CLI that recursively scans a directory for .py files, normalizes them with LibCST, and writes a JSON report grouping identical files and similar pairs above a configurable similarity threshold.

## Goal
A code-similarity analyzer for Termux/Android: given a root directory it collects Python files (default size window 0 bytes to 10 MiB), builds per-file metrics (SHA-256 of normalized source, token set, optional ssdeep and tlsh fuzzy hashes), compares every pair, and writes similarity_report.json containing identical-file groups and similar pairs sorted by descending similarity. Progress and a top-15 table are printed to the console unless quiet mode is requested.

## Interface
- Frozen dataclass FileMetrics: path (str, resolved absolute), size (int), exact_hash (str), normalized_code (str), tokens (set of str), ssdeep_hash (str or None), tlsh_hash (str or None).
- CodeNormalizer(cst.CSTTransformer) with leave hooks for Module, FunctionDef, AsyncFunctionDef, ClassDef, AnnAssign and a _strip_docstring helper; it is the normalization engine described in Behavior.
- get_tokens(code: str) -> Set[str]: tokenize with tokenize.generate_tokens; return the set of token strings excluding COMMENT, NL, NEWLINE and ENDMARKER; on any tokenizer failure return set(code.split()).
- normalize_source(code_text: str) -> tuple[str, Set[str]]: drop a leading shebang line, then return (normalized_text, tokens). Normalization parses with libcst.parse_module and applies CodeNormalizer; any parse or transform failure logs a warning and falls back to the shebang-stripped text unchanged.
- process_file(path: Path) -> Optional[FileMetrics]: read as utf-8, retry latin-1 with errors ignored on UnicodeDecodeError; compute all metrics; return None on any failure after logging an error naming the path.
- fast_rglob(root: Path, pattern: str, skip_dirs: Set[str]) -> Generator[Path]: os.scandir-based recursive walk; skip symlinks, skip directories whose name is in skip_dirs, yield files whose name case-sensitively matches the fnmatch pattern; swallow PermissionError.
- SimilarityEngine.compute(f1, f2) -> dict as specified in Behavior.
- main() with the argparse CLI below.

CLI flags: -d/--dir default "."; -t/--threshold float default 70.0; -o/--output default similarity_report.json; --min-size int default 0; --max-size int default 10485760; --json-only store_true disabling all console output; -e/--exclude nargs="*" default [.git, __pycache__, .venv, venv, node_modules, build, dist]. Exit 1 when the root directory does not exist, on KeyboardInterrupt (print an aborted notice), and on any fatal error via the logger.

## Behavior & Invariants
- Normalization removes: module, function and class docstrings (only when the first statement of the body is a plain string expression, including when it shares a physical line with other statements), return annotations, parameter annotations (sync and async), and turns annotated assignments with a value into plain assignments; bare annotations are left untouched. Output formatting is whatever LibCST codegen emits.
- exact_hash is SHA-256 of the normalized text encoded utf-8 with errors ignored. ssdeep.hash runs only when the ssdeep module is importable; tlsh.hash only when tlsh is importable and the normalized text exceeds 50 characters, with hash failures leaving None. Module booleans HAS_SSDEEP and HAS_TLSH record availability and appear in the report.
- compute: equal exact_hash short-circuits to similarity 100.0, exact True, empty metrics. Otherwise: sequence = difflib.SequenceMatcher ratio on normalized texts times 100; jaccard = intersection over union of token sets times 100 (0 when union empty); ssdeep score = float(ssdeep.compare(...)) when both hashes exist (0 on error); tlsh score = max(0, 100 minus diff/2) when both hashes exist (0 on error). Composite is the mean of sequence and jaccard plus ssdeep when positive plus tlsh when positive. Result carries similarity rounded to 2, exact False, and metrics sequence, jaccard, ssdeep, tlsh (fuzzy values None when the engine is absent).
- Pair loop is O(n^2) over processed records: skip equal exact_hash pairs; prune pairs whose size difference exceeds 50 percent of the larger size before scoring; keep pairs with similarity at or above the threshold as dicts file_a, file_b, similarity, metrics.
- Parallelism: files are processed with ProcessPoolExecutor().map over process_file (default worker count); a Rich Progress spinner and bar tracks the task (a single bulk completion update is acceptable).
- Report JSON: metadata with timestamp formatted as "%Y-%m-%d %H:%M:%S", files_processed, threshold, and fuzzy_engines {ssdeep, tlsh} booleans; identical mapping exact_hash to the path list, only for groups with more than one file; similar list sorted by similarity descending. Written with json.dump indent=2, utf-8.
- Console output (all suppressed under --json-only): scan notice, processed count, and a Rich table of the top 15 pairs showing basenames and similarity percent.
- Robustness: per-file exceptions are contained (logged, file skipped); when no files match, print a yellow notice and exit 0 without writing a report.

## Constraints
- Shebang `#!/data/data/com.termux/files/usr/bin/env python`; `from __future__ import annotations`.
- Stdlib: argparse, dataclasses, difflib, fnmatch, hashlib, io, json, os, pathlib, sys, time, tokenize, typing; concurrent.futures imported inside main.
- Third-party (pinned): libcst (parse_module, CSTTransformer, Param, Assign, SimpleString handling); rich (Console, Progress with SpinnerColumn/TextColumn/BarColumn/TaskProgressColumn, Table); loguru logger. The rich and loguru imports sit behind a try/except ImportError supplying minimal fallbacks: a Console whose print falls back to builtin print, a no-op Progress context manager (add_task returns 0, update does nothing), and a logger shim where debug is silent and error, warning and exception print lines prefixed ERROR:, WARN: and FATAL:.
- ssdeep and tlsh are optional extras imported in guarded try blocks; the tool must run without them.
- Keep the scandir-based walk (not pathlib.rglob), the O(n^2) pair loop with the size prune, and ProcessPoolExecutor for file processing.
"""

from __future__ import annotations
import argparse
from dataclasses import dataclass
import difflib
from fnmatch import fnmatchcase
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import time
from tokenize import COMMENT, ENDMARKER, NEWLINE, NL, generate_tokens
from typing import Any, Generator, Optional, Set

import libcst as cst


# Third-party dependencies
try:
    from loguru import logger
    from rich.console import Console
    from rich.progress import BarColumn, Progress, SpinnerColumn, TaskProgressColumn, TextColumn
    from rich.table import Table
except ImportError:

    class Console:
        def print(self, text, **kwargs):
            print(text)

    class Progress:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def add_task(self, desc, **kwargs):
            return 0

        def update(self, task, **kwargs):
            pass

    logger = type(
        "Logger",
        (),
        {
            "debug": lambda s, m: None,
            "error": lambda s, m: print(f"ERROR: {m}"),
            "warning": lambda s, m: print(f"WARN: {m}"),
            "exception": lambda s, m: print(f"FATAL: {m}"),
        },
    )()

try:
    import ssdeep

    HAS_SSDEEP = True
except ImportError:
    HAS_SSDEEP = False

try:
    import tlsh

    HAS_TLSH = True
except ImportError:
    HAS_TLSH = False


@dataclass(frozen=True)
class FileMetrics:
    path: str
    size: int
    exact_hash: str
    normalized_code: str
    tokens: Set[str]
    ssdeep_hash: Optional[str] = None
    tlsh_hash: Optional[str] = None


class CodeNormalizer(cst.CSTTransformer):
    """
    Uses LibCST to strip docstrings and type annotations.
    CST is preferred over AST for production robustness as it preserves
    exact source mapping and handles edge cases in Python syntax better.
    """

    def leave_Module(self, original_node: cst.Module, updated_node: cst.Module) -> cst.Module:
        return self._strip_docstring(updated_node)

    def leave_FunctionDef(self, original_node: cst.FunctionDef, updated_node: cst.FunctionDef) -> cst.FunctionDef:
        # Remove return type annotation
        node = updated_node.with_changes(returns=None)

        # Correctly handle Param objects in the params list
        new_params = []
        for param in node.params.params:
            # param is already a cst.Param object
            if isinstance(param, cst.Param):
                new_params.append(param.with_changes(annotation=None))
            else:
                new_params.append(param)

        node = node.with_changes(params=node.params.with_changes(params=new_params))
        return self._strip_docstring(node)

    def leave_AsyncFunctionDef(
        self, original_node: cst.AsyncFunctionDef, updated_node: cst.AsyncFunctionDef
    ) -> cst.AsyncFunctionDef:
        # Mirror FunctionDef logic for async functions
        node = updated_node.with_changes(returns=None)

        new_params = []
        for param in node.params.params:
            if isinstance(param, cst.Param):
                new_params.append(param.with_changes(annotation=None))
            else:
                new_params.append(param)

        node = node.with_changes(params=node.params.with_changes(params=new_params))
        return self._strip_docstring(node)

    def leave_ClassDef(self, original_node: cst.ClassDef, updated_node: cst.ClassDef) -> cst.ClassDef:
        return self._strip_docstring(updated_node)

    def leave_AnnAssign(self, original_node: cst.AnnAssign, updated_node: cst.AnnAssign) -> cst.CSTNode:
        # Convert AnnAssign (x: int = 1) to Assign (x = 1)
        if updated_node.value is not None:
            return cst.Assign(targets=[cst.AssignTarget(target=updated_node.target)], value=updated_node.value)

        # To avoid the 'default_semicolon' crash with cst.EmptyLine(),
        # we return the original node if we can't convert it,
        # or return a wrapper that the codegen handles correctly.
        # Returning the original node is the safest production path here.
        return updated_node

    def _strip_docstring(self, node: Any) -> Any:
        if not hasattr(node, "body"):
            return node

        # In LibCST, node.body is typically an IndentedBlock
        # We need to access IndentedBlock.body to get the list of statements
        block = node.body
        if isinstance(block, cst.IndentedBlock):
            statements = list(block.body)
            if statements and isinstance(statements[0], cst.SimpleStatementLine):
                # A SimpleStatementLine can contain multiple statements (separated by ;)
                # Docstrings are almost always the first statement of the first line
                first_stmt = statements[0].body[0]
                if isinstance(first_stmt, cst.Expr) and isinstance(first_stmt.value, (cst.SimpleString,)):
                    # Remove the docstring statement from the line
                    new_line_body = statements[0].body[1:]

                    if not new_line_body:
                        # If the line only contained the docstring, remove the whole line
                        statements.pop(0)
                    else:
                        # Otherwise, just remove the docstring from that line
                        statements[0] = statements[0].with_changes(body=new_line_body)

                    return node.with_changes(body=block.with_changes(body=statements))
        return node


def get_tokens(code: str) -> Set[str]:
    try:
        return {
            tok.string
            for tok in generate_tokens(io.StringIO(code).readline)
            if tok.type not in (COMMENT, NL, NEWLINE, ENDMARKER)
        }
    except Exception:
        return set(code.split())


def normalize_source(code_text: str) -> tuple[str, Set[str]]:
    lines = code_text.splitlines()
    if lines and lines[0].startswith("#!"):
        lines = lines[1:]
    clean_code = "\n".join(lines)

    tokens = get_tokens(clean_code)

    try:
        wrapper = cst.parse_module(clean_code)
        normalized_tree = wrapper.visit(CodeNormalizer())
        normalized_text = normalized_tree.code
    except Exception as e:
        logger.warning(f"LibCST Normalization failed: {e}")
        normalized_text = clean_code

    return normalized_text, tokens


def process_file(path: Path) -> Optional[FileMetrics]:
    try:
        try:
            raw_code = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            raw_code = path.read_text(encoding="latin-1", errors="ignore")

        norm_code, tokens = normalize_source(raw_code)
        exact_hash = hashlib.sha256(norm_code.encode("utf-8", errors="ignore")).hexdigest()

        sd_hash = ssdeep.hash(norm_code) if HAS_SSDEEP else None
        tl_hash = None
        if HAS_TLSH and len(norm_code) > 50:
            try:
                tl_hash = tlsh.hash(norm_code.encode("utf-8", errors="ignore"))
            except Exception:
                pass

        return FileMetrics(
            path=str(path.resolve()),
            size=path.stat().st_size,
            exact_hash=exact_hash,
            normalized_code=norm_code,
            tokens=tokens,
            ssdeep_hash=sd_hash,
            tlsh_hash=tl_hash,
        )
    except Exception as e:
        logger.error(f"Error processing {path}: {e}")
        return None


class SimilarityEngine:
    @staticmethod
    def compute(f1: FileMetrics, f2: FileMetrics) -> dict[str, Any]:
        if f1.exact_hash == f2.exact_hash:
            return {"similarity": 100.0, "exact": True, "metrics": {}}

        seq_ratio = difflib.SequenceMatcher(None, f1.normalized_code, f2.normalized_code).ratio() * 100

        intersection = len(f1.tokens & f2.tokens)
        union = len(f1.tokens | f2.tokens)
        jaccard = (intersection / union * 100) if union > 0 else 0

        ssdeep_sim = 0.0
        if HAS_SSDEEP and f1.ssdeep_hash and f2.ssdeep_hash:
            try:
                ssdeep_sim = float(ssdeep.compare(f1.ssdeep_hash, f2.ssdeep_hash))
            except Exception:
                pass

        tlsh_sim = 0.0
        if HAS_TLSH and f1.tlsh_hash and f2.tlsh_hash:
            try:
                diff = tlsh.diff(f1.tlsh_hash, f2.tlsh_hash)
                tlsh_sim = max(0.0, 100.0 - (diff / 2.0))
            except Exception:
                pass

        scores = [seq_ratio, jaccard]
        if HAS_SSDEEP and ssdeep_sim > 0:
            scores.append(ssdeep_sim)
        if HAS_TLSH and tlsh_sim > 0:
            scores.append(tlsh_sim)

        composite = sum(scores) / len(scores)

        return {
            "similarity": round(composite, 2),
            "exact": False,
            "metrics": {
                "sequence": round(seq_ratio, 2),
                "jaccard": round(jaccard, 2),
                "ssdeep": round(ssdeep_sim, 2) if HAS_SSDEEP else None,
                "tlsh": round(tlsh_sim, 2) if HAS_TLSH else None,
            },
        }


def fast_rglob(root: Path, pattern: str, skip_dirs: Set[str]) -> Generator[Path, None, None]:
    try:
        for entry in os.scandir(root):
            if entry.is_symlink():
                continue
            if entry.is_dir():
                if entry.name in skip_dirs:
                    continue
                yield from fast_rglob(Path(entry.path), pattern, skip_dirs)
            elif fnmatchcase(entry.name, pattern):
                yield Path(entry.path)
    except PermissionError:
        pass


def main():
    from concurrent.futures import ProcessPoolExecutor

    parser = argparse.ArgumentParser(
        description="Production Python Code Similarity Analyzer (LibCST Powered)",
        epilog="Example: python sim.py -d ./src -t 80 --min-size 100 -o report.json",
    )
    parser.add_argument("-d", "--dir", default=".", help="Root directory to scan")
    parser.add_argument("-t", "--threshold", type=float, default=70.0, help="Similarity threshold (0-100)")
    parser.add_argument("-o", "--output", default="similarity_report.json", help="Output JSON file")
    parser.add_argument("--min-size", type=int, default=0, help="Minimum file size in bytes")
    parser.add_argument("--max-size", type=int, default=10 * 1024 * 1024, help="Maximum file size (default 10MB)")
    parser.add_argument("--json-only", action="store_true", help="Disable console output")
    parser.add_argument(
        "-e",
        "--exclude",
        nargs="*",
        default=[".git", "__pycache__", ".venv", "venv", "node_modules", "build", "dist"],
        help="Directories to exclude",
    )

    args = parser.parse_args()
    console = Console()
    root_path = Path(args.dir).resolve()

    if not root_path.exists():
        console.print("[bold red]Error:[/bold red] Directory not found.")
        sys.exit(1)

    if not args.json_only:
        console.print(f"[cyan]Scanning {root_path}...[/cyan]")

    py_files = [
        p
        for p in fast_rglob(root_path, "*.py", set(args.exclude))
        if args.min_size <= p.stat().st_size <= args.max_size
    ]

    if not py_files:
        console.print("[yellow]No matching Python files found.[/yellow]")
        return

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TaskProgressColumn(),
        console=console,
    ) as progress:
        task = progress.add_task("Normalizing source code via LibCST...", total=len(py_files))
        with ProcessPoolExecutor() as executor:
            results = list(executor.map(process_file, py_files))
            progress.update(task, completed=len(py_files))

    records = [r for r in results if r is not None]

    if not args.json_only:
        console.print(f"[green]Processed {len(records)} files. Analyzing similarities...[/green]")

    identical_groups = {}
    similar_pairs = []

    for rec in records:
        identical_groups.setdefault(rec.exact_hash, []).append(rec.path)

    for i in range(len(records)):
        f1 = records[i]
        for j in range(i + 1, len(records)):
            f2 = records[j]
            if f1.exact_hash == f2.exact_hash:
                continue

            size_diff = abs(f1.size - f2.size)
            if size_diff > max(f1.size, f2.size) * 0.5:
                continue

            res = SimilarityEngine.compute(f1, f2)
            if res["similarity"] >= args.threshold:
                similar_pairs.append({
                    "file_a": f1.path,
                    "file_b": f2.path,
                    "similarity": res["similarity"],
                    "metrics": res["metrics"],
                })

    report = {
        "metadata": {
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "files_processed": len(records),
            "threshold": args.threshold,
            "fuzzy_engines": {"ssdeep": HAS_SSDEEP, "tlsh": HAS_TLSH},
        },
        "identical": {h: paths for h, paths in identical_groups.items() if len(paths) > 1},
        "similar": sorted(similar_pairs, key=lambda x: x["similarity"], reverse=True),
    }

    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    if not args.json_only:
        console.print(f"[bold green]Report saved to {args.output}[/bold green]")
        if similar_pairs:
            table = Table(title="Top Similar Pairs", header_style="bold magenta")
            table.add_column("File A")
            table.add_column("File B")
            table.add_column("Similarity", justify="right")
            for p in similar_pairs[:15]:
                table.add_row(Path(p["file_a"]).name, Path(p["file_b"]).name, f"{p['similarity']}%")
            console.print(table)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nAborted by user.")
        sys.exit(1)
    except Exception as e:
        logger.exception(f"Fatal error: {e}")
        sys.exit(1)
