#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI formatter that rewrites HTML files so every non-inline tag starts and ends on its own line, discovering files recursively and converting them in parallel with atomic writes.

## Goal
A command-line tool for Termux/Android that recursively finds .html/.htm/.xhtml files under given paths, uses a Tree-sitter HTML parser to locate element boundaries, and inserts newlines so that each element starts at the beginning of a line and the next content starts on the following line. It is safe against corruption (atomic temp-file writes), tolerant of encoding and size problems, and reports per-file and summary statistics. Typical invocation: run in a project directory to normalize all HTML there.

## Interface
Module-level contract constants:
- HTML_EXTENSIONS = {".html", ".htm", ".xhtml"}
- MAX_FILE_SIZE = 50 MiB (50 * 1024 * 1024); WORKERS = 8; CHUNK_SIZE = 1 MiB.
- _RGLIB_SKIP_DIRS: set of directory names to prune (.git, __pycache__, node_modules, venvs, caches, build dirs, IDE dirs, etc.).

Functions:
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]. Recursive filename matcher built on os.scandir: never follows symlinks (files or dirs), prunes skip_dirs, matches entry names with fnmatchcase; a pattern containing "/" falls back to Path.rglob; unreadable directories are silently skipped.
- read_file_safe(path: Path, max_size: int = MAX_FILE_SIZE) -> str | None. Returns decoded text or None. Rejects files larger than max_size (warning logged). Tries UTF-8, falls back to latin-1 on UnicodeDecodeError. Returns None on any OSError/unexpected error with an error logged.
- write_file_atomic(path: Path, content: str) -> bool. Writes content to a sibling temp file named path plus a .tmp suffix, then os.replace()s it over path. On failure, logs, removes the temp file if present, returns False.
- find_html_files(paths: list[Path]) -> Iterator[Path]. Generator; empty list means Path.cwd(). Yields each file whose suffix.lower() is in HTML_EXTENSIONS exactly once (dedupe via a seen-set); directories are scanned with rglob; nonexistent paths log a warning; access errors are caught and skipped.
- process_file(path: Path) -> ProcessingResult. Reads, formats, and writes back only if changed; never raises (all exceptions become a failed result with the error string).
- main() -> int. CLI entry; see below.

Classes:
- ProcessingResult dataclass: path: Path, success: bool, error: str | None = None, bytes_processed: int = 0, tags_formatted: int = 0, was_modified: bool = False.
- HTMLFormatter: __init__(self) builds a Tree-sitter Parser for HTML, obtaining the language via tspack.get_language("html"), falling back to the tree_sitter_html binding; any failure raises RuntimeError with a descriptive message. format_html(self, source_code: str) -> tuple[str, int] returns (formatted text, number of edits); empty or whitespace-only input returns it unchanged with 0; internal errors log and return the original text with 0. Helper contract: _get_tag_name returns the lowercase tag name from the start_tag child, or None; _should_format_tag is True for any tag not in INLINE_TAGS = {b, i, u, em, strong, code, small, sub, sup}; _cleanup_blank_lines collapses runs of blank lines down to at most one blank line, preserving other lines verbatim.

CLI (argparse): positionals: paths (nargs="*", type=Path). Flags: -j/--jobs (int, default WORKERS=8, worker process count); -v/--verbose (store_true, switches logger to DEBUG); --dry-run (store_true, lists "Would process: <path>" for each found file and exits 0). Exit codes: 0 on success or no files found (warning logged); 1 if any file failed; 130 on KeyboardInterrupt.

