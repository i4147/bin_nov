#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement an unused-import detector and autofixer for Python source files, wheels, and tar.zst archives, with multiprocessing analysis, colored reporting, and safe in-place fixes.

## Goal
Scan .py files (directly or recursively under directories), the .py members inside .whl wheels, and the .py members inside .tar.zst archives; report imports whose bound names are never used; optionally rewrite files to drop them while guaranteeing the result still parses. Analysis runs in a multiprocessing pool; the exit status signals whether unused imports exist.

## Interface
rglob(root, pattern="*", skip_dirs=None) and _RGLIB_SKIP_DIRS: the standard recursive scandir walker skipping symlinks and the standard 23-entry heavy-directory set (.git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle).

Optional dependency: import zstandard as zstd inside a try block, setting HAS_ZSTD True or False; absence must not prevent plain-tar handling.

Colors class: ANSI constants BOLD, CYAN, YELLOW, RED, GREEN, RESET; the disable() classmethod blanks every public attribute except itself (used by --no-color).

Dataclasses (fields must be annotated; see Known Issues):
- UnusedImport(lineno: int, col_offset: int, statement: str, unused_names: list[str], module_path: str = "").
- FileReport(path: str, unused_imports: list defaulting to empty, error: str | None = None, file_size: int = 0).

ImportVisitor(ast.NodeVisitor) collects:
- future_imports: names bound by __future__ imports.
- type_checking_imports: names imported inside an if TYPE_CHECKING: block (detection requires walking the real module tree, not an empty one).
- star_imports: modules of "from m import *" statements.
- all_export: string constants listed in an __all__ = [...] assignment.
- imports: mapping of bound name to (lineno, col_offset, statement text), where statement text comes from ast.unparse with a placeholder fallback; plain imports bind the first component of a dotted module unless aliased; from-imports bind asname or name.

NameVisitor(ast.NodeVisitor) collects used_names from Name nodes, the root name of Attribute chains, and identifiers embedded inside string constants (word-boundary identifier extraction on str constants, deliberately suppressing dynamic-usage false positives).

- analyze_imports(source, path="") -> (list[UnusedImport], error | None): SyntaxError yields ([], "Syntax error: ..."); any other parse failure yields ([], "Parse error: ..."). A name is unused when it is not a future import, not under TYPE_CHECKING, not in __all__, not a star-import module, and absent from used_names. The first unused name on a line creates the record; further unused names on the same line are appended to it (one record per line).
- process_py_file(path) -> FileReport: read UTF-8 with errors "replace"; file_size is the encoded length; PermissionError -> error "Permission denied"; other read failures -> "Read error: ...".
- extract_py_files_from_wheel(wheel_path) -> dict[str, str]: every .py zip member decoded UTF-8 errors "replace", keyed "<wheel file name>::<member path>"; all exceptions swallowed, returning whatever was collected.
- extract_py_files_from_tar_zst(archive_path) -> dict[str, str]: with zstandard available, stream-decompress via ZstdDecompressor().stream_reader into a streaming tarfile (mode "r|"); otherwise attempt tarfile.open mode "r:*" so uncompressed tars still work; same member filtering, decoding, keying, and error swallowing.
- process_archive_member(virtual_path, source) -> FileReport: analyze with the virtual path; file_size from the encoded source.
- discover_files(paths, exclude_patterns) -> (py_files: list[str], archive_members: list[tuple[str, str]]): exclude patterns compile to regexes searched against the path string; missing paths warn to stderr and continue. Files: .py -> py_files; .whl -> wheel extraction; .zst or a name ending .tar.zst -> tar extraction. Directories: rglob "*.py", "*.whl", "*.tar.zst" with the same handling.
- remove_unused_imports(source, unused) -> (new_source, success): group unused names per line number and rewrite lines in descending order. Each target line is parsed standalone; only Import and ImportFrom statements are edited. _reconstruct_import_line(node, unused_names, original_line) keeps aliases whose bound name is not unused, returns None when nothing remains (delete the line), and otherwise rebuilds "import a, b as c" or "from <dots><module> import a, b" preserving the relative-import level. Lines that fail to parse or are not imports stay untouched. The final text must ast.parse; on SyntaxError return the original source with success False.
- autofix_file(path, unused, dry_run=False) -> (success, error | None): re-read with errors "replace"; a fix that fails to parse -> (False, "Result failed to parse"); dry run returns (True, None) without writing; write UTF-8; write failure -> (False, "Write error: ...").
- print_report(reports, use_color=True, verbose=False, dry_run=False, autofix=False): disables colors on request. Per report: error -> red "✗ path — error"; clean -> green "✓ path"; otherwise per record a bold path, right-aligned width-5 cyan line number, yellow statement, then an "[unused: names]" line showing all names when verbose and more than one exist, else only the first. With autofix and no dry run, each record is fixed individually: success prints a green "fixed" line and counts, failure prints a red "SKIP autofix" line with the reason and counts. With autofix and dry run, print "[dry-run] would fix path". Summary: total unused, files with issues, and when autofixing the fixed and skipped counts.
- main() -> int.

