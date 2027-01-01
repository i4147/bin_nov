#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI that recursively strips comments from source files of several languages using language-aware, string-safe lexers, rewriting files in place via a fixed pool of 8 worker processes and reporting per-file and total line and byte savings.

## Goal
A Termux/Android command-line tool that removes comments from Rust, TOML, JavaScript/TypeScript (also used for C/C++ headers and sources), Python, Shell, and Lua files. It is string-aware everywhere: it never cuts inside string literals, raw strings, template literals, chars, or long-bracket blocks, and for Python it preserves shebangs, tool pragmas, and docstrings. Files are matched by extension under one or more directory roots (default: current directory), selected by language flags. Output: per-file status lines and a summary with counts of files stripped/clean/error, lines removed, bytes saved (human-readable via dh.fsz), and elapsed seconds, printed through loguru with ANSI colors. Exit codes: 0 on success or when nothing matched, 1 when any file errored, 2 on argparse usage errors (including no language flag given).

## Interface
`from __future__ import annotations` required. Module-level API:
- rglob(root, pattern="*", skip_dirs=None): recursive fnmatch glob built on os.scandir; skips symlinked entries and directory names in skip_dirs (default _RGLIB_SKIP_DIRS, the common heavy-directory set: .git, __pycache__, node_modules, venvs, caches, build, dist, target, IDE dirs); patterns containing "/" delegate to pathlib rglob; unreadable directories contribute nothing.
- @dataclass FileResult with fields path: Path, rel: str, original_lines: int, stripped_lines: int, original_bytes: int, stripped_bytes: int, changed: bool, error: str = "", plus properties lines_removed -> int (original minus stripped lines) and bytes_saved -> int (original minus stripped bytes).
- ANSI color constants RESET, BOLD, DIM, GREEN, YELLOW, CYAN, RED, BLUE, MAGENTA, WHITE (escape sequences), and _c(text: object, *codes: str) -> str which prepends the joined codes and appends the reset.
- Strippers, each (source: str) -> str: strip_rust, strip_toml, strip_js, strip_python, strip_shell, strip_lua; helpers _strip_hash_comment_from_line(line: str) -> str and _strip_shell_comment(line: str) -> str; _collapse_blank_lines(text: str, max_consecutive: int = 1) -> str.
- _PRESERVE_COMMENT: compiled regex matching pragma comments of the form hash, optional space, then one of type, fmt, noqa, pyright, pylint, mypy, ruff followed by a colon or whitespace.
- _STRIPPER_MAP: Final dict extension -> stripper: .rs -> rust; .toml -> toml; .js, .ts, .jsx, .tsx, .mjs, .h, .hh, .hpp, .hxx, .cc, .cxx, .cpp, .c, .cjs -> js; .py -> python; .sh, .bash -> shell; .lua -> lua.
- _EXT_ICON: Final dict of display icons per common extension with a default page icon; _FLAG_EXTS: Final dict flag -> extension list: rs -> [.rs], toml -> [.toml], js -> [.js, .ts, .jsx, .tsx, .mjs, .cjs], py -> [.py], sh -> [.sh, .bash], lua -> [.lua]; _POOL_SIZE: Final int = 8.
- process_file(args: tuple[Path, Path, set[str]]) -> FileResult (picklable worker); print_header(active_exts: set[str]) -> None; print_file_result(r: FileResult) -> None; print_summary(results: list[FileResult], elapsed: float) -> None; build_parser() -> argparse.ArgumentParser; collect_files(dirs: list[str], active_exts: set[str]) -> list[Path]; main() -> int.
CLI contract: prog default, description "Strip comments from source files recursively.", RawDescriptionHelpFormatter; positional dirs (nargs *, default ["."], "Directories to scan (default: current directory)"); one store_true flag per _FLAG_EXTS key (--rs, --toml, --js, --py, --sh, --lua) whose help lists the extensions it enables; --all (store_true) enables every language set. Entry: raise SystemExit(main()).