## Behavior & Invariants
- Discovery prints "Searching for HTML files..." then "Found N HTML file(s)".
- Formatting rule: for each parsed element whose tag is not inline, if the text between the start of the element's line and the element start is non-blank, insert a newline before the element; if text after the element end up to its line end is non-blank, insert a newline after the element. Edits are applied right-to-left so earlier byte offsets stay valid.
- Only inline tags are excluded (BLOCK_TAGS exists but is not consulted); if no edits are produced the content is returned unchanged.
- Logging: loguru to stderr at INFO by default (timestamp - level - message format), DEBUG when -v.
- Parallelism: multiprocessing.Pool with processes=args.jobs, imap_unordered over the file list with chunksize=1; results are tallied as they stream in (modified files print a check-mark line, unchanged ones only log at debug, failures log at error level).
- Final summary block prints files processed, successful, failed, modified, unchanged, total tags formatted, total bytes processed (with thousands separators).
- A file counts as modified only when the formatted text differs from the original; bytes_processed counts the original file length.
- Edge cases: files over MAX_FILE_SIZE and undecodable/unreadable files become failed results without touching disk; symlinks are never traversed; empty paths list means cwd.

## Constraints
Stdlib: argparse, os, pathlib, sys, fnmatch, collections.abc, dataclasses, typing, multiprocessing. Third-party (required): loguru; tree_sitter (Language, Node, Parser) with tspack, or tree_sitter_html as fallback; the import failure path prints install instructions to stderr and exits 1. Shebang: #!/data/data/com.termux/files/usr/bin/env python. Entry point: main() under a __main__ guard, return value passed to SystemExit. Keep the scandir-based walk (not Path.rglob) for slash-free patterns, the stack-based tree traversal, and the temp-plus-replace write strategy. multiprocessing is imported inside main().