CLI: ArgumentParser with RawDescriptionHelpFormatter, description "Detect and optionally remove unused imports from Python files.", epilog with examples. paths nargs "*" default ["."]; -a/--autofix store_true; --dry-run (sets autofix on); -v/--verbose; --workers int default 8; --exclude append default [] (regex); --no-color.

Exit codes: 1 when nothing was found to analyze (stderr message "No Python files found to analyze.") or when any report contains unused imports; 0 otherwise. Verbose mode prints a scan banner with path count, worker count, and queued file and archive-member counts.

## Behavior & Invariants
- Analysis runs in a multiprocessing Pool of args.workers processes using top-level picklable worker wrappers (files and archive members processed through separate map calls).
- Fixes are per import line and defensive: an unparseable original line, a non-import statement, or a failing whole-file re-parse leaves the file untouched and reported as skipped.
- The tool never crashes on unreadable or foreign files; every failure mode surfaces through the report's error field or a logged skip.
- String-constant identifier scanning is intentional (dynamic usage such as getattr strings counts as usage).

## Constraints
- Third-party optional: zstandard (only ZstdDecompressor().stream_reader is used).
- Stdlib: argparse, ast, dataclasses, fnmatch, os, pathlib, re, sys; multiprocessing.Pool, zipfile, and tarfile imported lazily inside their using functions.
-  required. The source has no from __future__ import annotations, so keep annotations runtime-compatible or omitted in the same style.
- Keep multiprocessing-based parallel analysis and the archive virtual-path naming scheme.