## Behavior and Invariants
Blank-line policy: after stripping, every stripper collapses runs of 3 or more consecutive newlines down to exactly 2 (at most one blank line between content lines) via _collapse_blank_lines.
Rust: a character-level state machine that keeps verbatim raw strings r followed by N hashes through the matching quote-and-hashes terminator (an unterminated raw string keeps the remainder of the file verbatim), normal double-quoted strings with backslash escapes, and char literals with escapes; nested block comments are removed by depth counting while preserving their newline count; line comments are removed keeping the terminating newline.
TOML: line by line, cut at the first hash outside single- and double-quoted spans (quote state does not carry across lines), preserving the line's trailing newline.
JS/C family: keeps template literals verbatim (backslash-escaped backticks handled), quoted strings with escapes; block comments are replaced by exactly their newline count (an unterminated block comment consumes to end of file); line comments are replaced by a newline. The same routine serves C/C++ extensions via _STRIPPER_MAP.
Python: tokenize-based reconstruction that re-emits the exact inter-token text (via line slicing) so spacing survives. Comments are dropped except shebang comments and _PRESERVE_COMMENT pragmas. Strings: the first string token of the module, if triple quoted (optionally r-prefixed), is kept as the module docstring; every later triple-quoted string that starts its physical line (line stripped begins with the token's first three characters) is treated as a docstring and removed along with its own trailing handling — all other strings are kept. NEWLINE, NL, INDENT, DEDENT, ENCODING, and ENDMARKER tokens are re-emitted. Any tokenize.TokenError returns the source unchanged.
Shell: line-based; line 0 is kept verbatim when it is a shebang; otherwise quotes are tracked (single quote suspends double-quote state, backslash escapes honored outside single quotes so an escaped hash is not a comment) and the line is cut at the first unquoted hash, preserving the newline.
Lua: long-bracket strings of any equal-sign level are kept verbatim (unterminated keeps the rest); quoted strings with escapes; long comments (-- plus long bracket) are removed preserving their newline count (unterminated consumes to EOF); plain -- line comments become a newline.
File processing (process_file): compute rel as the path relative to the CWD, look up the stripper by lowercased suffix, stat for the original byte count, read as UTF-8 with errors="replace", count original lines as newline characters, strip, count the stripped byte length as the UTF-8 encoded size, and when the text changed write it back with a plain UTF-8 write (not atomic). Any exception produces a FileResult with the error text and zeroed counters, never a crash.
Discovery (collect_files): each directory is resolved; non-directories log a yellow warning and are skipped; for every active extension, rglob collects files matching the starred extension, deduplicated, returned sorted.
Parallelism: multiprocessing.Pool with exactly 8 processes, one apply_async per file, results consumed and printed in submission order. Display: header banner showing the sorted targeted extensions; per-file lines with icon, relative path, and a status badge — ERROR (red, with detail), stripped (green) with a "-N lines" badge (or a plus-minus-zero badge when no line changed) and a "-{fsz(bytes)}" badge, or clean (dim). Summary line with total, stripped, clean, and error counts (errors only when nonzero), total lines and bytes saved, and elapsed seconds at two decimals.
Flag selection: --all activates every extension set in _FLAG_EXTS; otherwise the union of the given flags; an empty union is a usage error (parser.error, exit 2).

## Constraints
Stdlib: argparse, collections.abc, dataclasses, fnmatch, io, os, pathlib, re, time, token, tokenize, typing, multiprocessing (imported in main). External: dh.fsz(byte_count) -> human-readable size string; loguru logger with logger.opt(colors=True) (imported inside functions so pool workers stay lean). Required shebang `#!/data/data/com.termux/files/usr/bin/env python` and `from __future__ import annotations`. Keep the hand-written per-language lexers (no comment-stripping libraries), the tokenize-based Python path with exact gap reconstruction, the fixed pool of 8 with apply_async, and plain in-place writes for changed files.

## Known Issues
The stripper map registers the C/C++ family (.c, .cc, .cpp, .cxx, .h, .hh, .hpp, .hxx) but no flag and not even --all selects those extensions (the flag table omits them), so those entries are dormant. The specified contract keeps the dormancy: only the six documented language sets are user-selectable. Also note the module docstring says blank runs collapse "to at most two"; the implemented and specified guarantee is at most one blank line.
"""

from __future__ import annotations
import argparse
from collections.abc import Callable
from dataclasses import dataclass
from fnmatch import fnmatchcase
import io
import os
from pathlib import Path
import re
import time
import token as token_mod
import tokenize
from typing import Final

from dh import fsz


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


@dataclass
class FileResult:
    path: Path
    rel: str
    original_lines: int
    stripped_lines: int
    original_bytes: int
    stripped_bytes: int
    changed: bool
    error: str = ""

    @property
    def lines_removed(self) -> int:
        return self.original_lines - self.stripped_lines

    @property
    def bytes_saved(self) -> int:
        return self.original_bytes - self.stripped_bytes


RESET: Final[str] = "\x1b[0m"
BOLD: Final[str] = "\x1b[1m"
DIM: Final[str] = "\x1b[2m"
GREEN: Final[str] = "\x1b[32m"
YELLOW: Final[str] = "\x1b[33m"
CYAN: Final[str] = "\x1b[36m"
RED: Final[str] = "\x1b[31m"
BLUE: Final[str] = "\x1b[34m"
MAGENTA: Final[str] = "\x1b[35m"
WHITE: Final[str] = "\x1b[97m"


def _c(text: object, *codes: str) -> str:
    return "".join(codes) + str(text) + RESET


def strip_rust(source: str) -> str:
    result: list[str] = []
    i: int = 0
    n: int = len(source)
    in_string: bool = False
    in_raw_string: bool = False
    raw_hashes: int = 0
    in_char: bool = False
    while i < n:
        if not in_string and (not in_raw_string) and (not in_char):
            raw_m = re.match('r(#*)"', source[i:])
            if raw_m:
                raw_hashes = len(raw_m.group(1))
                end_pat = '"' + "#" * raw_hashes
                end_idx = source.find(end_pat, i + len(raw_m.group(0)))
                if end_idx == -1:
                    result.append(source[i:])
                    break
                end_idx += len(end_pat)
                result.append(source[i:end_idx])
                i = end_idx
                continue
        if not in_raw_string and (not in_char) and (source[i] == '"') and (not in_string):
            in_string = True
            result.append(source[i])
            i += 1
            continue
        if in_string:
            if source[i] == "\\" and i + 1 < n:
                result.append(source[i : i + 2])
                i += 2
                continue
            if source[i] == '"':
                in_string = False
            result.append(source[i])
            i += 1
            continue
        if not in_raw_string and source[i] == "'" and (not in_char):
            in_char = True
            result.append(source[i])
            i += 1
            continue
        if in_char:
            if source[i] == "\\" and i + 1 < n:
                result.append(source[i : i + 2])
                i += 2
                continue
            if source[i] == "'":
                in_char = False
            result.append(source[i])
            i += 1
            continue
        if source[i : i + 2] == "/*":
            depth = 1
            j = i + 2
            while j < n and depth:
                if source[j : j + 2] == "/*":
                    depth += 1
                    j += 2
                elif source[j : j + 2] == "*/":
                    depth -= 1
                    j += 2
                else:
                    j += 1
            newlines = source[i:j].count("\n")
            result.append("\n" * newlines)
            i = j
            continue
        if source[i : i + 2] == "//":
            end = source.find("\n", i)
            if end == -1:
                i = n
            else:
                result.append("\n")
                i = end + 1
            continue
        result.append(source[i])
        i += 1
    return _collapse_blank_lines("".join(result))


def strip_toml(source: str) -> str:
    output: list[str] = []
    for raw_line in source.splitlines(keepends=True):
        output.append(_strip_hash_comment_from_line(raw_line))
    return _collapse_blank_lines("".join(output))


def _strip_hash_comment_from_line(line: str) -> str:
    result: list[str] = []
    in_sq: bool = False
    in_dq: bool = False
    i: int = 0
    while i < len(line):
        ch = line[i]
        if ch == "'" and (not in_dq):
            in_sq = not in_sq
            result.append(ch)
        elif ch == '"' and (not in_sq):
            in_dq = not in_dq
            result.append(ch)
        elif ch == "#" and (not in_sq) and (not in_dq):
            nl = "\n" if line.endswith("\n") else ""
            result.append(nl)
            return "".join(result)
        else:
            result.append(ch)
        i += 1
    return "".join(result)


def strip_js(source: str) -> str:
    result: list[str] = []
    i: int = 0
    n: int = len(source)
    while i < n:
        if source[i] == "`":
            end = i + 1
            while end < n:
                if source[end] == "\\":
                    end += 2
                elif source[end] == "`":
                    end += 1
                    break
                else:
                    end += 1
            result.append(source[i:end])
            i = end
            continue
        if source[i] in ('"', "'"):
            q = source[i]
            result.append(q)
            i += 1
            while i < n:
                if source[i] == "\\" and i + 1 < n:
                    result.append(source[i : i + 2])
                    i += 2
                elif source[i] == q:
                    result.append(q)
                    i += 1
                    break
                else:
                    result.append(source[i])
                    i += 1
            continue
        if source[i : i + 2] == "/*":
            j = source.find("*/", i + 2)
            if j == -1:
                newlines = source[i:].count("\n")
                result.append("\n" * newlines)
                break
            newlines = source[i : j + 2].count("\n")
            result.append("\n" * newlines)
            i = j + 2
            continue
        if source[i : i + 2] == "//":
            end = source.find("\n", i)
            if end == -1:
                break
            result.append("\n")
            i = end + 1
            continue
        result.append(source[i])
        i += 1
    return _collapse_blank_lines("".join(result))


_PRESERVE_COMMENT: Final[re.Pattern[str]] = re.compile(r"^\s*#\s*(type|fmt|noqa|pyright|pylint|mypy|ruff)\s*[:\s]")


def strip_python(source: str) -> str:
    try:
        tokens = list(tokenize.generate_tokens(io.StringIO(source).readline))
    except tokenize.TokenError:
        return source
    result: list[str] = []
    prev_end: tuple[int, int] = (1, 0)
    module_docstring_done: bool = False
    first_string_seen: bool = False
    lines = source.splitlines(keepends=True)

    def text_between(start: tuple[int, int], end: tuple[int, int]) -> str:
        sl, sc = start
        el, ec = end
        if sl == el:
            return lines[sl - 1][sc:ec] if sl <= len(lines) else ""
        out: list[str] = [lines[sl - 1][sc:]]
        for ln in range(sl, el - 1):
            out.append(lines[ln] if ln < len(lines) else "")
        if el <= len(lines):
            out.append(lines[el - 1][:ec])
        return "".join(out)

    for tok in tokens:
        ttype, ttext, tstart, tend, tline = tok
        gap = text_between(prev_end, tstart)
        result.append(gap)
        if ttype == tokenize.COMMENT:
            if ttext.startswith("#!") or _PRESERVE_COMMENT.match(ttext):
                result.append(ttext)
            prev_end = tend
            continue
        if ttype == token_mod.STRING:
            if not first_string_seen:
                first_string_seen = True
                if ttext.startswith(('"""', "'''", 'r"""', "r'''")):
                    module_docstring_done = True
                    result.append(ttext)
                    prev_end = tend
                    continue
            if module_docstring_done:
                stripped_line = tline.strip()
                is_docstring = stripped_line.startswith(ttext[:3]) if len(ttext) >= 3 else False
                if is_docstring and ttext.startswith(('"""', "'''", 'r"""', "r'''")):
                    prev_end = tend
                    continue
            result.append(ttext)
            prev_end = tend
            continue
        if ttype in (
            tokenize.NEWLINE,
            tokenize.NL,
            tokenize.INDENT,
            tokenize.DEDENT,
            tokenize.ENCODING,
            token_mod.ENDMARKER,
        ):
            result.append(ttext)
            prev_end = tend
            continue
        result.append(ttext)
        prev_end = tend
    stripped = "".join(result)
    return _collapse_blank_lines(stripped)


def strip_shell(source: str) -> str:
    output: list[str] = []
    for idx, raw_line in enumerate(source.splitlines(keepends=True)):
        if idx == 0 and raw_line.startswith("#!"):
            output.append(raw_line)
            continue
        output.append(_strip_shell_comment(raw_line))
    return _collapse_blank_lines("".join(output))


def _strip_shell_comment(line: str) -> str:
    result: list[str] = []
    in_sq: bool = False
    in_dq: bool = False
    i: int = 0
    while i < len(line):
        ch = line[i]
        if ch == "'" and (not in_dq):
            in_sq = not in_sq
            result.append(ch)
        elif ch == '"' and (not in_sq):
            in_dq = not in_dq
            result.append(ch)
        elif ch == "\\" and (not in_sq):
            result.append(line[i : i + 2])
            i += 2
            continue
        elif ch == "#" and (not in_sq) and (not in_dq):
            nl = "\n" if line.endswith("\n") else ""
            result.append(nl)
            return "".join(result)
        else:
            result.append(ch)
        i += 1
    return "".join(result)


def strip_lua(source: str) -> str:
    result: list[str] = []
    i: int = 0
    n: int = len(source)
    while i < n:
        ls_m = re.match(r"\[(?P<eq>=*)\[", source[i:])
        if ls_m and source[i] == "[":
            eq = ls_m.group("eq")
            close = "]" + eq + "]"
            end = source.find(close, i + len(ls_m.group(0)))
            if end == -1:
                result.append(source[i:])
                break
            end += len(close)
            result.append(source[i:end])
            i = end
            continue
        if source[i] in ('"', "'"):
            q = source[i]
            result.append(q)
            i += 1
            while i < n:
                if source[i] == "\\":
                    result.append(source[i : i + 2])
                    i += 2
                elif source[i] == q:
                    result.append(q)
                    i += 1
                    break
                else:
                    result.append(source[i])
                    i += 1
            continue
        if source[i : i + 2] == "--":
            lc_m = re.match(r"--\[(?P<eq>=*)\[", source[i:])
            if lc_m:
                eq = lc_m.group("eq")
                close = "]" + eq + "]"
                end = source.find(close, i + len(lc_m.group(0)))
                if end == -1:
                    newlines = source[i:].count("\n")
                    result.append("\n" * newlines)
                    break
                newlines = source[i : end + len(close)].count("\n")
                result.append("\n" * newlines)
                i = end + len(close)
                continue
            end = source.find("\n", i)
            if end == -1:
                break
            result.append("\n")
            i = end + 1
            continue
        result.append(source[i])
        i += 1
    return _collapse_blank_lines("".join(result))


def _collapse_blank_lines(text: str, max_consecutive: int = 1) -> str:
    pattern = re.compile("\\n{" + str(max_consecutive + 2) + ",}")
    return pattern.sub("\n" * (max_consecutive + 1), text)


_STRIPPER_MAP: Final[dict[str, Callable[[str], str]]] = {
    ".rs": strip_rust,
    ".toml": strip_toml,
    ".js": strip_js,
    ".ts": strip_js,
    ".jsx": strip_js,
    ".tsx": strip_js,
    ".mjs": strip_js,
    ".h": strip_js,
    ".hh": strip_js,
    ".hpp": strip_js,
    ".hxx": strip_js,
    ".cc": strip_js,
    ".cxx": strip_js,
    ".cpp": strip_js,
    ".c": strip_js,
    ".cjs": strip_js,
    ".py": strip_python,
    ".sh": strip_shell,
    ".bash": strip_shell,
    ".lua": strip_lua,
}


def process_file(args: tuple[Path, Path, set[str]]) -> FileResult:
    path, cwd, _active_exts = args
    rel = str(path.relative_to(cwd))
    ext = path.suffix.lower()
    try:
        original_bytes = path.stat().st_size
        source = path.read_text(encoding="utf-8", errors="replace")
        original_lines = source.count("\n")
        stripper = _STRIPPER_MAP[ext]
        stripped = stripper(source)
        stripped_lines = stripped.count("\n")
        stripped_bytes = len(stripped.encode("utf-8"))
        changed = stripped != source
        if changed:
            path.write_text(stripped, encoding="utf-8")
        return FileResult(
            path=path,
            rel=rel,
            original_lines=original_lines,
            stripped_lines=stripped_lines,
            original_bytes=original_bytes,
            stripped_bytes=stripped_bytes,
            changed=changed,
        )
    except Exception as exc:
        return FileResult(
            path=path,
            rel=rel,
            original_lines=0,
            stripped_lines=0,
            original_bytes=0,
            stripped_bytes=0,
            changed=False,
            error=str(exc),
        )


_EXT_ICON: Final[dict[str, str]] = {
    ".rs": "🦀",
    ".toml": "⚙️ ",
    ".js": "🟨",
    ".ts": "🔷",
    ".jsx": "⚛️ ",
    ".tsx": "⚛️ ",
    ".mjs": "🟨",
    ".cjs": "🟨",
    ".py": "🐍",
    ".sh": "🐚",
    ".bash": "🐚",
    ".lua": "🌙",
}


def print_header(active_exts: set[str]) -> None:
    from loguru import logger

    exts_str = "  ".join(sorted(active_exts))
    logger.opt(colors=True).info("")
    logger.opt(colors=True).info(_c("  strip_comments ", BOLD, CYAN) + _c(f"targeting: {exts_str}", DIM))
    logger.opt(colors=True).info(_c("  " + "─" * 40, DIM))


def print_file_result(r: FileResult) -> None:
    from loguru import logger

    icon = _EXT_ICON.get(Path(r.rel).suffix.lower(), "📄")
    if r.error:
        status = _c(" ERROR ", BOLD, RED)
        detail = _c(r.error, RED)
        logger.opt(colors=True).info(f"  {icon}  {_c(r.rel, BOLD)}  {status}  {detail}")
        return
    if r.changed:
        status = _c(" stripped ", BOLD, GREEN)
        lines_badge = (
            _c(f"-{r.lines_removed}", YELLOW) + _c(" lines", DIM) if r.lines_removed > 0 else _c("±0 lines", DIM)
        )
        bytes_badge = _c(f"-{fsz(r.bytes_saved)}", MAGENTA)
        logger.opt(colors=True).info(f"  {icon}  {_c(r.rel, WHITE)}  {status}  {lines_badge}  {bytes_badge}")
    else:
        status = _c(" clean  ", DIM)
        logger.opt(colors=True).info(f"  {icon}  {_c(r.rel, DIM)}  {status}")


def print_summary(results: list[FileResult], elapsed: float) -> None:
    from loguru import logger

    total = len(results)
    changed = sum(1 for r in results if r.changed)
    clean = sum(1 for r in results if not r.changed and (not r.error))
    errors = sum(1 for r in results if r.error)
    lines_saved = sum(r.lines_removed for r in results)
    bytes_saved = sum(r.bytes_saved for r in results)
    logger.opt(colors=True).info("")
    logger.opt(colors=True).info(_c("  " + "─" * 40, DIM))
    msg = (
        f"  {_c('Summary', BOLD, CYAN)}  {_c(total, BOLD)} files  "
        f"{_c(changed, BOLD, GREEN)} stripped  {_c(clean, DIM)} clean  "
    )
    if errors:
        msg += f"{_c(errors, BOLD, RED)} errors  "
    msg += f"{_c(f'-{lines_saved} lines', YELLOW)}  {_c(f'-{fsz(bytes_saved)}', MAGENTA)}  {_c(f'{elapsed:.2f}s', DIM)}"
    logger.opt(colors=True).info(msg)
    logger.opt(colors=True).info("")


_FLAG_EXTS: Final[dict[str, list[str]]] = {
    "rs": [".rs"],
    "toml": [".toml"],
    "js": [".js", ".ts", ".jsx", ".tsx", ".mjs", ".cjs"],
    "py": [".py"],
    "sh": [".sh", ".bash"],
    "lua": [".lua"],
}

_POOL_SIZE: Final[int] = 8


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Strip comments from source files recursively.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("dirs", nargs="*", default=["."], help="Directories to scan (default: current directory)")
    for flag, exts in _FLAG_EXTS.items():
        p.add_argument(f"--{flag}", action="store_true", help=f"Strip comments from {', '.join(exts)} files")
    p.add_argument("--all", action="store_true", help="Enable all language strippers")
    return p


def collect_files(dirs: list[str], active_exts: set[str]) -> list[Path]:
    from loguru import logger

    files: list[Path] = []
    seen: set[Path] = set()
    for d in dirs:
        root = Path(d).resolve()
        if not root.is_dir():
            logger.opt(colors=True).warning(_c(f"  ⚠  Not a directory: {d}", YELLOW))
            continue
        for ext in active_exts:
            for fp in rglob(root, f"*{ext}"):
                if fp.is_file() and fp not in seen:
                    seen.add(fp)
                    files.append(fp)
    return sorted(files)


def main() -> int:

    from multiprocessing import Pool
    from loguru import logger

    parser = build_parser()
    args = parser.parse_args()
    active_exts: set[str] = set()
    if args.all:
        for exts in _FLAG_EXTS.values():
            active_exts.update(exts)
    else:
        for flag, exts in _FLAG_EXTS.items():
            if getattr(args, flag):
                active_exts.update(exts)
    if not active_exts:
        parser.error("No language flag specified. Use --rs, --toml, --js, --py, --sh, --lua, or --all.")
    cwd = Path.cwd()
    files = collect_files(args.dirs, active_exts)
    if not files:
        logger.opt(colors=True).info(_c("\n  No matching files found.\n", YELLOW))
        return 0
    print_header(active_exts)
    work: list[tuple[Path, Path, set[str]]] = [(fp, cwd, active_exts) for fp in files]
    results: list[FileResult] = []
    t0 = time.perf_counter()
    with Pool(processes=_POOL_SIZE) as pool:
        async_results = [pool.apply_async(process_file, (w,)) for w in work]
        for ar in async_results:
            result: FileResult = ar.get()
            print_file_result(result)
            results.append(result)
    elapsed = time.perf_counter() - t0
    results.sort(key=lambda r: r.rel)
    print_summary(results, elapsed)
    return 1 if any(r.error for r in results) else 0


if __name__ == "__main__":
    raise SystemExit(main())
