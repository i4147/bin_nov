#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI utility that strips comments and docstrings from Python source files and from the .py members of .whl wheel archives, rewriting files in place only when something changed, with a dry-run mode, an 8-process worker pool, and a per-file report plus summary.

## Goal

Given a file or directory (default: current directory), discover every .py file and .whl archive (skipping cache, venv, and build directories), remove inline comments and function/async/class docstrings while preserving shebangs, encoding declarations, type/noqa/pragma/pylint comments, and the original formatting (never reformat via ast.unparse), then report per-file results and totals. Module-level docstrings are preserved unless --remove-module-docstring is given. Wheel archives are processed by rewriting them in place only when at least one member would change. Exit 0 when no errors occurred, 1 otherwise (including when nothing was found).

## Interface

CLI (description "Strip comments and docstrings from Python source files"; RawDescriptionHelpFormatter with an Examples epilog):
- positional path, nargs="?", default "." — file or directory to process.
- --remove-module-docstring, store_true — also strip module-level docstrings (preserved by default).
- --dry-run, store_true — show what would change without modifying files.
Exit status: 0 when stats.errors == 0, else 1.

Module-level API:
- _RGLIB_SKIP_DIRS — set of directory names the low-level walker skips (.git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle).
- SKIP_DIRS: frozenset used by discovery — {".git", "__pycache__", ".mypy_cache", ".ruff_cache", ".pytest_cache", ".venv", "venv", "lazy", ".env", "node_modules"}.
- POOL_SIZE = 8.
- rglob(root, pattern="*", skip_dirs=None) -> list[Path].
- _remove_docstrings_from_source(source: str, remove_module_docstring: bool) -> tuple[str, int].
- process_single_file(path: Path, remove_module_docstring: bool = False, dry_run: bool = False) -> FileResult.
- process_wheel_file(wheel_path: Path, remove_module_docstring: bool = False, dry_run: bool = False) -> list[FileResult].
- _worker_process_file(args: tuple[Path, bool, bool]) -> FileResult.
- discover_files(start_path: str) -> tuple[list[Path], list[Path]] — (python files, wheel files).
- print_header(python_count: int, wheel_count: int) -> None; print_results(stats: ProcessingStats, base_dir: Path) -> None; print_summary(stats: ProcessingStats) -> None; _accumulate_result(stats: ProcessingStats, result: FileResult) -> None.
- main() -> int.
- class CommentRemover: __init__(self, source: str) -> None; remove_comments() -> str; _process_line(line: str) -> tuple[str, int]; static _is_shebang/_is_encoding_declaration/_is_type_comment/_strip_inline_comment.
- class DocstringRemover(ast.NodeTransformer): __init__(self, remove_module_docstring: bool = False) -> None; visit_FunctionDef, visit_AsyncFunctionDef, visit_ClassDef, visit_Module; static _has_docstring(node) -> bool, _is_module_level(node) -> bool.
- Dataclasses: FileResult(path: str, is_error: bool = False, error_message: str = "", comments_removed: int = 0, docstrings_removed: int = 0, is_wheel_member: bool = False); ProcessingStats(total_files: int = 0, changed_files: int = 0, comments_removed: int = 0, docstrings_removed: int = 0, errors: int = 0, results: list[FileResult] = factory list).

## Behavior and Invariants

Discovery (discover_files): resolve the start path; missing paths log "Path not found: ..." and yield two empty lists. A file start is classified by exact suffix (.py or .whl, case-sensitive), anything else ignored. A directory start is walked top-down with pathlib, pruning directories named in SKIP_DIRS in place so skipped subtrees are never entered, and every entry classified by suffix into the two lists.

Low-level walk (rglob): an os.scandir-based replacement for Path.rglob. It recurses below root, never follows symlinks (symlinked files and directories are skipped entirely), skips directory names in skip_dirs (default _RGLIB_SKIP_DIRS), and collects entries whose names match the fnmatch pattern case-sensitively. Scandir OSError silences that subtree. A pattern containing a slash delegates to Path.rglob. Used inside wheel processing.