## Known Issues
- BLOCK_TAGS and CHUNK_SIZE are defined but never used; keep them as documented constants or omit, but do not make behavior depend on them.
- An unused local (last_end) appears in the edit-collection routine; the implementation must not rely on it.
"""

import argparse
from collections.abc import Iterator
from dataclasses import dataclass
from fnmatch import fnmatchcase
import os
from pathlib import Path
import sys
from typing import Tuple

from loguru import logger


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
    from tree_sitter import Language, Node, Parser
    import tspack
except ImportError:
    try:
        from tree_sitter import Language, Node, Parser
        import tree_sitter_html as ts_html
    except ImportError:
        print("Error: Required packages not installed.", file=sys.stderr)
        print("Install with: pip install tree-sitter tspack (or tree-sitter-html)", file=sys.stderr)
        sys.exit(1)

# Configuration
HTML_EXTENSIONS = {".html", ".htm", ".xhtml"}
MAX_FILE_SIZE = 50 * 1024 * 1024
WORKERS = 8
CHUNK_SIZE = 1024 * 1024
logger.remove()
logger.add(sys.stderr, level="INFO", format="{time:YYYY-MM-DD HH:mm:SS} - {level} - {message}")


@dataclass
class ProcessingResult:
    path: Path
    success: bool
    error: str | None = None
    bytes_processed: int = 0
    tags_formatted: int = 0
    was_modified: bool = False


class HTMLFormatter:
    BLOCK_TAGS = {
        "html",
        "head",
        "body",
        "div",
        "p",
        "span",
        "section",
        "article",
        "header",
        "footer",
        "nav",
        "aside",
        "main",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "ul",
        "ol",
        "li",
        "table",
        "thead",
        "tbody",
        "tfoot",
        "tr",
        "td",
        "th",
        "form",
        "input",
        "button",
        "select",
        "option",
        "textarea",
        "label",
        "fieldset",
        "legend",
        "script",
        "style",
        "link",
        "meta",
        "title",
        "br",
        "hr",
        "img",
        "a",
        "iframe",
        "video",
        "audio",
        "source",
        "canvas",
        "svg",
        "template",
        "slot",
        "custom-element",
    }

    INLINE_TAGS = {"b", "i", "u", "em", "strong", "code", "small", "sub", "sup"}

    def __init__(self):
        try:
            try:
                self.HTML_LANGUAGE = tspack.get_language("html")
            except (ImportError, LookupError, NameError):
                self.HTML_LANGUAGE = Language(ts_html.language())
            self.parser = Parser(self.HTML_LANGUAGE)
        except Exception as e:
            raise RuntimeError(f"Failed to initialize Tree-sitter parser: {e}")

    def format_html(self, source_code: str) -> tuple[str, int]:
        if not source_code.strip():
            return source_code, 0

        try:
            tree = self.parser.parse(bytes(source_code, "utf8"))

            edits = self._collect_edits(tree.root_node, source_code)

            if not edits:
                return source_code, 0

            edits.sort(key=lambda x: x[0], reverse=True)
            result = source_code

            for pos, insert_text, delete_count in edits:
                result = result[:pos] + insert_text + result[pos + delete_count :]

            result = self._cleanup_blank_lines(result)

            return result, len(edits)

        except Exception as e:
            logger.error(f"Error formatting HTML: {e}")
            return source_code, 0

    def _collect_edits(self, node: Node, source: str) -> list[tuple[int, str, int]]:
        edits = []

        stack = [node]
        last_end = 0

        while stack:
            current = stack.pop()

            if current.type == "element":
                tag_name = self._get_tag_name(current, source)

                if tag_name and self._should_format_tag(tag_name):
                    start_byte = current.start_byte
                    end_byte = current.end_byte

                    line_start = source.rfind("\n", 0, start_byte) + 1
                    prefix = source[line_start:start_byte]

                    if prefix.strip() and not prefix.strip().endswith("\n"):
                        edits.append((start_byte, "\n", 0))

                    next_newline = source.find("\n", end_byte)
                    if next_newline == -1:
                        next_newline = len(source)

                    suffix = source[end_byte:next_newline]
                    if suffix.strip():
                        edits.append((end_byte, "\n", 0))

            for child in reversed(current.children):
                stack.append(child)

        return edits

    def _get_tag_name(self, element_node: Node, source: str) -> str | None:
        for child in element_node.children:
            if child.type == "start_tag":
                for tag_child in child.children:
                    if tag_child.type == "tag_name":
                        return source[tag_child.start_byte : tag_child.end_byte].lower()
        return None

    def _should_format_tag(self, tag_name: str) -> bool:

        return tag_name not in self.INLINE_TAGS

    def _cleanup_blank_lines(self, text: str) -> str:
        lines = text.split("\n")
        result = []
        blank_count = 0

        for line in lines:
            if line.strip():
                blank_count = 0
                result.append(line)
            else:
                blank_count += 1
                if blank_count <= 1:
                    result.append(line)

        return "\n".join(result)


def read_file_safe(path: Path, max_size: int = MAX_FILE_SIZE) -> str | None:
    try:
        file_size = path.stat().st_size
        if file_size > max_size:
            logger.warning(f"File too large ({file_size} bytes): {path}")
            return None

        try:
            content = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            logger.debug(f"UTF-8 decode failed, trying latin-1: {path}")
            content = path.read_text(encoding="latin-1")

        return content

    except OSError as e:
        logger.error(f"Failed to read {path}: {e}")
        return None
    except Exception as e:
        logger.error(f"Unexpected error reading {path}: {e}")
        return None


def write_file_atomic(path: Path, content: str) -> bool:
    temp_path = path.with_suffix(path.suffix + ".tmp")

    try:
        temp_path.write_text(content, encoding="utf-8")

        temp_path.replace(path)
        return True

    except Exception as e:
        logger.error(f"Failed to write {path}: {e}")

        try:
            if temp_path.exists():
                temp_path.unlink()
        except Exception:
            pass
        return False


def find_html_files(paths: list[Path]) -> Iterator[Path]:
    if not paths:
        paths = [Path.cwd()]

    seen = set()

    for path in paths:
        try:
            if path.is_file():
                if path.suffix.lower() in HTML_EXTENSIONS and path not in seen:
                    seen.add(path)
                    yield path
            elif path.is_dir():
                for html_file in rglob(path, "*"):
                    if html_file.is_file() and html_file.suffix.lower() in HTML_EXTENSIONS and html_file not in seen:
                        seen.add(html_file)
                        yield html_file
            else:
                logger.warning(f"Path does not exist: {path}")

        except (OSError, PermissionError) as e:
            logger.error(f"Error accessing {path}: {e}")
            continue


def process_file(path: Path) -> ProcessingResult:
    try:
        content = read_file_safe(path)
        if content is None:
            return ProcessingResult(path=path, success=False, error="Failed to read file")

        formatter = HTMLFormatter()
        formatted, tag_count = formatter.format_html(content)

        was_modified = formatted != content

        if was_modified and not write_file_atomic(path, formatted):
            return ProcessingResult(
                path=path,
                success=False,
                error="Failed to write file",
                bytes_processed=len(content),
                tags_formatted=tag_count,
            )

        return ProcessingResult(
            path=path, success=True, bytes_processed=len(content), tags_formatted=tag_count, was_modified=was_modified
        )

    except Exception as e:
        logger.error(f"Unexpected error processing {path}: {e}")
        return ProcessingResult(path=path, success=False, error=str(e))


def main() -> int:

    import multiprocessing as mp

    parser = argparse.ArgumentParser(
        description="Format HTML files so every tag starts on a new line",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s                    # Process current directory recursively
  %(prog)s file.html          # Process single file
  %(prog)s dir1/ dir2/        # Process multiple directories
  %(prog)s *.html             # Process all HTML files in current dir
        """,
    )

    parser.add_argument(
        "paths", nargs="*", type=Path, help="Files or directories to process (default: current directory)"
    )

    parser.add_argument(
        "-j", "--jobs", type=int, default=WORKERS, help=f"Number of parallel workers (default: {WORKERS})"
    )

    parser.add_argument("-v", "--verbose", action="store_true", help="Enable verbose logging")

    parser.add_argument("--dry-run", action="store_true", help="Show what would be done without modifying files")

    args = parser.parse_args()

    if args.verbose:
        logger.remove()
        logger.add(sys.stderr, level="DEBUG", format="{time:YYYY-MM-DD HH:mm:SS} - {level} - {message}")

    print("Searching for HTML files...")
    html_files = list(find_html_files(args.paths))

    if not html_files:
        logger.warning("No HTML files found")
        return 0

    print(f"Found {len(html_files)} HTML file(s)")

    if args.dry_run:
        for f in html_files:
            print(f"Would process: {f}")
        return 0

    success_count = 0
    failed_count = 0
    modified_count = 0
    total_bytes = 0
    total_tags = 0

    try:
        with mp.Pool(processes=args.jobs) as pool:
            for result in pool.imap_unordered(process_file, html_files, chunksize=1):
                if result.success:
                    success_count += 1
                    total_bytes += result.bytes_processed
                    total_tags += result.tags_formatted

                    if result.was_modified:
                        modified_count += 1
                        print(f"✓ Formatted: {result.path}")
                    else:
                        logger.debug(f"✓ Already formatted: {result.path}")
                else:
                    failed_count += 1
                    logger.error(f"✗ Failed: {result.path} - {result.error}")

    except KeyboardInterrupt:
        logger.warning("\nInterrupted by user")
        return 130
    except Exception as e:
        logger.error(f"Fatal error: {e}")
        return 1

    print("\n" + "=" * 60)
    print("SUMMARY")
    print("=" * 60)
    print(f"Files processed:  {success_count + failed_count}")
    print(f"  Successful:     {success_count}")
    print(f"  Failed:         {failed_count}")
    print(f"  Modified:       {modified_count}")
    print(f"  Unchanged:      {success_count - modified_count}")
    print(f"Total tags formatted: {total_tags}")
    print(f"Total bytes processed: {total_bytes:,}")

    return 0 if failed_count == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
