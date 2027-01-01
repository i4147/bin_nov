#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement fmt, a unified Termux CLI that lists oversized HTML files and beautifies HTML/CSS/JS/JSON files through four backends (tree-sitter tag spacing, jsbeautifier, prettier subprocess, BeautifulSoup/cssbeautifier/yapf mix), with parallel execution, atomic writes, and an optional error-quarantine directory.

## Goal
One CLI merges 8 legacy scripts. list-large prints HTML files over a size threshold under given paths (default home); format discovers candidates by extension, applies the chosen backend (possibly in parallel), rewrites changed files atomically, optionally quarantines failures, prints a summary. Backends: treesitter inserts newlines around block-level HTML tags; jsbeautifier formats JS/CSS/HTML/JSON in-process; prettier shells out to prettier or npx prettier; prettify uses BeautifulSoup for HTML, cssbeautifier for CSS, yapf for JS.

## Interface
Constants: _RGLIB_SKIP_DIRS (VCS dirs, __pycache__, caches, venvs, node_modules, site-packages, dist, build, target, IDE dirs, .gradle); HTML_EXTS = {.html, .htm, .xhtml}; JSBEAUTIFIER_EXTS = {.js, .css, .html, .htm, .json}; PRETTIER_EXTS = {.js, .css, .html, .json, .mjs, .cjs, .ts, .jsx, .tsx}; PRETTIFY_EXTS = {.html, .htm, .css, .js}; DEFAULT_EXTS_BY_TOOL maps tool to its set. FileResult dataclass: path: Path, success: bool, modified: bool = False, bytes_processed: int = 0, detail: int = 0, error: Optional[str] = None.

Functions:
- rglob(root, pattern="*", skip_dirs=None): scandir-based recursive matcher: never follows symlinks, skips skip_dirs names by default, fnmatch on entry names, ignores unreadable directories, pathlib delegation only for slashed patterns.
- read_text(path: Path, max_bytes: int = 0) -> Optional[str]: reject files over max_bytes (warning) when nonzero; decode utf-8, latin-1 fallback; OSError logs, returns None.
- atomic_write(path: Path, text: str) -> bool: write a sibling .tmp file as utf-8, atomically replace the target; failure removes the temp, logs, returns False.
- discover(paths: Sequence[Path], exts: set[str], skip_dir_names: Iterable[str] = ()) -> list[Path]: direct files matched by lowercase suffix; directories rglob-walked, filtered by suffix and any skip_dir_names path component; deduplicated by resolved path; missing paths warn.
- _unique_path(target: Path) -> Path: first unused stem_1suffix variant; _move_to_error(path: Path, dest_dir: str) -> None: create dest_dir beside the file, move it there under a unique name; failures logged, never raised.
- HtmlTagFormatter (below), cached in a module singleton via _get_formatter().
- _beautify_treesitter(path: Path, *, max_bytes: int = 52428800) -> FileResult; _beautify_jsbeautifier(path: Path, *, indent_size: int = 4, json_indent: int = 4) -> FileResult; _beautify_prettier(path: Path, *, use_npx: bool = False, translate_path: bool = False, timeout: int = 300) -> FileResult; _beautify_prettify(path: Path) -> FileResult.
- run_batch(paths: Sequence[Path], worker: Callable[[Path], FileResult], *, jobs: int = 8, executor: str = "process", progress: bool = False, move_errors_dir: Optional[str] = None) -> dict[str, int], stats keys ok, fail, modified, bytes, detail.
- cmd_list_large(args) -> int; _normalise_exts(raw, tool) -> set[str]; _make_worker(args) -> Callable; cmd_format(args) -> int; build_parser() -> argparse.ArgumentParser; main(argv: Optional[Sequence[str]] = None) -> int.

HtmlTagFormatter: INLINE_TAGS is the frozen set {b, i, u, em, strong, code, small, sub, sup}. Construction builds a tree-sitter HTML Parser via tspack get_language(html), falling back to a tree_sitter Language wrapping the tree_sitter_html capsule; failure raises RuntimeError. format(src) -> tuple[str, int]: empty input returns unchanged with zero edits; parse as utf-8 bytes; insert one newline before each non-inline element start when text precedes it on the same line, and after its end tag when non-whitespace follows (zero-length edits); apply edits last position first; collapse consecutive blank lines to at most one; return the new text and edit count; internal errors log and return the original with zero edits.

