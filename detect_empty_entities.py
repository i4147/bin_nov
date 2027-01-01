#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a LibCST-based Termux CLI that scans Python files for empty classes, functions, and stub bodies, reports them as text or JSON, and can move them into a sink file while removing them from the originals using a process pool.

## Goal
A Termux/Android command-line tool that finds "empty" Python entities (classes, top-level functions, methods, nested functions whose body is only pass, a docstring, an Ellipsis stub, or a NotImplementedError raise) in .py files under the current working directory, and can optionally relocate each match into a single output file (default empty.py) while deleting it from the source file, losslessly and atomically. Inputs: CLI flags only (the scan root is always the process CWD). Outputs: human-readable log lines via loguru on stderr, optional JSON match list on stdout, and modified files in --move mode. Exit codes: 0 normally, 1 when a dry run found matches, argparse's 2 on usage errors.

## Interface
`from __future__ import annotations` required. Module-level API:
- DEFAULT_EXCLUDED_DIRS: frozenset[str] of .git, .hg, .svn, .venv, venv, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, build, dist.
- @dataclass(frozen=True) EmptyEntityMatch with fields file_path: str, kind: str, name: str, line: int, source_code: str, where kind is "class", "function", or "method"; method to_dict(self) -> dict[str, object] returning exactly the keys file, kind, name, line (source_code omitted).
- @dataclass(frozen=True) ScanOptions with fields include_ellipsis: bool, include_not_implemented: bool, include_nested: bool, include_decorated: bool, kinds: frozenset[str]. Both dataclasses must stay frozen (picklable for the process pool).
- configure_logging(*, verbose: bool, quiet: bool, json_output: bool) -> None: removes all loguru sinks and adds one stderr sink with enqueue=True (multiprocess-safe); sink level is ERROR when json_output, WARNING when quiet, DEBUG when verbose, otherwise INFO; format includes HH:mm:ss time, a 7-wide level, and the process name.
- EmptyEntityCollector(cst.CSTVisitor) with METADATA_DEPENDENCIES = (cst.metadata.PositionProvider,); __init__(rel_path: str, module: cst.Module, options: ScanOptions); collects matches into .matches: list[EmptyEntityMatch], using PositionProvider start lines and module.code_for_node(node).strip() as source_code.
- EmptyEntityRemover(cst.CSTTransformer) with __init__(options: ScanOptions); removes eligible entities via cst.RemoveFromParent and counts them in .removed_count.
- discover_files(root: Path, *, recursive: bool, excluded_file: Path, excluded_dirs: frozenset[str]) -> list[Path].
- inspect_file(task: tuple[Path, Path, ScanOptions]) -> list[EmptyEntityMatch]; remove_from_file(task: tuple[Path, Path, ScanOptions]) -> int; both are top-level worker functions (must stay picklable).
- write_output_file(output_path: Path, base_dir: Path, matches: list[EmptyEntityMatch], *, deduplicate: bool = True) -> int.
- _parse_kinds(kind_arg: str, include_nested: bool) -> frozenset[str]; parse_args() -> argparse.Namespace; main() -> int; is_empty_body(body: cst.BaseSuite, options: ScanOptions) -> bool.
Entry: `if __name__ == "__main__": raise SystemExit(main())`.

CLI contract (prog default, description "Detect and optionally move empty classes, functions, and stubs using LibCST."): -m/--move (store_true) move matches into the output file; -o/--output (Path, default empty.py) destination; -r/--recursive (store_true) recurse under CWD; -e/--exclude-dir (append, metavar DIR, repeatable) extra excluded directory names; -d/--dry-run with alias -c/--check (dest dry_run, store_true) report without modifying and exit 1 if any match; -k/--kind choices all|class|function|method default all; -i/--include-ellipsis (store_true) count `...` bodies as empty; -I/--include-not-implemented (store_true) count NotImplementedError raises as empty; -n/--include-nested (store_true) include nested classes, inner functions, and methods; -N/--include-decorated (store_true) include decorated entities; -O/--no-dedup (store_true) allow duplicate blocks across repeated --move runs; -j/--json (dest json_output, store_true) print matches as JSON to stdout; -v/--verbose (store_true with default True, so verbose is on unless quiet or json overrides the level); -q/--quiet (store_true); -w/--workers (int, default None meaning CPU count).

