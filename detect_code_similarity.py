#!/data/data/com.termux/files/usr/bin/env python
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
