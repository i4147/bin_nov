#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a CLI that reformats every .toml file under the given paths with a tree-sitter TOML parser, using configured indentation and column width, validating each result before atomically writing it back in place.

## Goal

Termux CLI. Inputs: zero or more paths; a path that is a file must have the .toml suffix, a directory contributes every .toml file below it; with no paths the current directory is used. Output: rewritten files (atomic replace), one status line per file, and a summary; exit 0 when everything formatted, 1 when any file failed.

## Interface

FormatConfig dataclass (slots): indent_size int = 2, column_width int = 80, align_values bool = True (accepted but currently has no effect). TomlVisitor(source: bytes, tree, config) exposes visit(node) -> str returning the finalized document text; TomlFormatter(config: FormatConfig | None = None) exposes format(content: str) -> str, building its own Parser configured with the TOML language.

Module functions: rglob(root, pattern="*", skip_dirs=None) — scandir-based recursive name matcher: never follows symlinks, skips the built-in heavy-directory table (.git, __pycache__, node_modules, virtualenvs, caches, build/dist/target and similar), matches names with fnmatchcase, and delegates slashed patterns to pathlib rglob. init_tree_sitter() -> None sets the module global TOML_LANGUAGE: first try tspack.get_language("toml"), then Language("build/my-languages.so", "toml"), then tree_sitter_toml.language(); if all fail raise ImportError with a message naming the install command for tree-sitter-toml or tspack. validate_toml(content) -> tuple(bool, Optional[str]): re-parse; if any direct child of the root node has type ERROR return (False, "Parse error in TOML content"); an exception returns (False, str(e)); otherwise (True, None). format_file(file_path: Path, config) -> tuple(Path, bool, str): read utf-8, format, validate, and on success atomic_write(file_path, formatted, encoding="utf-8") returning "Formatted successfully"; a failed validation returns "Validation failed: <error>"; any exception returns "Error: <e>". find_toml_files(start_path) = rglob "*.toml". main() -> int.

CLI: positional paths nargs="*" ("Files or directories to format (default: current directory)"); -i/--indent int default 2; -c/--column-width int default 80; description "Format TOML files recursively using tree-sitter", RawDescriptionHelpFormatter with an examples epilog.

## Behavior & Invariants

- init_tree_sitter() runs before any parsing.
- File discovery: no .toml files found prints "No .toml files found" and exits 0.
- Formatting: the source is parsed as bytes and re-emitted line by line. Table and array-of-table headers are reproduced verbatim (indent plus original text plus newline). Key/value pairs emit indent, the key text, " = ", the formatted value, then any trailing comment on the same line separated by two spaces, then a newline. Blank-line separation between top-level items is preserved as exactly one blank line when the source had one.
- Arrays: elements are collected in order (brackets, commas and comments dropped, text stripped). If the total width (sum of element lengths plus two per element) exceeds column_width the array is split one element per line, each indented one level deeper and followed by a comma, with the closing bracket at the parent indent; otherwise it is emitted on one line as "[ elem, elem ]". An empty array is "[]".
- Inline tables are emitted on one line as "{ pair, pair }" (original pair text); empty is "{}".
- Finalization: trailing whitespace is stripped from every line and the result always ends with exactly one newline.
- Execution: a multiprocessing Pool of MAX_WORKERS (from dh) or cpu_count() workers runs format_file via imap_unordered; each success prints a check mark and the path, each failure a cross, the path and the message; then "Formatted: N/M files"; failed files are listed individually; exit 1 if any failed.

## Constraints

Stdlib: argparse, dataclasses, fnmatch, io, os, pathlib, typing, multiprocessing. Third-party exactly: dh (MAX_WORKERS int, atomic_write(path, text, encoding=...) performing temp-file-plus-rename), tree_sitter (Language, Parser with set_language), tspack (tree-sitter bridge: get_language/get_parser), tree_sitter_toml (language()). Keep the scandir walk strategy and the byte-slice based re-emission model.

## Known Issues