Comment removal (CommentRemover): operates line by line on the split source. Lines that are a shebang (start with "#!"), an encoding declaration (a "#" comment containing "coding:" or "coding=" with a charset), or carry "# type:", "# noqa", "# pragma", or "# pylint" comments pass through untouched. All other lines go through a character scanner that tracks single/double-quoted strings and triple-quoted blocks and truncates the line at the first "#" outside any string, then right-strips trailing whitespace. A line left with real code and a removed comment counts as one removed comment; a line that was entirely a comment becomes an empty line (line count is preserved) and does NOT increment the counter. remove_comments rejoins with newlines.

Docstring removal (_remove_docstrings_from_source): parse the source; a SyntaxError returns the source untouched with count 0. Collect the physical line ranges (start through end line) of the first-statement string docstring of the module (only when the flag is set) and of every FunctionDef, AsyncFunctionDef, and ClassDef. Delete exactly those lines from the split source; the returned count is the number of physical lines removed. The result must parse: re-parse the stripped text and, where a definition lost its entire body, insert a "pass" statement line at that definition's indentation (four spaces deeper than the def/class line; a fully emptied module gets a top-level "pass"). Return the final text and the count.

Single file (process_single_file): read as UTF-8 ignoring errors, strip comments, strip docstrings, then validate the result with ast.parse — a failure returns an error FileResult "Validation error: <e>" without writing. When the processed text differs from the original and not in dry-run, write it via a temp file (mkstemp in the target's directory, prefix ".tmp.", suffix ".py") moved over the target with shutil.move, removing the temp file on failure; write failures return "Write error: <e>". Dry-run reports the same counts but never writes.

Wheels (process_wheel_file): extract the archive into a temporary directory, then for every *.py member found by rglob: probe with a dry-run pass first, and only when the probe shows changes run the real processing (honoring the caller's dry-run), so untouched members are not rewritten. Member results are reported as "<wheel name>::<relative path>" with is_wheel_member True. When any member changed and not in dry-run, rebuild the wheel as ZIP_DEFLATED from all extracted files (preserving member paths), writing to "<wheel name>.tmp" and moving it over the original. Archive-level exceptions produce a single error FileResult "Wheel processing error: <e>".

The DocstringRemover AST transformer must exist with these semantics: for each FunctionDef, AsyncFunctionDef, and ClassDef whose first body statement is a string constant, drop it (inserting ast.Pass when the body becomes empty) and count it; visit_Module drops the module docstring only when the flag is set; _is_module_level reports False (non-module nodes are never exempted by the flag branch in visit_FunctionDef).

Orchestration (main): wheels are processed sequentially; .py files are processed through multiprocessing.Pool(POOL_SIZE) with one apply_async per task of (path, remove_module_docstring, dry_run), collecting results in submission order and printing "  Processed: x/y" every 10 completions plus a final "  Processed: y/y". Accumulation (_accumulate_result): append the result; errors increment the error counter; results with either count positive count as one changed file and add their counts to the totals (total_files is fixed at discovery time). Header line "Found: N Python files, M wheel files". Reporting (print_results): results sorted by path; errors via the logger as "✗ <path>" plus "  Error: <msg>"; unchanged files print "○ <path> (no change)"; changed files print "✓ <path> (<n> comment(s), <m> docstring(s) removed)" with correct singular/plural. Summary inside "=" * 40 rules: total files, files changed, total comments removed, total docstrings removed, and an "  Errors: N" line only when errors exist. When discovery finds nothing, log "No Python files found" and return 1.

## Constraints

- First line exactly: #!/data/data/com.termux/files/usr/bin/env python
- Begin with from __future__ import annotations.
- Stdlib: argparse, ast, dataclasses, fnmatch, os, pathlib, re, shutil, tempfile, typing; zipfile, multiprocessing.Pool, and loguru are imported locally where used (discover_files, print_results, main, process_wheel_file).
- Third party: loguru only (logger.error for error-level messages; plain print for normal output).
- Keep these design decisions: dataclasses for FileResult and ProcessingStats; line-based comment stripping with an escape-aware string scanner (no tokenize); line-range docstring deletion to preserve formatting instead of ast.unparse; temp-file-plus-move for atomic file replacement; extraction-based wheel rewriting only when changed; os.scandir-based rglob to avoid symlinked trees; Pool.apply_async with POOL_SIZE = 8. Guard the entry point with if __name__ == "__main__" and raise SystemExit(main()).

## Known Issues

- In the original, pass-statement insertion after docstring removal sits behind a successful re-parse, so a definition whose body was only a docstring produces text that no longer parses; the original then returns that broken text, which the caller rejects with a "Validation error" instead of healing it. The specified behavior inserts the pass line so the final source always parses.
- The DocstringRemover transformer is defined but never called by the processing pipeline (the line-based remover runs instead); keep it as part of the API with the specified semantics.
- visit_FunctionDef's module-level exemption branch is dead because _is_module_level always returns False; keep the method and its constant result.
"""

from __future__ import annotations
import argparse
import ast
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
import os
from pathlib import Path
import re
import shutil
import tempfile
from typing import Final


_RGLIB_SKIP_DIRS = {
    ".git",
    ".hg",
    ".svn",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".tox",
    ".nox",
    ".venv",
    "venv",
    "env",
    ".env",
    "node_modules",
    "site-packages",
    "dist",
    "build",
    "target",
    ".idea",
    ".vscode",
    ".cache",
    "__pypackages__",
    ".gradle",
}


def rglob(root, pattern="*", skip_dirs=None):
    """Path.rglob replacement built on os.scandir.

    Recursively matches `pattern` (fnmatch syntax) below `root`, skipping
    symlinked files and directories and common heavy directories (.git,
    __pycache__, node_modules, venvs, caches, ...). Never follows symlinks.
    """
    if skip_dirs is None:
        skip_dirs = _RGLIB_SKIP_DIRS
    root = Path(root)
    if "/" in pattern:
        # slashed patterns: delegate to pathlib (rare; equivalent semantics)
        return root.rglob(pattern)
    out = []

    def _walk(base):
        try:
            with os.scandir(base) as it:
                entries = list(it)
        except OSError:
            return
        for entry in entries:
            if entry.is_symlink():
                continue
            if entry.is_dir(follow_symlinks=False) and entry.name not in skip_dirs:
                _walk(entry.path)
            if fnmatchcase(entry.name, pattern):
                out.append(Path(entry.path))

    _walk(str(root))
    return out


SKIP_DIRS: Final[frozenset[str]] = frozenset({
    ".git",
    "__pycache__",
    ".mypy_cache",
    ".ruff_cache",
    ".pytest_cache",
    ".venv",
    "venv",
    "lazy",
    ".env",
    "node_modules",
})

POOL_SIZE: Final[int] = 8


@dataclass
class FileResult:
    path: str
    is_error: bool = False
    error_message: str = ""
    comments_removed: int = 0
    docstrings_removed: int = 0
    is_wheel_member: bool = False


@dataclass
class ProcessingStats:
    total_files: int = 0
    changed_files: int = 0
    comments_removed: int = 0
    docstrings_removed: int = 0
    errors: int = 0
    results: list[FileResult] = field(default_factory=list)


class CommentRemover:
    def __init__(self, source: str) -> None:
        self.source: str = source
        self.lines: list[str] = source.split("\n")
        self.comments_removed: int = 0

    def remove_comments(self) -> str:
        result_lines: list[str] = []
        for line in self.lines:
            processed_line, removed = self._process_line(line)
            result_lines.append(processed_line)
            self.comments_removed += removed
        return "\n".join(result_lines)

    def _process_line(self, line: str) -> tuple[str, int]:
        if self._is_shebang(line):
            return (line, 0)
        if self._is_encoding_declaration(line):
            return (line, 0)
        if self._is_type_comment(line):
            return (line, 0)
        processed = self._strip_inline_comment(line)
        removed = 1 if processed != line and processed.strip() else 0
        if removed and (not processed.strip()):
            return ("", 1)
        return (processed, removed)

    @staticmethod
    def _is_shebang(line: str) -> bool:
        return line.startswith("#!")

    @staticmethod
    def _is_encoding_declaration(line: str) -> bool:
        return re.match(r"#.*?coding[:=]\s*([-\w.]+)", line) is not None

    @staticmethod
    def _is_type_comment(line: str) -> bool:
        return "# type:" in line or "# noqa" in line or "# pragma" in line or ("# pylint" in line)

    @staticmethod
    def _strip_inline_comment(line: str) -> str:
        result: list[str] = []
        i = 0
        in_string = False
        string_char: str | None = None
        in_triple = False
        while i < len(line):
            if i + 2 < len(line):
                triple = line[i : i + 3]
                if triple in ('"""', "'''"):
                    if in_triple and string_char == triple:
                        in_triple = False
                        result.append(triple)
                        i += 3
                        continue
                    elif not in_string and (not in_triple):
                        in_triple = True
                        string_char = triple
                        result.append(triple)
                        i += 3
                        continue
            char = line[i]
            if char in ('"', "'") and (not in_triple):
                if in_string and string_char == char:
                    if i > 0 and line[i - 1] != "\\":
                        in_string = False
                        string_char = None
                elif not in_string:
                    in_string = True
                    string_char = char
                result.append(char)
                i += 1
                continue
            if char == "#" and (not in_string) and (not in_triple):
                break
            result.append(char)
            i += 1
        return "".join(result).rstrip()


class DocstringRemover(ast.NodeTransformer):
    def __init__(self, remove_module_docstring: bool = False) -> None:
        self.remove_module_docstring: bool = remove_module_docstring
        self.docstrings_removed: int = 0

    def visit_FunctionDef(self, node: ast.FunctionDef) -> ast.FunctionDef:
        if (
            self._has_docstring(node)
            and (not self.remove_module_docstring or not self._is_module_level(node))
            and (
                isinstance(node.body[0], ast.Expr)
                and isinstance(node.body[0].value, ast.Constant)
                and isinstance(node.body[0].value.value, str)
            )
        ):
            self.docstrings_removed += 1
            node.body = node.body[1:]
            if not node.body:
                node.body = [ast.Pass()]
        self.generic_visit(node)
        return node

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> ast.AsyncFunctionDef:
        if (
            self._has_docstring(node)
            and isinstance(node.body[0], ast.Expr)
            and isinstance(node.body[0].value, ast.Constant)
            and isinstance(node.body[0].value.value, str)
        ):
            self.docstrings_removed += 1
            node.body = node.body[1:]
            if not node.body:
                node.body = [ast.Pass()]
        self.generic_visit(node)
        return node

    def visit_ClassDef(self, node: ast.ClassDef) -> ast.ClassDef:
        if (
            self._has_docstring(node)
            and isinstance(node.body[0], ast.Expr)
            and isinstance(node.body[0].value, ast.Constant)
            and isinstance(node.body[0].value.value, str)
        ):
            self.docstrings_removed += 1
            node.body = node.body[1:]
            if not node.body:
                node.body = [ast.Pass()]
        self.generic_visit(node)
        return node

    def visit_Module(self, node: ast.Module) -> ast.Module:
        if (
            self.remove_module_docstring
            and self._has_docstring(node)
            and (
                isinstance(node.body[0], ast.Expr)
                and isinstance(node.body[0].value, ast.Constant)
                and isinstance(node.body[0].value.value, str)
            )
        ):
            self.docstrings_removed += 1
            node.body = node.body[1:]
        self.generic_visit(node)
        return node

    @staticmethod
    def _has_docstring(node: ast.AST) -> bool:
        return (
            bool(getattr(node, "body", []))
            and isinstance(node.body[0], ast.Expr)
            and isinstance(node.body[0].value, ast.Constant)
            and isinstance(node.body[0].value.value, str)
        )

    @staticmethod
    def _is_module_level(node: ast.AST) -> bool:
        return False


def _remove_docstrings_from_source(source: str, remove_module_docstring: bool) -> tuple[str, int]:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return source, 0

    docstring_lines: set[int] = set()

    def _collect_docstring_lines(node: ast.AST) -> None:
        body = getattr(node, "body", None)
        if not body:
            return
        first = body[0]
        if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
            start = first.lineno
            end = getattr(first, "end_lineno", start)
            for line_no in range(start, end + 1):
                docstring_lines.add(line_no)

    if remove_module_docstring:
        _collect_docstring_lines(tree)

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            _collect_docstring_lines(node)

    if not docstring_lines:
        return source, 0

    lines = source.split("\n")

    removed_count = 0
    keep_lines: list[str] = []
    skip_until: int = -1
    for idx, line in enumerate(lines, start=1):
        if idx <= skip_until:
            continue
        if idx in docstring_lines:
            skip_until = idx
            removed_count += 1
            continue
        keep_lines.append(line)

    result = "\n".join(keep_lines)
    try:
        new_tree = ast.parse(result)
    except SyntaxError:
        return result, removed_count

    needs_pass = False
    for node in ast.walk(new_tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and not node.body:
            needs_pass = True
            break
        if isinstance(node, ast.Module) and not node.body:
            needs_pass = True
            break

    if not needs_pass:
        return result, removed_count

    lines = result.split("\n")
    insertions: list[tuple[int, str]] = []
    for node in ast.walk(new_tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and not node.body:
            insert_at = getattr(node, "lineno", 1)
            indent = " " * (len(lines[insert_at - 1]) - len(lines[insert_at - 1].lstrip()))
            insertions.append((insert_at, f"{indent}    pass"))
        if isinstance(node, ast.Module) and not node.body:
            insertions.append((0, "pass"))

    for line_no, text in sorted(insertions, reverse=True):
        lines.insert(line_no, text)

    return "\n".join(lines), removed_count


def process_single_file(path: Path, remove_module_docstring: bool = False, dry_run: bool = False) -> FileResult:
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            original_source = f.read()
        comment_remover = CommentRemover(original_source)
        no_comments = comment_remover.remove_comments()
        processed_source, docstrings_removed = _remove_docstrings_from_source(no_comments, remove_module_docstring)
        try:
            ast.parse(processed_source)
        except SyntaxError as e:
            return FileResult(path=str(path), is_error=True, error_message=f"Validation error: {e}")
        if processed_source != original_source and (not dry_run):
            try:
                temp_fd, temp_path = tempfile.mkstemp(dir=path.parent, prefix=".tmp.", suffix=".py")
                try:
                    with open(temp_fd, "w", encoding="utf-8") as f:
                        f.write(processed_source)
                    shutil.move(temp_path, path)
                except Exception:
                    if Path(temp_path).exists():
                        Path(temp_path).unlink()
                    raise
            except Exception as e:
                return FileResult(path=str(path), is_error=True, error_message=f"Write error: {e}")
        return FileResult(
            path=str(path), comments_removed=comment_remover.comments_removed, docstrings_removed=docstrings_removed
        )
    except Exception as e:
        return FileResult(path=str(path), is_error=True, error_message=str(e))


def process_wheel_file(
    wheel_path: Path, remove_module_docstring: bool = False, dry_run: bool = False
) -> list[FileResult]:
    import zipfile

    results: list[FileResult] = []
    with tempfile.TemporaryDirectory() as temp_dir:
        temp_path = Path(temp_dir)
        wheel_name = wheel_path.name
        try:
            with zipfile.ZipFile(wheel_path, "r") as whl:
                whl.extractall(temp_path)
            any_changed = False
            for py_file in rglob(temp_path, "*.py"):
                result = process_single_file(py_file, remove_module_docstring, dry_run=True)
                if result.comments_removed > 0 or result.docstrings_removed > 0:
                    result = process_single_file(py_file, remove_module_docstring, dry_run=dry_run)
                    any_changed = True
                relative = py_file.relative_to(temp_path)
                result.path = f"{wheel_name}::{relative}"
                result.is_wheel_member = True
                results.append(result)
            if any_changed and (not dry_run):
                temp_wheel = temp_path / f"{wheel_name}.tmp"
                with zipfile.ZipFile(temp_wheel, "w", zipfile.ZIP_DEFLATED) as whl:
                    for path in rglob(temp_path, "*"):
                        if path.is_file():
                            relative = path.relative_to(temp_path)
                            whl.write(path, arcname=str(relative))
                shutil.move(str(temp_wheel), str(wheel_path))
        except Exception as e:
            results.append(FileResult(path=wheel_name, is_error=True, error_message=f"Wheel processing error: {e}"))
    return results


def _worker_process_file(args: tuple[Path, bool, bool]) -> FileResult:
    path, remove_module_docstring, dry_run = args
    return process_single_file(path, remove_module_docstring, dry_run)


def discover_files(start_path: str) -> tuple[list[Path], list[Path]]:
    from loguru import logger

    start = Path(start_path).resolve()
    if not start.exists():
        logger.error(f"Path not found: {start}")
        return ([], [])
    python_files: list[Path] = []
    wheel_files: list[Path] = []
    if start.is_file():
        if start.suffix == ".py":
            python_files.append(start)
        elif start.suffix == ".whl":
            wheel_files.append(start)
        return (python_files, wheel_files)
    for root, dirs, files in start.walk(top_down=True):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        root_path = Path(root)
        for filename in files:
            path = root_path / filename
            if path.suffix == ".py":
                python_files.append(path)
            elif path.suffix == ".whl":
                wheel_files.append(path)
    return (python_files, wheel_files)


def print_header(python_count: int, wheel_count: int) -> None:
    print(f"Found: {python_count} Python files, {wheel_count} wheel files")


def print_results(stats: ProcessingStats, base_dir: Path) -> None:
    from loguru import logger

    results = sorted(stats.results, key=lambda r: r.path)
    for result in results:
        if result.is_error:
            logger.error(f"✗ {result.path}")
            logger.error(f"  Error: {result.error_message}")
        elif result.comments_removed == 0 and result.docstrings_removed == 0:
            print(f"○ {result.path} (no change)")
        else:
            changes: list[str] = []
            if result.comments_removed > 0:
                changes.append(f"{result.comments_removed} comment{('s' if result.comments_removed != 1 else '')}")
            if result.docstrings_removed > 0:
                changes.append(
                    f"{result.docstrings_removed} docstring{('s' if result.docstrings_removed != 1 else '')}"
                )
            print(f"✓ {result.path} ({', '.join(changes)} removed)")


def print_summary(stats: ProcessingStats) -> None:
    print("=" * 40)
    print("Summary:")
    print(f"  Total files processed: {stats.total_files}")
    print(f"  Files changed: {stats.changed_files}")
    print(f"  Total comments removed: {stats.comments_removed}")
    print(f"  Total docstrings removed: {stats.docstrings_removed}")
    if stats.errors > 0:
        print(f"  Errors: {stats.errors}")
    print("=" * 40)


def _accumulate_result(stats: ProcessingStats, result: FileResult) -> None:
    stats.results.append(result)
    if result.is_error:
        stats.errors += 1
    elif result.comments_removed > 0 or result.docstrings_removed > 0:
        stats.changed_files += 1
        stats.comments_removed += result.comments_removed
        stats.docstrings_removed += result.docstrings_removed


def main() -> int:
    from multiprocessing import Pool
    from loguru import logger

    parser = argparse.ArgumentParser(
        description="Strip comments and docstrings from Python source files",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="\nExamples:\n\n  python strip_comments.py\n\n\n  python strip_comments.py src/main.py\n\n\n  python strip_comments.py --remove-module-docstring\n\n\n  python strip_comments.py --dry-run\n        ",
    )
    parser.add_argument(
        "path", nargs="?", default=".", help="File or directory to process (default: current directory)"
    )
    parser.add_argument(
        "--remove-module-docstring",
        action="store_true",
        help="Also strip module-level docstrings (preserved by default)",
    )
    parser.add_argument("--dry-run", action="store_true", help="Show what would be changed without modifying files")
    args = parser.parse_args()

    python_files, wheel_files = discover_files(args.path)
    if not python_files and (not wheel_files):
        logger.error("No Python files found")
        return 1

    print_header(len(python_files), len(wheel_files))
    stats = ProcessingStats(total_files=len(python_files) + len(wheel_files))

    for wheel_file in wheel_files:
        results = process_wheel_file(
            wheel_file, remove_module_docstring=args.remove_module_docstring, dry_run=args.dry_run
        )
        for result in results:
            _accumulate_result(stats, result)

    if python_files:
        tasks: list[tuple[Path, bool, bool]] = [
            (path, args.remove_module_docstring, args.dry_run) for path in python_files
        ]
        with Pool(processes=POOL_SIZE) as pool:
            async_results = [pool.apply_async(_worker_process_file, (t,)) for t in tasks]
            processed = 0
            for async_result in async_results:
                result = async_result.get()
                _accumulate_result(stats, result)
                processed += 1
                if processed % 10 == 0:
                    print(f"  Processed: {processed}/{len(python_files)}")
        print(f"  Processed: {len(python_files)}/{len(python_files)}")

    base_dir = Path(args.path).resolve()
    print_results(stats, base_dir)
    print_summary(stats)
    return 0 if stats.errors == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