## Behavior and Invariants
Empty-body definition (is_empty_body): for an indented block, statements that are only blank lines are ignored; an all-blank block is NOT empty; a block is empty when it contains exactly one statement that is a docstring (a standalone string literal, including concatenated strings) or a terminal empty statement (bare pass, Ellipsis when enabled, raise NotImplementedError when enabled), or exactly two statements where the first is a docstring and the second is terminal. For a one-line suite (SimpleStatementSuite) the body is empty only when it holds exactly one small statement that is pass, a bare string, an enabled Ellipsis, or an enabled NotImplementedError raise (bare Name or Name(...) call form). Anything else is non-empty. Helper predicates exist for each case; keep them separate.
Classification: an entity is top-level when class and function depth are both zero. Classes are kind "class" when "class" is in kinds; nested classes only when include_nested. Top-level functions are kind "function" when "function" is in kinds. A method (class depth exactly 1, function depth 0) is kind "method" when include_nested and kinds contains "method" or "function". Inner functions (function depth above 0) are kind "function" when include_nested and "function" is in kinds. Entities with any decorators are skipped unless include_decorated. The collector and the remover must apply identical eligibility rules and the same depth-tracking scheme.
Discovery: non-recursive mode scans only immediate *.py files of the root, sorted; recursive mode walks with os.walk, pruning in place every hidden directory (leading dot), every name in excluded_dirs, and resolved absolute excluded candidates, with sorted directory and file names for determinism. The output file (resolved against CWD when relative) is always excluded from scanning.
Parallelism: file work runs in a ProcessPoolExecutor with max_workers from -w (None means default CPU count); inspect_file is mapped in submission order and results are concatenated in file order. The move phase runs a second pool over the deduplicated set of touched files (sorted), mapped to remove_from_file.
Move semantics: each moved block is the line "# From {rel_path}:{line} ({kind})" followed by the entity source; rel paths are resolved-relative POSIX strings (fall back to the absolute POSIX path when not under base). write_output_file reads existing content, skips a match when deduplicate is on and either its raw source_code or its full block already occurs in the output file, joins blocks with three newlines plus a trailing newline, and when appending normalizes the separator (two trailing newlines add none, one adds a blank line, none adds two). The combined text must parse as valid Python before writing; writing goes through dh.atomic_write(target, content, encoding="utf-8", newline="") which is atomic (temp file plus rename) with an in-place fallback on restricted filesystems. remove_from_file re-parses and rewrites a file only when at least one entity was removed, re-validates the updated code parses, then atomic-writes; it returns the removed count.
Reporting: JSON mode prints json.dumps of to_dict dicts with indent=2 (the no-files early return prints a compact empty list). Text mode logs a per-match line "  - {file}:{line} [{kind}]: {name}" and a final count. Dry run exits 1 when any match was found; JSON parse failures or unreadable files are not caught and abort the run with a traceback.
Loguru is imported inside functions (configure_logging, workers) so child processes configure their own sinks.