TOML_LANGUAGE is a module global assigned once by init_tree_sitter(); under a spawn-style multiprocessing start method pool workers inherit None and TomlFormatter construction would fail. Intended behavior: formatting works in every worker, so initialize the language lazily per process (call init_tree_sitter when the global is unset) rather than relying on fork inheritance.
"""

from __future__ import annotations
import argparse
from dataclasses import dataclass
from fnmatch import fnmatchcase
from io import StringIO
import os
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

from dh import MAX_WORKERS, atomic_write
from tree_sitter import Language, Parser
import tspack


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


@dataclass(slots=True)
class FormatConfig:
    indent_size: int = 2
    column_width: int = 80
    align_values: bool = True


TOML_LANGUAGE: Language = None


def init_tree_sitter() -> None:

    import tree_sitter_toml

    global TOML_LANGUAGE
    try:
        TOML_LANGUAGE = tspack.get_language("toml")
        return
    except (ImportError, LookupError):
        pass
    try:
        TOML_LANGUAGE = Language("build/my-languages.so", "toml")
    except:
        try:
            TOML_LANGUAGE = tree_sitter_toml.language()
        except ImportError:
            msg = "tree-sitter-toml not found. Install with: pip install tree-sitter-toml (or tspack)"
            raise ImportError(msg)


class TomlVisitor:
    def __init__(self, source: bytes, tree: Any, config: FormatConfig) -> None:

        self.source: bytes = source
        self.tree: Any = tree
        self.config: FormatConfig = config
        self.output: StringIO = StringIO()
        self.indent_level: int = 0
        self.last_line: int = 0
        self.in_table: bool = False

    def visit(self, node: Any) -> str:
        self._visit_node(node)
        result: str = self.output.getvalue()
        return self._finalize_output(result)

    def _visit_node(self, node: Any) -> None:
        if node.type == "document":
            self._visit_document(node)
        elif node.type == "table":
            self._visit_table(node)
        elif node.type == "array_of_tables":
            self._visit_array_of_tables(node)
        elif node.type == "pair":
            self._visit_pair(node)
        elif node.type == "array":
            self._visit_array(node)
        elif node.type == "inline_table":
            self._visit_inline_table(node)
        elif node.type == "comment":
            self._visit_comment(node)
        elif node.child_count > 0:
            for child in node.children:
                self._visit_node(child)

    def _visit_document(self, node: Any) -> None:
        prev_line: int = 0
        for child in node.children:
            if child.type in ("table", "array_of_tables", "pair", "comment"):
                curr_line: int = child.start_point[0]
                if curr_line > prev_line and self.output.getvalue():
                    if not self.output.getvalue().endswith("\n\n"):
                        self.output.write("\n")
                self._visit_node(child)
                prev_line = child.end_point[0]

    def _visit_table(self, node: Any) -> None:
        indent: str = " " * (self.indent_level * self.config.indent_size)
        header_text: str = self.source[node.start_byte : node.end_byte].decode("utf-8")
        self.output.write(f"{indent}{header_text}\n")

    def _visit_array_of_tables(self, node: Any) -> None:
        indent: str = " " * (self.indent_level * self.config.indent_size)
        header_text: str = self.source[node.start_byte : node.end_byte].decode("utf-8")
        self.output.write(f"{indent}{header_text}\n")

    def _visit_pair(self, node: Any) -> None:
        indent: str = " " * (self.indent_level * self.config.indent_size)
        key_node: Any = None
        value_node: Any = None
        for child in node.children:
            if child.type == "key":
                key_node = child
            elif child.type in (
                "string",
                "integer",
                "float",
                "boolean",
                "array",
                "inline_table",
                "datetime",
                "date",
                "time",
            ):
                value_node = child
        if key_node and value_node:
            key_text: str = self.source[key_node.start_byte : key_node.end_byte].decode("utf-8")
            value_text: str = self.source[value_node.start_byte : value_node.end_byte].decode("utf-8")
            formatted_value: str = self._format_value(value_node)
            self.output.write(f"{indent}{key_text} = {formatted_value}")
            for child in node.children:
                if child.type == "comment":
                    comment_text: str = self.source[child.start_byte : child.end_byte].decode("utf-8")
                    self.output.write(f"  {comment_text}")
            self.output.write("\n")

    def _visit_array(self, node: Any) -> None:
        indent: str = " " * (self.indent_level * self.config.indent_size)
        self.output.write(f"{indent}{self._format_value(node)}\n")

    def _visit_inline_table(self, node: Any) -> None:
        indent: str = " " * (self.indent_level * self.config.indent_size)
        self.output.write(f"{indent}{self._format_value(node)}\n")

    def _format_value(self, node: Any) -> str:
        if node.type == "array":
            return self._format_array(node)
        elif node.type == "inline_table":
            return self._format_inline_table(node)
        else:
            return self.source[node.start_byte : node.end_byte].decode("utf-8")

    def _format_array(self, node: Any) -> str:
        elements: list[str] = []
        for child in node.children:
            if child.type not in ("[", "]", ",", "comment"):
                elem_text: str = self.source[child.start_byte : child.end_byte].decode("utf-8").strip()
                if elem_text:
                    elements.append(elem_text)
        if not elements:
            return "[]"
        total_width: int = sum(len(e) for e in elements) + len(elements) * 2
        if total_width > self.config.column_width:
            formatted: str = "[\n"
            for elem in elements:
                indent: str = " " * ((self.indent_level + 1) * self.config.indent_size)
                formatted += f"{indent}{elem},\n"
            formatted += " " * (self.indent_level * self.config.indent_size) + "]"
            return formatted
        else:
            return "[ " + ", ".join(elements) + " ]"

    def _format_inline_table(self, node: Any) -> str:
        pairs: list[str] = []
        for child in node.children:
            if child.type == "pair":
                pair_text: str = self.source[child.start_byte : child.end_byte].decode("utf-8").strip()
                pairs.append(pair_text)
        if not pairs:
            return "{}"
        return "{ " + ", ".join(pairs) + " }"

    def _visit_comment(self, node: Any) -> None:
        indent: str = " " * (self.indent_level * self.config.indent_size)
        comment_text: str = self.source[node.start_byte : node.end_byte].decode("utf-8")
        self.output.write(f"{indent}{comment_text}\n")

    def _finalize_output(self, output: str) -> str:
        lines: list[str] = output.split("\n")
        cleaned: list[str] = [line.rstrip() for line in lines]
        result: str = "\n".join(cleaned)
        if result and not result.endswith("\n"):
            result += "\n"
        return result


class TomlFormatter:
    def __init__(self, config: FormatConfig | None = None) -> None:

        self.config: FormatConfig = config or FormatConfig()
        self.parser: Parser = Parser()
        self.parser.set_language(TOML_LANGUAGE)

    def format(self, content: str) -> str:
        source_bytes: bytes = content.encode("utf-8")
        tree: Any = self.parser.parse(source_bytes)
        visitor: TomlVisitor = TomlVisitor(source_bytes, tree, self.config)
        return visitor.visit(tree.root_node)


def validate_toml(content: str) -> tuple[bool, Optional[str]]:

    try:
        parser: Parser = Parser()
        parser.set_language(TOML_LANGUAGE)
        source_bytes: bytes = content.encode("utf-8")
        tree: Any = parser.parse(source_bytes)
        has_error: bool = any(child.type == "ERROR" for child in tree.root_node.children if hasattr(child, "type"))
        if has_error:
            return False, "Parse error in TOML content"
        return True, None
    except Exception as e:
        return False, str(e)


def format_file(file_path: Path, config: FormatConfig) -> tuple[Path, bool, str]:

    try:
        content: str = file_path.read_text(encoding="utf-8")
        formatter: TomlFormatter = TomlFormatter(config)
        formatted: str = formatter.format(content)
        valid: bool
        error: Optional[str]
        valid, error = validate_toml(formatted)
        if not valid:
            return file_path, False, f"Validation failed: {error}"
        atomic_write(file_path, formatted, encoding="utf-8")
        return file_path, True, "Formatted successfully"
    except Exception as e:
        return file_path, False, f"Error: {e!s}"


def find_toml_files(start_path: Path) -> list[Path]:
    return list(rglob(start_path, "*.toml"))


def main() -> int:

    from multiprocessing import Pool, cpu_count

    parser_obj: argparse.ArgumentParser = argparse.ArgumentParser(
        description="Format TOML files recursively using tree-sitter",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s                              # Format all .toml files in current directory
  %(prog)s path/to/file.toml           # Format specific file
  %(prog)s path/to/directory           # Format all .toml files in directory
  %(prog)s --indent 4 path/to/file.toml  # Use 4-space indentation
        """,
    )
    parser_obj.add_argument("paths", nargs="*", help="Files or directories to format (default: current directory)")
    parser_obj.add_argument("-i", "--indent", type=int, default=2, help="Indentation size (default: 2)")
    parser_obj.add_argument(
        "-c", "--column-width", type=int, default=80, help="Column width for line wrapping (default: 80)"
    )
    args: argparse.Namespace = parser_obj.parse_args()
    init_tree_sitter()
    if not args.paths:
        paths: list[Path] = [Path.cwd()]
    else:
        paths = [Path(p) for p in args.paths]
    toml_files: list[Path] = []
    for path in paths:
        if path.is_file() and path.suffix == ".toml":
            toml_files.append(path)
        elif path.is_dir():
            toml_files.extend(find_toml_files(path))
    if not toml_files:
        print("No .toml files found")
        return 0
    config: FormatConfig = FormatConfig(indent_size=args.indent, column_width=args.column_width)
    num_workers: int = MAX_WORKERS or cpu_count()
    with Pool(num_workers) as pool_obj:
        results: Any = pool_obj.imap_unordered(lambda f: format_file(f, config), toml_files)
        success_count: int = 0
        failed_files: list[Path] = []
        for file_path, success, message in results:
            if success:
                print(f"✓ {file_path}")
                success_count += 1
            else:
                print(f"✗ {file_path}: {message}")
                failed_files.append(file_path)
    total: int = len(toml_files)
    print(f"\n{'=' * 60}")
    print(f"Formatted: {success_count}/{total} files")
    if failed_files:
        print(f"\nFailed files:")
        for f in failed_files:
            print(f"  - {f}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