CLI (prog fmt, RawDescriptionHelpFormatter, epilog maps the 8 legacy scripts): global -v/--verbose. list-large: paths (nargs *, default home), --min-size-mb float 1.0; prints files (relative to home when possible) over the threshold; always exit 0. format: paths (nargs *, default cwd); --tool required, choices treesitter, jsbeautifier, prettier, prettify; -e/--ext (nargs *, overrides defaults, lowercase, dot added); -j/--jobs int 8; --executor choices auto, process, thread, serial default auto (auto: thread for prettier, else process); --dry-run; --progress (tqdm bar, warning when tqdm missing); --move-errors-to DIR; --skip-dir (nargs *, dir names to skip); backend-specific --max-bytes int 50 MiB (treesitter), --indent-size int 4 and --json-indent int 4 (jsbeautifier), --npx, --translate-path, --timeout int 300 (prettier). Exit codes: 0 success or nothing to do; 1 any file failed; 130 on KeyboardInterrupt.

## Behavior & Invariants
- Backends: treesitter reads with the size cap, reports edit count in detail; jsbeautifier re-serializes .json with the JSON indent (invalid JSON = failed result, file untouched), dispatching to css, html, or beautify by extension; prettier runs prettier --write (optionally via npx, optionally rewriting /storage/emulated/0 to /sdcard) with capture_output and the timeout; missing binary, timeout, nonzero exit (stderr or stdout as message) are failures; modification = st_mtime_ns changed; prettify dispatches by extension; unknown extensions report success unchanged. Missing third-party imports become failed results with a Missing dependency message.
- Writes: content-producing backends write only when output differs, via atomic_write; prettier writes itself, observed via mtime.
- Quarantine: --move-errors-to joins the skip list (quarantined files never rescanned); failed files move beside their original under a unique name; failures log without raising.
- Parallelism: serial when executor is serial or jobs <= 1, else ThreadPool/ProcessPoolExecutor with jobs workers; results handled as futures complete; worker exceptions propagate (KeyboardInterrupt at format level returns 130); the progress bar always closes.
- Output: format prints the discovered count, one line per modified file, then a summary: processed, successful, failed, modified, unchanged, tags formatted when nonzero, bytes with separators.
- Logging: loguru, default sinks removed, one stderr sink at DEBUG (verbose) or INFO, timestamped; per-file failures log at ERROR.