## Known Issues
- The original declares UnusedImport and FileReport with unannotated attributes, which makes them zero-field dataclasses; constructing them with keyword fields raises TypeError on the first analyzed file. The fixed contract is the annotated field set listed under Interface.
- The original TYPE_CHECKING detection walks an empty module, so it never matches and guarded imports can be misreported as unused. Implement real parent-statement detection so imports under if TYPE_CHECKING: stay exempt.
"""

from argparse import ArgumentParser, RawDescriptionHelpFormatter
import ast
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
import os
from pathlib import Path
import re
import sys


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


try:
    import zstandard as zstd

    HAS_ZSTD = True
except ImportError:
    HAS_ZSTD = False


@dataclass
class UnusedImport:
    module_path = ""


@dataclass
class FileReport:
    unused_imports = field(default_factory=list)
    error = None
    file_size = 0


class Colors:
    BOLD = "\x1b[1m"
    CYAN = "\x1b[36m"
    YELLOW = "\x1b[33m"
    RED = "\x1b[31m"
    GREEN = "\x1b[32m"
    RESET = "\x1b[0m"

    @classmethod
    def disable(cls):
        for attr in dir(cls):
            if not attr.startswith("_") and attr != "disable":
                setattr(cls, attr, "")


class ImportVisitor(ast.NodeVisitor):
    def __init__(self):
        self.imports = {}
        self.type_checking_imports = set()
        self.future_imports = set()
        self.all_export = set()
        self.star_imports = set()

    def visit_ImportFrom(self, node):
        if node.module == "__future__":
            for alias in node.names:
                self.future_imports.add(alias.asname or alias.name)
            self.generic_visit(node)
            return
        under_type_checking = False
        for parent in ast.walk(ast.Module()):
            if isinstance(parent, ast.If) and (isinstance(parent.test, ast.Name) and parent.test.id == "TYPE_CHECKING"):
                for child in parent.body:
                    if child == node:
                        under_type_checking = True
        if node.names[0].name == "*":
            module_name = node.module or ""
            self.star_imports.add(module_name)
            self.generic_visit(node)
            return
        statement = self._build_import_statement(node)
        for alias in node.names:
            name = alias.asname or alias.name
            if under_type_checking:
                self.type_checking_imports.add(name)
            else:
                self.imports[name] = (node.lineno, node.col_offset, statement)
        self.generic_visit(node)

    def visit_Import(self, node):
        statement = self._build_import_statement(node)
        for alias in node.names:
            name = alias.asname or alias.name.split(".")[0]
            self.imports[name] = (node.lineno, node.col_offset, statement)
        self.generic_visit(node)

    def visit_Assign(self, node):
        for target in node.targets:
            if isinstance(target, ast.Name) and target.id == "__all__" and isinstance(node.value, ast.List):
                for elt in node.value.elts:
                    if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                        self.all_export.add(elt.value)
        self.generic_visit(node)

    @staticmethod
    def _build_import_statement(node):
        try:
            return ast.unparse(node)
        except Exception:
            return "<import statement>"


class NameVisitor(ast.NodeVisitor):
    def __init__(self):
        self.used_names = set()
        self.in_annotation = False

    def visit_Name(self, node):
        self.used_names.add(node.id)
        self.generic_visit(node)

    def visit_Attribute(self, node):
        if isinstance(node.value, ast.Name):
            self.used_names.add(node.value.id)
        self.generic_visit(node)

    def visit_Constant(self, node):
        if isinstance(node.value, str):
            identifiers = re.findall("\\b[a-zA-Z_][a-zA-Z0-9_]*\\b", node.value)
            self.used_names.update(identifiers)
        self.generic_visit(node)


def analyze_imports(source, path=""):
    try:
        tree = ast.parse(source)
    except SyntaxError as e:
        return ([], f"Syntax error: {e}")
    except Exception as e:
        return ([], f"Parse error: {e}")
    import_visitor = ImportVisitor()
    import_visitor.visit(tree)
    name_visitor = NameVisitor()
    name_visitor.visit(tree)
    used_names = name_visitor.used_names
    unused = []
    seen_lines = set()
    for imported_name, (lineno, col_offset, statement) in import_visitor.imports.items():
        if imported_name in import_visitor.future_imports:
            continue
        if imported_name in import_visitor.type_checking_imports:
            continue
        if imported_name in import_visitor.all_export:
            continue
        if imported_name in import_visitor.star_imports:
            continue
        if imported_name not in used_names:
            if lineno not in seen_lines:
                unused.append(
                    UnusedImport(
                        lineno=lineno,
                        col_offset=col_offset,
                        statement=statement,
                        unused_names=[imported_name],
                        module_path=path,
                    )
                )
                seen_lines.add(lineno)
            else:
                for u in unused:
                    if u.lineno == lineno:
                        u.unused_names.append(imported_name)
                        break
    return (unused, None)


def process_py_file(path):
    path_obj = Path(path)
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            source = f.read()
        file_size = len(source.encode("utf-8"))
    except PermissionError:
        return FileReport(str(path_obj), error="Permission denied")
    except Exception as e:
        return FileReport(str(path_obj), error=f"Read error: {e}")
    unused, error = analyze_imports(source, str(path_obj))
    return FileReport(path=str(path_obj), unused_imports=unused, error=error, file_size=file_size)


def extract_py_files_from_wheel(wheel_path):
    import zipfile

    result = {}
    try:
        with zipfile.ZipFile(wheel_path, "r") as whl:
            for member in whl.namelist():
                if member.endswith(".py"):
                    try:
                        content = whl.read(member).decode("utf-8", errors="replace")
                        virtual_path = f"{Path(wheel_path).name}::{member}"
                        result[virtual_path] = content
                    except Exception:
                        pass
    except Exception:
        pass
    return result


def extract_py_files_from_tar_zst(archive_path):
    import tarfile

    result = {}
    try:
        if HAS_ZSTD:
            with open(archive_path, "rb") as f:
                dctx = zstd.ZstdDecompressor()
                with dctx.stream_reader(f) as reader, tarfile.open(fileobj=reader, mode="r|") as tar:
                    for member in tar:
                        if member.isfile() and member.name.endswith(".py"):
                            try:
                                f_obj = tar.extractfile(member)
                                if f_obj:
                                    content = f_obj.read().decode("utf-8", errors="replace")
                                    virtual_path = f"{Path(archive_path).name}::{member.name}"
                                    result[virtual_path] = content
                            except Exception:
                                pass
        else:
            try:
                with tarfile.open(archive_path, "r:*") as tar:
                    for member in tar:
                        if member.isfile() and member.name.endswith(".py"):
                            try:
                                f_obj = tar.extractfile(member)
                                if f_obj:
                                    content = f_obj.read().decode("utf-8", errors="replace")
                                    virtual_path = f"{Path(archive_path).name}::{member.name}"
                                    result[virtual_path] = content
                            except Exception:
                                pass
            except Exception:
                pass
    except Exception:
        pass
    return result


def process_archive_member(virtual_path, source):
    unused, error = analyze_imports(source, virtual_path)
    return FileReport(path=virtual_path, unused_imports=unused, error=error, file_size=len(source.encode("utf-8")))


def _process_py_file_worker(path):
    return process_py_file(path)


def _process_archive_worker(args):
    virtual_path, source = args
    return process_archive_member(virtual_path, source)


def discover_files(paths, exclude_patterns):
    py_files = []
    archive_members = []
    exclude_regexes = [re.compile(p) for p in exclude_patterns]

    def should_exclude(path):
        return any(regex.search(path) for regex in exclude_regexes)

    for path_str in paths:
        path = Path(path_str)
        if not path.exists():
            print(f"⚠ Path not found: {path_str}", file=sys.stderr)
            continue
        if path.is_file():
            if path.suffix == ".py":
                if not should_exclude(str(path)):
                    py_files.append(str(path))
            elif path.suffix == ".whl":
                members = extract_py_files_from_wheel(str(path))
                for vpath, source in members.items():
                    if not should_exclude(vpath):
                        archive_members.append((vpath, source))
            elif path.suffix == ".zst" or path.name.endswith(".tar.zst"):
                members = extract_py_files_from_tar_zst(str(path))
                for vpath, source in members.items():
                    if not should_exclude(vpath):
                        archive_members.append((vpath, source))
        elif path.is_dir():
            for py_file in rglob(path, "*.py"):
                if not should_exclude(str(py_file)):
                    py_files.append(str(py_file))
            for whl_file in rglob(path, "*.whl"):
                members = extract_py_files_from_wheel(str(whl_file))
                for vpath, source in members.items():
                    if not should_exclude(vpath):
                        archive_members.append((vpath, source))
            for tar_file in rglob(path, "*.tar.zst"):
                members = extract_py_files_from_tar_zst(str(tar_file))
                for vpath, source in members.items():
                    if not should_exclude(vpath):
                        archive_members.append((vpath, source))
    return (py_files, archive_members)


def remove_unused_imports(source, unused):
    lines = source.split("\n")
    unused_by_line = {}
    for u in unused:
        if u.lineno not in unused_by_line:
            unused_by_line[u.lineno] = set()
        unused_by_line[u.lineno].update(u.unused_names)
    for lineno in sorted(unused_by_line.keys(), reverse=True):
        idx = lineno - 1
        if idx < 0 or idx >= len(lines):
            continue
        line = lines[idx]
        unused_names = unused_by_line[lineno]
        try:
            tree = ast.parse(line)
            node = tree.body[0] if tree.body else None
        except Exception:
            continue
        if not isinstance(node, (ast.Import, ast.ImportFrom)):
            continue
        new_line = _reconstruct_import_line(node, unused_names, line)
        if new_line is None:
            del lines[idx]
        else:
            lines[idx] = new_line
    result = "\n".join(lines)
    try:
        ast.parse(result)
    except SyntaxError:
        return (source, False)
    return (result, True)


def _reconstruct_import_line(node, unused_names, original_line):
    if isinstance(node, ast.Import):
        names_to_keep = []
        for alias in node.names:
            name = alias.asname or alias.name.split(".")[0]
            if name not in unused_names:
                names_to_keep.append(alias)
        if not names_to_keep:
            return None
        parts = []
        for alias in names_to_keep:
            if alias.asname:
                parts.append(f"{alias.name} as {alias.asname}")
            else:
                parts.append(alias.name)
        return f"import {', '.join(parts)}"
    elif isinstance(node, ast.ImportFrom):
        names_to_keep = []
        for alias in node.names:
            name = alias.asname or alias.name
            if name not in unused_names:
                names_to_keep.append(alias)
        if not names_to_keep:
            return None
        module = node.module or ""
        level = "." * node.level if node.level else ""
        parts = []
        for alias in names_to_keep:
            if alias.asname:
                parts.append(f"{alias.name} as {alias.asname}")
            else:
                parts.append(alias.name)
        return f"from {level}{module} import {', '.join(parts)}"
    return original_line


def autofix_file(path, unused, dry_run=False):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            source = f.read()
    except Exception as e:
        return (False, f"Read error: {e}")
    modified, success = remove_unused_imports(source, unused)
    if not success:
        return (False, "Result failed to parse")
    if dry_run:
        return (True, None)
    try:
        with open(path, "w", encoding="utf-8") as f:
            f.write(modified)
    except Exception as e:
        return (False, f"Write error: {e}")
    return (True, None)


def print_report(reports, use_color=True, verbose=False, dry_run=False, autofix=False):
    if not use_color:
        Colors.disable()
    total_unused = 0
    files_with_issues = 0
    fixed_count = 0
    skipped_count = 0
    for report in reports:
        if report.error:
            print(f"{Colors.RED}✗ {report.path} — {report.error}{Colors.RESET}")
            continue
        if not report.unused_imports:
            print(f"{Colors.GREEN}✓{Colors.RESET} {report.path}")
            continue
        files_with_issues += 1
        for unused in report.unused_imports:
            total_unused += 1
            print(
                f"{Colors.BOLD}{report.path}{Colors.RESET}  -->  line {Colors.CYAN}{unused.lineno:>5}{Colors.RESET}  {
                    Colors.YELLOW
                }{unused.statement}{Colors.RESET}"
            )
            if verbose and len(unused.unused_names) > 1:
                print(f"{'':30}[unused: {', '.join(unused.unused_names)}]")
            else:
                print(f"{'':30}[unused: {unused.unused_names[0]}]")
            if autofix and (not dry_run):
                success, error = autofix_file(report.path, [unused])
                if success:
                    print(f"  {Colors.GREEN}fixed{Colors.RESET} {report.path}")
                    fixed_count += 1
                else:
                    print(f"  {Colors.RED}SKIP{Colors.RESET} autofix on {report.path} — {error}")
                    skipped_count += 1
            elif autofix and dry_run:
                print(f"  [dry-run] would fix {report.path}")
    print()
    print(f"Found {total_unused} unused import(s) across {files_with_issues} file(s).")
    if autofix:
        print(f"Fixed {fixed_count} file(s).")
        if skipped_count:
            print(f"Skipped {skipped_count} file(s).")


def main():
    from multiprocessing import Pool

    parser = ArgumentParser(
        description="Detect and optionally remove unused imports from Python files.",
        formatter_class=RawDescriptionHelpFormatter,
        epilog='\nExamples:\n\n  python unused_imports.py\n\n\n  python unused_imports.py src/main.py\n\n\n  python unused_imports.py src/ --autofix\n\n\n  python unused_imports.py src/ --dry-run\n\n\n  python unused_imports.py src/ --exclude "test_.*" --exclude ".*_test\\.py"\n        ',
    )
    parser.add_argument(
        "paths", nargs="*", default=["."], help="File or directory paths to analyze (default: current directory)"
    )
    parser.add_argument("-a", "--autofix", action="store_true", help="Remove unused imports in-place")
    parser.add_argument("--dry-run", action="store_true", help="Preview changes without writing (enables --autofix)")
    parser.add_argument("-v", "--verbose", action="store_true", help="Detailed output with per-name breakdown")
    parser.add_argument("--workers", type=int, default=8, help="Number of parallel workers (default: 8)")
    parser.add_argument("--exclude", action="append", default=[], help="Regex pattern to exclude files (repeatable)")
    parser.add_argument("--no-color", action="store_true", help="Disable ANSI color codes")
    args = parser.parse_args()
    if args.dry_run:
        args.autofix = True
    py_files, archive_members = discover_files(args.paths, args.exclude)
    if not py_files and (not archive_members):
        print("No Python files found to analyze.", file=sys.stderr)
        return 1
    if args.verbose:
        print(f"Scanning {len(args.paths)} path(s) with {args.workers} worker(s) …\n")
        print(f"  {len(py_files)} .py file(s), {len(archive_members)} archive member(s) queued.\n")
    reports = []
    with Pool(processes=args.workers) as pool:
        if py_files:
            reports.extend(pool.map(_process_py_file_worker, py_files))
        if archive_members:
            reports.extend(pool.map(_process_archive_worker, archive_members))
    print_report(reports, use_color=not args.no_color, verbose=args.verbose, dry_run=args.dry_run, autofix=args.autofix)
    has_unused = any(r.unused_imports for r in reports)
    return 1 if has_unused else 0


if __name__ == "__main__":
    raise SystemExit(main())