## Constraints
Stdlib: argparse, collections.abc, dataclasses, json, os, pathlib, sys, typing, concurrent.futures (imported inside main). Third-party pinned: libcst (parse_module, MetadataWrapper with PositionProvider, CSTVisitor/CSTTransformer, RemoveFromPass-parent sentinel RemoveFromParent, node types SimpleString, ConcatenatedString, Ellipsis, Raise, Pass, Expr, SimpleStatementLine, SimpleStatementSuite, IndentedBlock, EmptyLine, ClassDef, FunctionDef, Decorator, Name, Call), loguru logger, and dh.atomic_write as described. Required shebang `#!/data/data/com.termux/files/usr/bin/env python` and `from __future__ import annotations`. Keep the visitor/transformer with explicit depth counters, frozen dataclasses, and the two-phase scan-then-remove pool design.
"""

from __future__ import annotations
import argparse
from collections.abc import Sequence
from dataclasses import dataclass
import json
import os
from pathlib import Path
import sys
from typing import TYPE_CHECKING

from dh import atomic_write
import libcst as cst


DEFAULT_EXCLUDED_DIRS: frozenset[str] = frozenset({
    ".git",
    ".hg",
    ".svn",
    ".venv",
    "venv",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".tox",
    "build",
    "dist",
})


@dataclass(frozen=True)
class EmptyEntityMatch:
    file_path: str
    kind: str  # "class", "function", or "method"
    name: str
    line: int
    source_code: str

    def to_dict(self) -> dict[str, object]:
        return {"file": self.file_path, "kind": self.kind, "name": self.name, "line": self.line}


@dataclass(frozen=True)
class ScanOptions:
    include_ellipsis: bool
    include_not_implemented: bool
    include_nested: bool
    include_decorated: bool
    kinds: frozenset[str]


def configure_logging(*, verbose: bool, quiet: bool, json_output: bool) -> None:
    """Configure loguru with multiprocess-safe enqueueing."""

    from loguru import logger

    logger.remove()
    if json_output:
        level = "ERROR"
    elif quiet:
        level = "WARNING"
    elif verbose:
        level = "DEBUG"
    else:
        level = "INFO"

    logger.add(
        sys.stderr,
        level=level,
        enqueue=True,
        format=(
            "<green>{time:HH:mm:ss}</green> | <level>{level: <7}</level> | "
            "<cyan>{process.name}</cyan> - <level>{message}</level>"
        ),
    )


def _to_relpath(path: Path, base: Path) -> str:
    """Return a clean POSIX-style relative path string from base."""
    try:
        return path.resolve().relative_to(base.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def _atomic_write_text(target: Path, content: str, encoding: str = "utf-8") -> None:
    """Write text atomically, falling back to an in-place write on restricted filesystems."""

    atomic_write(target, content, encoding=encoding, newline="")


def _is_string_expr(expr: cst.BaseExpression) -> bool:
    """Return True if an expression is a string or concatenated string literal."""
    return isinstance(expr, (cst.SimpleString, cst.ConcatenatedString))


def _is_docstring_stmt(stmt: cst.BaseStatement) -> bool:
    """Return True if a statement is a standalone string literal expression."""
    if not isinstance(stmt, cst.SimpleStatementLine) or len(stmt.body) != 1:
        return False
    expr_stmt = stmt.body[0]
    return isinstance(expr_stmt, cst.Expr) and _is_string_expr(expr_stmt.value)


def _is_pass_stmt(stmt: cst.BaseStatement) -> bool:
    """Return True if a statement is a standalone `pass`."""
    return isinstance(stmt, cst.SimpleStatementLine) and len(stmt.body) == 1 and isinstance(stmt.body[0], cst.Pass)


def _is_ellipsis_stmt(stmt: cst.BaseStatement, enabled: bool) -> bool:
    """Return True if enabled and a statement is a standalone `...`."""
    if not enabled:
        return False
    if not isinstance(stmt, cst.SimpleStatementLine) or len(stmt.body) != 1:
        return False
    expr_stmt = stmt.body[0]
    return isinstance(expr_stmt, cst.Expr) and isinstance(expr_stmt.value, cst.Ellipsis)


def _is_not_implemented_stmt(stmt: cst.BaseStatement, enabled: bool) -> bool:
    """Return True if enabled and a statement is `raise NotImplementedError...`."""
    if not enabled:
        return False
    if not isinstance(stmt, cst.SimpleStatementLine) or len(stmt.body) != 1:
        return False
    raise_stmt = stmt.body[0]
    if not isinstance(raise_stmt, cst.Raise) or raise_stmt.exc is None:
        return False

    exc = raise_stmt.exc
    target: cst.BaseExpression | None = None
    if isinstance(exc, cst.Name):
        target = exc
    elif isinstance(exc, cst.Call) and isinstance(exc.func, cst.Name):
        target = exc.func

    return target is not None and target.value == "NotImplementedError"


def _is_empty_small_stmt(stmt: cst.BaseSmallStatement, options: ScanOptions) -> bool:
    """Check a single small statement inside a simple suite."""
    if isinstance(stmt, cst.Pass):
        return True
    if isinstance(stmt, cst.Expr) and _is_string_expr(stmt.value):
        return True
    if options.include_ellipsis and isinstance(stmt, cst.Expr) and isinstance(stmt.value, cst.Ellipsis):
        return True
    if options.include_not_implemented and isinstance(stmt, cst.Raise) and stmt.exc is not None:
        exc = stmt.exc
        target = (
            exc
            if isinstance(exc, cst.Name)
            else (exc.func if isinstance(exc, cst.Call) and isinstance(exc.func, cst.Name) else None)
        )
        return target is not None and target.value == "NotImplementedError"
    return False


def _is_terminal_empty_stmt(stmt: cst.BaseStatement, options: ScanOptions) -> bool:
    """Return True if a statement counts as an empty/stub body statement."""
    return (
        _is_pass_stmt(stmt)
        or _is_ellipsis_stmt(stmt, options.include_ellipsis)
        or _is_not_implemented_stmt(stmt, options.include_not_implemented)
    )


def is_empty_body(body: cst.BaseSuite, options: ScanOptions) -> bool:
    """Return True if a block/suite contains only empty/stub statements or docstrings."""
    if isinstance(body, cst.IndentedBlock):
        stmts = [s for s in body.body if not isinstance(s, cst.EmptyLine)]
        if not stmts:
            return False
        if len(stmts) == 1:
            return _is_docstring_stmt(stmts[0]) or _is_terminal_empty_stmt(stmts[0], options)
        if len(stmts) == 2:
            return _is_docstring_stmt(stmts[0]) and _is_terminal_empty_stmt(stmts[1], options)
        return False

    if isinstance(body, cst.SimpleStatementSuite):
        return len(body.body) == 1 and _is_empty_small_stmt(body.body[0], options)

    return False


class EmptyEntityCollector(cst.CSTVisitor):
    """Collects empty classes, functions, and (optionally) methods in a module."""

    METADATA_DEPENDENCIES = (cst.metadata.PositionProvider,)

    def __init__(self, rel_path: str, module: cst.Module, options: ScanOptions) -> None:
        self.rel_path = rel_path
        self.module = module
        self.options = options
        self.matches: list[EmptyEntityMatch] = []
        self._class_depth = 0
        self._func_depth = 0

    def _line_of(self, node: cst.CSTNode) -> int:
        pos = self.get_metadata(cst.metadata.PositionProvider, node)
        return int(pos.start.line)

    def _should_skip_decorated(self, decorators: Sequence[cst.Decorator]) -> bool:
        return not self.options.include_decorated and len(decorators) > 0

    def visit_ClassDef(self, node: cst.ClassDef) -> bool:
        if not self._should_skip_decorated(node.decorators):
            is_top_level = self._class_depth == 0 and self._func_depth == 0
            is_nested_allowed = self.options.include_nested and not is_top_level
            if (is_top_level or is_nested_allowed) and "class" in self.options.kinds:
                if is_empty_body(node.body, self.options):
                    self.matches.append(
                        EmptyEntityMatch(
                            file_path=self.rel_path,
                            kind="class",
                            name=node.name.value,
                            line=self._line_of(node),
                            source_code=self.module.code_for_node(node).strip(),
                        )
                    )
        self._class_depth += 1
        return True

    def leave_ClassDef(self, original_node: cst.ClassDef) -> None:
        self._class_depth -= 1

    def visit_FunctionDef(self, node: cst.FunctionDef) -> bool:
        if not self._should_skip_decorated(node.decorators):
            is_top_level = self._class_depth == 0 and self._func_depth == 0
            is_class_method = self._class_depth == 1 and self._func_depth == 0
            is_nested_func = self._func_depth > 0

            matched_kind: str | None = None
            if is_top_level and "function" in self.options.kinds:
                matched_kind = "function"
            elif self.options.include_nested:
                if is_class_method and ("method" in self.options.kinds or "function" in self.options.kinds):
                    matched_kind = "method"
                elif is_nested_func and "function" in self.options.kinds:
                    matched_kind = "function"

            if matched_kind is not None and is_empty_body(node.body, self.options):
                self.matches.append(
                    EmptyEntityMatch(
                        file_path=self.rel_path,
                        kind=matched_kind,
                        name=node.name.value,
                        line=self._line_of(node),
                        source_code=self.module.code_for_node(node).strip(),
                    )
                )
        self._func_depth += 1
        return True

    def leave_FunctionDef(self, original_node: cst.FunctionDef) -> None:
        self._func_depth -= 1


class EmptyEntityRemover(cst.CSTTransformer):
    """Removes matching empty classes, functions, and (optionally) methods."""

    def __init__(self, options: ScanOptions) -> None:
        self.options = options
        self._class_depth = 0
        self._func_depth = 0
        self.removed_count = 0

    def _should_skip_decorated(self, decorators: Sequence[cst.Decorator]) -> bool:
        return not self.options.include_decorated and len(decorators) > 0

    def visit_ClassDef(self, node: cst.ClassDef) -> bool:
        self._class_depth += 1
        return True

    def leave_ClassDef(
        self, original_node: cst.ClassDef, updated_node: cst.ClassDef
    ) -> cst.ClassDef | cst.RemovalSentinel:
        self._class_depth -= 1
        if self._should_skip_decorated(original_node.decorators):
            return updated_node
        is_top_level = self._class_depth == 0 and self._func_depth == 0
        is_nested_allowed = self.options.include_nested and not is_top_level
        if (
            (is_top_level or is_nested_allowed)
            and "class" in self.options.kinds
            and is_empty_body(original_node.body, self.options)
        ):
            self.removed_count += 1
            return cst.RemoveFromParent()
        return updated_node

    def visit_FunctionDef(self, node: cst.FunctionDef) -> bool:
        self._func_depth += 1
        return True

    def leave_FunctionDef(
        self, original_node: cst.FunctionDef, updated_node: cst.FunctionDef
    ) -> cst.FunctionDef | cst.RemovalSentinel:
        self._func_depth -= 1
        if self._should_skip_decorated(original_node.decorators):
            return updated_node

        is_top_level = self._class_depth == 0 and self._func_depth == 0
        is_class_method = self._class_depth == 1 and self._func_depth == 0
        is_nested_func = self._func_depth > 0

        eligible = (is_top_level and "function" in self.options.kinds) or (
            self.options.include_nested
            and (
                (is_class_method and ("method" in self.options.kinds or "function" in self.options.kinds))
                or (is_nested_func and "function" in self.options.kinds)
            )
        )
        if eligible and is_empty_body(original_node.body, self.options):
            self.removed_count += 1
            return cst.RemoveFromParent()
        return updated_node


def discover_files(root: Path, *, recursive: bool, excluded_file: Path, excluded_dirs: frozenset[str]) -> list[Path]:
    """Discover .py files in root (non-recursively or recursively)."""

    resolved_excluded_file = excluded_file.resolve()
    resolved_excluded_dirs = {
        (root / d).resolve() if not Path(d).is_absolute() else Path(d).resolve() for d in excluded_dirs
    }

    if not recursive:
        return sorted(p for p in root.glob("*.py") if p.is_file() and p.resolve() != resolved_excluded_file)

    results: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        current_dir = Path(dirpath).resolve()
        # Prune excluded or hidden directories in-place
        kept_dirs: list[str] = []
        for d in sorted(dirnames):
            candidate = (current_dir / d).resolve()
            if d.startswith(".") or d in excluded_dirs or candidate in resolved_excluded_dirs:
                continue
            kept_dirs.append(d)
        dirnames[:] = kept_dirs

        for fname in sorted(filenames):
            if fname.endswith(".py"):
                fpath = Path(dirpath) / fname
                if fpath.is_file() and fpath.resolve() != resolved_excluded_file:
                    results.append(fpath)
    return results


def inspect_file(task: tuple[Path, Path, ScanOptions]) -> list[EmptyEntityMatch]:
    """Parse a single .py file with LibCST and log progress + found entity counts."""

    from loguru import logger

    file_path, base_dir, options = task
    rel_path = _to_relpath(file_path, base_dir)
    logger.debug(f"Processing file: {rel_path}")

    source = file_path.read_text(encoding="utf-8")
    module = cst.parse_module(source)
    wrapper = cst.metadata.MetadataWrapper(module)
    collector = EmptyEntityCollector(rel_path, module, options)
    wrapper.visit(collector)

    found_count = len(collector.matches)
    logger.info(f"Processed {rel_path}: found {found_count} empty entity/entities")
    return collector.matches


def remove_from_file(task: tuple[Path, Path, ScanOptions]) -> int:
    """Remove matching empty classes/functions/methods from a file in place."""

    from loguru import logger

    file_path, base_dir, options = task
    rel_path = _to_relpath(file_path, base_dir)
    logger.debug(f"Removing empty entities from: {rel_path}")

    source = file_path.read_text(encoding="utf-8")
    module = cst.parse_module(source)
    remover = EmptyEntityRemover(options)
    updated_module = module.visit(remover)
    if remover.removed_count > 0:
        # Verify CST output parses cleanly before writing
        cst.parse_module(updated_module.code)
        _atomic_write_text(file_path, updated_module.code)
        logger.info(f"Removed {remover.removed_count} entity/entities from {rel_path}")
    return remover.removed_count


def _format_block(match: EmptyEntityMatch) -> str:
    header = f"# From {match.file_path}:{match.line} ({match.kind})"
    return f"{header}\n{match.source_code}"


def write_output_file(
    output_path: Path, base_dir: Path, matches: list[EmptyEntityMatch], *, deduplicate: bool = True
) -> int:
    """Write or append moved entities to the output file, optionally skipping duplicates."""

    from loguru import logger

    existing = output_path.read_text(encoding="utf-8") if output_path.exists() else ""

    blocks_to_add: list[str] = []
    for match in matches:
        block = _format_block(match)
        if deduplicate and (match.source_code in existing or block in existing):
            logger.debug(f"Skipping duplicate entity {match.name} in {_to_relpath(output_path, base_dir)}")
            continue
        blocks_to_add.append(block)

    if not blocks_to_add:
        logger.info(f"No new unique entities to append to {_to_relpath(output_path, base_dir)}")
        return 0

    new_chunk = "\n\n\n".join(blocks_to_add) + "\n"
    if existing:
        if existing.endswith("\n\n"):
            sep = ""
        elif existing.endswith("\n"):
            sep = "\n"
        else:
            sep = "\n\n"
        combined = existing + sep + new_chunk
    else:
        combined = new_chunk

    cst.parse_module(combined)
    _atomic_write_text(output_path, combined)
    logger.info(f"Wrote {len(blocks_to_add)} entity/entities to {_to_relpath(output_path, base_dir)}")
    return len(blocks_to_add)


def _parse_kinds(kind_arg: str, include_nested: bool) -> frozenset[str]:
    if kind_arg == "all":
        base = {"class", "function"}
        if include_nested:
            base.add("method")
        return frozenset(base)
    return frozenset({kind_arg})


def parse_args() -> argparse.Namespace:

    parser = argparse.ArgumentParser(
        description="Detect and optionally move empty classes, functions, and stubs using LibCST."
    )
    parser.add_argument(
        "-m",
        "--move",
        action="store_true",
        help="Move detected empty entities into the output file (default: ./empty.py).",
    )
    parser.add_argument(
        "-o", "--output", type=Path, default=Path("empty.py"), help="Destination file for --move (default: empty.py)."
    )
    parser.add_argument("-r", "--recursive", action="store_true", help="Recursively scan subdirectories under '.'.")
    parser.add_argument(
        "-e",
        "--exclude-dir",
        action="append",
        default=[],
        metavar="DIR",
        help="Additional directory name to exclude during recursive scan (repeatable).",
    )
    parser.add_argument(
        "-d",
        "--dry-run",
        "-c",
        "--check",
        dest="dry_run",
        action="store_true",
        help="Report matches without modifying files; exit with code 1 if any are found.",
    )
    parser.add_argument(
        "-k",
        "--kind",
        choices=("all", "class", "function", "method"),
        default="all",
        help="Entity kind to detect (default: all).",
    )
    parser.add_argument(
        "-i", "--include-ellipsis", action="store_true", help="Treat `...` (Ellipsis) bodies as empty/stub bodies."
    )
    parser.add_argument(
        "-I",
        "--include-not-implemented",
        action="store_true",
        help="Treat `raise NotImplementedError...` bodies as empty/stub bodies.",
    )
    parser.add_argument(
        "-n",
        "--include-nested",
        action="store_true",
        help="Include nested classes, inner functions, and class methods.",
    )
    parser.add_argument(
        "-N",
        "--include-decorated",
        action="store_true",
        help="Include decorated classes/functions/methods (e.g., @abstractmethod, @overload).",
    )
    parser.add_argument(
        "-O",
        "--no-dedup",
        action="store_true",
        help="Allow appending duplicate blocks to the output file on repeated --move runs.",
    )
    parser.add_argument(
        "-j", "--json", action="store_true", dest="json_output", help="Emit detected matches as JSON to stdout."
    )
    parser.add_argument(
        "-v", "--verbose", action="store_true", default=True, help="Enable verbose debug logging (default: True)."
    )
    parser.add_argument(
        "-q", "--quiet", action="store_true", help="Quiet mode: only warnings/errors on stderr and minimal output."
    )
    parser.add_argument(
        "-w", "--workers", type=int, default=None, help="Number of worker processes (defaults to CPU count)."
    )
    return parser.parse_args()


def main() -> int:

    from concurrent.futures import ProcessPoolExecutor
    from loguru import logger

    args = parse_args()
    configure_logging(verbose=args.verbose, quiet=args.quiet, json_output=args.json_output)

    cwd = Path.cwd()
    output_target = (cwd / args.output).resolve() if not args.output.is_absolute() else args.output.resolve()
    excluded_dirs = DEFAULT_EXCLUDED_DIRS | set(args.exclude_dir)

    options = ScanOptions(
        include_ellipsis=args.include_ellipsis,
        include_not_implemented=args.include_not_implemented,
        include_nested=args.include_nested,
        include_decorated=args.include_decorated,
        kinds=_parse_kinds(args.kind, args.include_nested),
    )

    py_files = discover_files(cwd, recursive=args.recursive, excluded_file=output_target, excluded_dirs=excluded_dirs)

    if not py_files:
        logger.warning("No .py files found in '.'")
        if args.json_output:
            print(json.dumps([]))
        return 0

    logger.info(f"Scanning {len(py_files)} file(s) in '.'")
    tasks = [(path, cwd, options) for path in py_files]

    all_matches: list[EmptyEntityMatch] = []
    with ProcessPoolExecutor(max_workers=args.workers) as executor:
        for file_matches in executor.map(inspect_file, tasks):
            all_matches.extend(file_matches)

    if args.json_output:
        print(json.dumps([m.to_dict() for m in all_matches], indent=2))
    elif not args.quiet:
        if not all_matches:
            logger.info("No empty classes or functions found.")
        else:
            logger.success(f"Found {len(all_matches)} total empty entity/entities:")
            for match in all_matches:
                logger.info(f"  - {match.file_path}:{match.line} [{match.kind}]: {match.name}")

    if all_matches and args.move and not args.dry_run:
        write_output_file(output_target, cwd, all_matches, deduplicate=not args.no_dedup)
        files_to_clean = sorted({(cwd / m.file_path, cwd, options) for m in all_matches})
        with ProcessPoolExecutor(max_workers=args.workers) as executor:
            list(executor.map(remove_from_file, files_to_clean))
        rel_out = _to_relpath(output_target, cwd)
        logger.success(f"Moved {len(all_matches)} entity/entities to {rel_out}.")

    logger.complete()

    if args.dry_run and all_matches:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