## Constraints
- ; from __future__ import annotations at top.
- Stdlib: argparse, collections.abc, dataclasses, fnmatch, functools (partial), json, os, pathlib, shutil, subprocess, sys, typing, concurrent.futures.
- tspack (tree-sitter bridge, not in this repo) is imported at module level; get_language(name) -> Language raises ImportError/LookupError when unavailable. loguru is the logging facade, lazily imported. Lazy imports: tree_sitter (Language, Parser; Parser takes the language) and tree_sitter_html (capsule) for treesitter; jsbeautifier (default_options with indent_size, css, html, beautify); bs4 (BeautifulSoup, html.parser, prettify), cssbeautifier (beautify), yapf.yapf_api (FormatCode returning a code, changed tuple) for prettify; tqdm optional.
- Keep the collect-edits, sort-descending, splice strategy and singleton formatter cache; the hot path is parse-bound, never re-parse per edit.
"""

from __future__ import annotations
import argparse
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass
from fnmatch import fnmatchcase
from functools import partial
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Optional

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


HTML_EXTS: set[str] = {".html", ".htm", ".xhtml"}
JSBEAUTIFIER_EXTS: set[str] = {".js", ".css", ".html", ".htm", ".json"}
PRETTIER_EXTS: set[str] = {".js", ".css", ".html", ".json", ".mjs", ".cjs", ".ts", ".jsx", ".tsx"}
PRETTIFY_EXTS: set[str] = {".html", ".htm", ".css", ".js"}

DEFAULT_EXTS_BY_TOOL: dict[str, set[str]] = {
    "treesitter": HTML_EXTS,
    "jsbeautifier": JSBEAUTIFIER_EXTS,
    "prettier": PRETTIER_EXTS,
    "prettify": PRETTIFY_EXTS,
}


@dataclass
class FileResult:
    path: Path
    success: bool
    modified: bool = False
    bytes_processed: int = 0
    detail: int = 0
    error: Optional[str] = None


def read_text(path: Path, max_bytes: int = 0) -> Optional[str]:
    from loguru import logger

    try:
        if max_bytes and path.stat().st_size > max_bytes:
            logger.warning("File too large ({} bytes): {}", path.stat().st_size, path)
            return None
        try:
            return path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            logger.debug("UTF-8 decode failed, trying latin-1: {}", path)
            return path.read_text(encoding="latin-1")
    except OSError as exc:
        logger.error("Failed to read {}: {}", path, exc)
        return None


def atomic_write(path: Path, text: str) -> bool:
    from loguru import logger

    tmp = path.with_suffix(path.suffix + ".tmp")
    try:
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(path)
        return True
    except Exception as exc:
        logger.error("Failed to write {}: {}", path, exc)
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass
        return False


def discover(paths: Sequence[Path], exts: set[str], skip_dir_names: Iterable[str] = ()) -> list[Path]:
    from loguru import logger

    seen: set[Path] = set()
    skip = set(skip_dir_names)
    out: list[Path] = []
    for raw in paths:
        p = Path(raw)
        if p.is_file():
            if p.suffix.lower() in exts and p.resolve() not in seen:
                seen.add(p.resolve())
                out.append(p)
        elif p.is_dir():
            for f in rglob(p, "*"):
                if not f.is_file() or f.suffix.lower() not in exts:
                    continue
                if skip and any(part in skip for part in f.parts):
                    continue
                key = f.resolve()
                if key in seen:
                    continue
                seen.add(key)
                out.append(f)
        else:
            logger.warning("Path does not exist: {}", p)
    return out


def _unique_path(target: Path) -> Path:
    if not target.exists():
        return target
    stem, suffix = target.stem, target.suffix
    n = 1
    while True:
        cand = target.with_name(f"{stem}_{n}{suffix}")
        if not cand.exists():
            return cand
        n += 1


def _move_to_error(path: Path, dest_dir: str) -> None:
    from loguru import logger

    target_dir = path.parent / dest_dir
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
        dest = _unique_path(target_dir / path.name)
        shutil.move(str(path), str(dest))
    except Exception as exc:
        logger.error("Failed to move {} -> {}: {}", path, target_dir, exc)


class HtmlTagFormatter:
    INLINE_TAGS: frozenset[str] = frozenset({"b", "i", "u", "em", "strong", "code", "small", "sub", "sup"})

    def __init__(self) -> None:
        from tree_sitter import Language, Parser
        import tree_sitter_html as ts_html

        try:
            try:
                self._language = tspack.get_language("html")
            except (ImportError, LookupError):
                self._language = Language(ts_html.language())
            self._parser = Parser(self._language)
        except Exception as exc:  # pragma: no cover - init errors are env-specific
            raise RuntimeError(f"Failed to initialize Tree-sitter parser: {exc}") from exc

    def format(self, src: str) -> tuple[str, int]:
        from loguru import logger

        if not src.strip():
            return src, 0
        try:
            tree = self._parser.parse(src.encode("utf-8"))
            edits = self._collect_edits(tree.root_node, src)
            if not edits:
                return src, 0
            edits.sort(key=lambda e: e[0], reverse=True)
            out = src
            for pos, replacement, length in edits:
                out = out[:pos] + replacement + out[pos + length :]
            return self._collapse_blank_lines(out), len(edits)
        except Exception as exc:
            logger.error("Error formatting HTML: {}", exc)
            return src, 0

    def _collect_edits(self, root, src: str) -> list[tuple[int, str, int]]:
        edits: list[tuple[int, str, int]] = []
        stack = [root]
        while stack:
            node = stack.pop()
            if node.type == "element":
                tag = self._tag_name(node, src)
                if tag and tag not in self.INLINE_TAGS:
                    start, end = node.start_byte, node.end_byte

                    line_start = src.rfind("\n", 0, start) + 1
                    prefix = src[line_start:start]
                    if prefix.strip() and not prefix.strip().endswith("\n"):
                        edits.append((start, "\n", 0))

                    nl = src.find("\n", end)
                    if nl == -1:
                        nl = len(src)
                    suffix = src[end:nl]
                    if suffix.strip():
                        edits.append((end, "\n", 0))
            for child in reversed(node.children):
                stack.append(child)
        return edits

    @staticmethod
    def _tag_name(element_node, src: str) -> Optional[str]:
        for child in element_node.children:
            if child.type == "start_tag":
                for sub in child.children:
                    if sub.type == "tag_name":
                        return src[sub.start_byte : sub.end_byte].lower()
        return None

    @staticmethod
    def _collapse_blank_lines(text: str) -> str:
        out: list[str] = []
        blank_run = 0
        for line in text.split("\n"):
            if line.strip():
                blank_run = 0
                out.append(line)
            else:
                blank_run += 1
                if blank_run <= 1:
                    out.append(line)
        return "\n".join(out)


_FORMATTER_CACHE: Optional[HtmlTagFormatter] = None


def _get_formatter() -> HtmlTagFormatter:
    global _FORMATTER_CACHE
    if _FORMATTER_CACHE is None:
        _FORMATTER_CACHE = HtmlTagFormatter()
    return _FORMATTER_CACHE


def _beautify_treesitter(path: Path, *, max_bytes: int = 50 * 1024 * 1024) -> FileResult:
    src = read_text(path, max_bytes=max_bytes)
    if src is None:
        return FileResult(path, success=False, error="Failed to read file")
    try:
        formatter = _get_formatter()
    except RuntimeError as exc:
        return FileResult(path, success=False, error=str(exc))
    out, count = formatter.format(src)
    modified = out != src
    if modified and not atomic_write(path, out):
        return FileResult(path, success=False, error="Failed to write file")
    return FileResult(path, success=True, modified=modified, bytes_processed=len(src), detail=count)


def _beautify_jsbeautifier(path: Path, *, indent_size: int = 4, json_indent: int = 4) -> FileResult:
    import jsbeautifier

    src = read_text(path)
    if src is None:
        return FileResult(path, success=False, error="Failed to read file")

    ext = path.suffix.lower()
    try:
        if ext == ".json":
            try:
                data = json.loads(src)
            except json.JSONDecodeError as exc:
                return FileResult(path, success=False, error=f"Invalid JSON: {exc}")
            out = json.dumps(data, indent=json_indent)
        else:
            opts = jsbeautifier.default_options()
            opts.indent_size = indent_size
            if ext == ".css":
                out = jsbeautifier.css(src, opts)
            elif ext in (".html", ".htm"):
                out = jsbeautifier.html(src, opts)
            else:
                out = jsbeautifier.beautify(src, opts)
    except ImportError as exc:
        return FileResult(path, success=False, error=f"Missing dependency: {exc}")
    except Exception as exc:
        return FileResult(path, success=False, error=str(exc))

    modified = out != src
    if modified and not atomic_write(path, out):
        return FileResult(path, success=False, error="Failed to write file")
    return FileResult(path, success=True, modified=modified, bytes_processed=len(src))


def _beautify_prettier(
    path: Path, *, use_npx: bool = False, translate_path: bool = False, timeout: int = 300
) -> FileResult:
    target = str(path)
    if translate_path:
        target = target.replace("/storage/emulated/0", "/sdcard")

    cmd = (["npx", "prettier", "--write"] if use_npx else ["prettier", "--write"]) + [target]

    try:
        before = path.stat().st_mtime_ns
    except OSError:
        before = 0

    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError as exc:
        return FileResult(path, success=False, error=f"prettier not found: {exc}")
    except subprocess.TimeoutExpired:
        return FileResult(path, success=False, error="Timeout")
    except Exception as exc:
        return FileResult(path, success=False, error=str(exc))

    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "Unknown error").strip()
        return FileResult(path, success=False, error=err)

    try:
        after = path.stat().st_mtime_ns
    except OSError:
        after = before
    return FileResult(path, success=True, modified=(before != after))


def _beautify_prettify(path: Path) -> FileResult:
    from bs4 import BeautifulSoup
    import cssbeautifier
    import yapf

    src = read_text(path)
    if src is None:
        return FileResult(path, success=False, error="Failed to read file")

    ext = path.suffix.lower()
    try:
        if ext in (".html", ".htm"):
            out = BeautifulSoup(src, "html.parser").prettify()
        elif ext == ".css":
            out = cssbeautifier.beautify(src)
        elif ext == ".js":
            out, _ = yapf.yapf_api.FormatCode(src)
        else:
            return FileResult(path, success=True, modified=False)
    except ImportError as exc:
        return FileResult(path, success=False, error=f"Missing dependency: {exc}")
    except Exception as exc:
        return FileResult(path, success=False, error=str(exc))

    modified = out != src
    if modified and not atomic_write(path, out):
        return FileResult(path, success=False, error="Failed to write file")
    return FileResult(path, success=True, modified=modified, bytes_processed=len(src))


def run_batch(
    paths: Sequence[Path],
    worker: Callable[[Path], FileResult],
    *,
    jobs: int = 8,
    executor: str = "process",
    progress: bool = False,
    move_errors_dir: Optional[str] = None,
) -> dict[str, int]:
    from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed
    from loguru import logger
    from tqdm import tqdm

    stats = {"ok": 0, "fail": 0, "modified": 0, "bytes": 0, "detail": 0}

    pbar = None
    if progress:
        try:
            pbar = tqdm(total=len(paths), desc="Formatting", unit="file")
        except ImportError:
            logger.warning("tqdm not installed; --progress will be ignored")

    def handle(result: FileResult) -> None:
        if result.success:
            stats["ok"] += 1
            stats["bytes"] += result.bytes_processed
            stats["detail"] += result.detail
            if result.modified:
                stats["modified"] += 1
                print(f"✓ Formatted: {result.path}")
            else:
                logger.debug("✓ Already formatted: {}", result.path)
        else:
            stats["fail"] += 1
            logger.error("✗ Failed: {} - {}", result.path, result.error)
            if move_errors_dir:
                _move_to_error(result.path, move_errors_dir)
        if pbar is not None:
            pbar.update(1)

    try:
        if executor == "serial" or jobs <= 1:
            for p in paths:
                handle(worker(p))
        elif executor == "thread":
            with ThreadPoolExecutor(max_workers=jobs) as pool:
                futures = {pool.submit(worker, p): p for p in paths}
                for fut in as_completed(futures):
                    handle(fut.result())
        else:  # "process"
            with ProcessPoolExecutor(max_workers=jobs) as pool:
                futures = {pool.submit(worker, p): p for p in paths}
                for fut in as_completed(futures):
                    handle(fut.result())
    finally:
        if pbar is not None:
            pbar.close()

    return stats


def cmd_list_large(args: argparse.Namespace) -> int:
    from loguru import logger

    root = Path.home()
    min_bytes = int(args.min_size_mb * 1024 * 1024)
    paths = args.paths or [root]
    for f in discover(paths, HTML_EXTS):
        try:
            if f.stat().st_size > min_bytes:
                try:
                    shown = f.relative_to(root)
                except ValueError:
                    shown = f
                print(shown)
        except OSError as exc:
            logger.debug("stat failed for {}: {}", f, exc)
    return 0


def _normalise_exts(raw: Optional[Sequence[str]], tool: str) -> set[str]:
    if not raw:
        return set(DEFAULT_EXTS_BY_TOOL[tool])
    out: set[str] = set()
    for e in raw:
        e = e.strip().lower()
        if not e:
            continue
        out.add(e if e.startswith(".") else "." + e)
    return out


def _make_worker(args: argparse.Namespace) -> Callable[[Path], FileResult]:
    tool = args.tool
    if tool == "treesitter":
        return partial(_beautify_treesitter, max_bytes=args.max_bytes)
    if tool == "jsbeautifier":
        return partial(_beautify_jsbeautifier, indent_size=args.indent_size, json_indent=args.json_indent)
    if tool == "prettier":
        return partial(_beautify_prettier, use_npx=args.npx, translate_path=args.translate_path, timeout=args.timeout)
    if tool == "prettify":
        return _beautify_prettify
    raise ValueError(f"Unknown tool: {tool}")


def cmd_format(args: argparse.Namespace) -> int:
    from loguru import logger

    exts = _normalise_exts(args.ext, args.tool)

    skip_dirs = list(args.skip_dir or [])
    if args.move_errors_to and args.move_errors_to not in skip_dirs:
        skip_dirs.append(args.move_errors_to)

    targets = discover(args.paths or [Path.cwd()], exts, skip_dir_names=skip_dirs)
    if not targets:
        logger.warning("No matching files found")
        return 0

    print(f"Found {len(targets)} file(s)")

    if args.dry_run:
        for p in targets:
            print(f"Would process: {p}")
        return 0

    worker = _make_worker(args)

    executor = args.executor
    if executor == "auto":
        executor = "thread" if args.tool == "prettier" else "process"

    try:
        stats = run_batch(
            targets,
            worker,
            jobs=args.jobs,
            executor=executor,
            progress=args.progress,
            move_errors_dir=args.move_errors_to,
        )
    except KeyboardInterrupt:
        logger.warning("Interrupted by user")
        return 130

    total = stats["ok"] + stats["fail"]
    print("\n" + "=" * 60)
    print("SUMMARY")
    print("=" * 60)
    print(f"Files processed:  {total}")
    print(f"  Successful:     {stats['ok']}")
    print(f"  Failed:         {stats['fail']}")
    print(f"  Modified:       {stats['modified']}")
    print(f"  Unchanged:      {stats['ok'] - stats['modified']}")
    if stats["detail"]:
        print(f"Total tags formatted: {stats['detail']}")
    print(f"Total bytes processed: {stats['bytes']:,}")
    return 0 if stats["fail"] == 0 else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="fmt",
        description="Unified HTML/CSS/JS/JSON formatter (merges 8 scripts).",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Original-script mapping:\n"
            "  bightml.py     -> list-large --min-size-mb 1\n"
            "  htmlformat.py  -> format --tool treesitter\n"
            "  pret3.py       -> format --tool jsbeautifier --ext .js .css .html\n"
            "  pret4.py       -> format --tool prettier --move-errors-to error\n"
            "  pretp.py       -> format --tool prettier --npx --progress --executor thread\n"
            "  pretret.py     -> format --tool prettier --translate-path\n"
            "  prettify.py    -> format --tool prettify\n"
            "  pypret.py      -> format --tool jsbeautifier --ext .js .html .css .json"
        ),
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="Enable debug logging.")

    sub = parser.add_subparsers(dest="command", required=True)

    ll = sub.add_parser("list-large", help="List HTML files larger than a size threshold (bightml.py).")
    ll.add_argument("paths", nargs="*", type=Path, default=None, help="Files or directories to scan (default: $HOME).")
    ll.add_argument("--min-size-mb", type=float, default=1.0, help="Minimum size in MiB (default: 1.0).")

    fmt = sub.add_parser("format", help="Beautify / reformat files using the selected backend.")
    fmt.add_argument(
        "paths", nargs="*", type=Path, default=None, help="Files or directories to process (default: cwd)."
    )
    fmt.add_argument(
        "--tool",
        required=True,
        choices=["treesitter", "jsbeautifier", "prettier", "prettify"],
        help="Formatting backend.",
    )
    fmt.add_argument("-e", "--ext", nargs="*", default=None, help="Override file extensions (e.g. --ext .js .css).")
    fmt.add_argument("-j", "--jobs", type=int, default=8, help="Number of parallel workers (default: 8).")
    fmt.add_argument(
        "--executor",
        choices=["auto", "process", "thread", "serial"],
        default="auto",
        help="Parallelism strategy (default: auto).",
    )
    fmt.add_argument(
        "--dry-run", action="store_true", help="List files that would be processed without modifying them."
    )
    fmt.add_argument("--progress", action="store_true", help="Show a tqdm progress bar (requires tqdm).")
    fmt.add_argument(
        "--move-errors-to", default=None, metavar="DIR", help="Move failed files into a DIR next to them (pret4.py)."
    )
    fmt.add_argument(
        "--skip-dir", nargs="*", default=None, metavar="NAME", help="Directory names to skip while scanning."
    )

    # treesitter-only
    fmt.add_argument(
        "--max-bytes",
        type=int,
        default=50 * 1024 * 1024,
        help="tree-sitter: skip files larger than this (default: 50 MiB).",
    )

    # jsbeautifier-only
    fmt.add_argument("--indent-size", type=int, default=4, help="jsbeautifier: indentation width (default: 4).")
    fmt.add_argument(
        "--json-indent", type=int, default=4, help="jsbeautifier: indent for JSON re-serialization (default: 4)."
    )

    # prettier-only
    fmt.add_argument("--npx", action="store_true", help="prettier: invoke via `npx prettier` (pretp.py).")
    fmt.add_argument(
        "--translate-path", action="store_true", help="prettier: rewrite /storage/emulated/0 -> /sdcard (pretret.py)."
    )
    fmt.add_argument(
        "--timeout", type=int, default=300, help="prettier: per-file subprocess timeout in seconds (default: 300)."
    )

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    from loguru import logger

    parser = build_parser()
    args = parser.parse_args(argv)
    logger.remove()
    logger.add(
        sys.stderr, level="DEBUG" if args.verbose else "INFO", format="{time:YYYY-MM-DD HH:mm:SS} - {level} - {message}"
    )

    if args.command == "list-large":
        return cmd_list_large(args)
    if args.command == "format":
        return cmd_format(args)

    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
