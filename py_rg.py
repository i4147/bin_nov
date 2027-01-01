#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement py_rg.py, a single-file ripgrep-like recursive search CLI for Termux (prog pyrg) with regex and fixed-string modes, type/extension/glob filtering, ignore-file support, context groups, replace previews, JSON/count/quiet output, and a process-pool search pipeline.

## Goal

Recursively search text files under one or more paths for a regex or a literal string and report matches as highlighted lines with optional context, or as machine formats (matching files, counts, per-match JSON). Replacement is an output preview and never modifies files. Termux/Android oriented: defaults to searching the current directory, skips binary files, and streams results as workers finish. Diagnostics stay off the console: remove the loguru default stderr sink and add a file sink at ~/tmp/apps/pyrg.log, creating the parent directory when missing.

## Interface

Termux env shebang and future-annotations import. Stdlib plus exactly two externals: dh (MAX_WORKERS, SKIP_DIRS, is_binary) and loguru. MAX_WORKERS is an int worker count for the pool; SKIP_DIRS is a set of directory names pruned during the walk; is_binary(path) is truthy for binary files.

Contract types and constants:

- OutputLine: tuple of (line number, text, is-match flag, list of highlight spans as (start, end) pairs).
- FileResult: slots dataclass with fields path: str, groups: list of list of OutputLine (default empty), match_count: int = 0, error: str or None = None.
- TYPE_PRESETS: dict of preset name to a set of dot-prefixed extensions: py (.py .pyi .pyx .pyw), md (.md .markdown .mdx), json (.json .jsonl .geojson), log (.log), js (.js .jsx .mjs .cjs), ts (.ts .tsx), rust (.rs), go (.go), c (.c .h), cpp (.cpp .cc .cxx .hpp .hxx .hh), java (.java), rb (.rb), php (.php), html (.html .htm), css (.css .scss .sass .less), yaml (.yaml .yml), toml (.toml), sh (.sh .bash .zsh), sql (.sql), xml (.xml), csv (.csv .tsv).
- ANSI presentation constants: reset, bold, blue, cyan, green, yellow, magenta SGR sequences plus a seven-entry path palette of further SGR colors; exact values are presentation choices, roles are fixed under Emission.

Public functions:

- _stable_hash(s: str) -> int: crc32 (zlib) over the UTF-8 encoding.
- color_for_path(path: str, enabled: bool) -> str: palette entry chosen by hashing the parent directory string (or "." when empty); empty string when disabled.
- normalize_extension(value: str) -> str: strip, lowercase, drop trailing dots, ensure one leading dot; empty input yields empty.
- parse_extension_args(raw_exts: list[str] | None) -> set[str]: comma-splits each argument and normalizes.
- resolve_type_presets(types: list[str] | None) -> set[str]: comma-splits, lowercases; an unknown preset raises ValueError naming it and listing known presets sorted.
- matches_any_glob(path: Path, patterns: list[str]) -> bool: fnmatch against the full path string or the base name.
- _open_output(path: str | None) -> tuple[TextIO, bool]: stdout with False, or a file opened for writing UTF-8 with untranslated newlines with True.
- _should_color(args: argparse.Namespace, is_stdout: bool) -> bool: never means no, always means yes; otherwise requires stdout target, unset NO_COLOR environment variable and an isatty stdout.
- _walk_dir(root, *, max_depth, follow_symlinks, exclude_dirs, ignore_matcher, search_hidden) -> Iterator[Path]
- get_files(paths, include_globs, exclude_globs, exclude_dirs, search_hidden, max_size, extensions, max_depth, follow_symlinks, ignore_matcher) -> Iterator[Path]
- _spans_for_line(line, regex, fixed, ignore_case) -> list of (start, end)
- _apply_replace_line(line, matches, template) -> (new text, new spans)
- _replace_fixed(text, needle, repl, ignore_case) -> str
- _build_groups(lines, match_lines, context_before, context_after) -> list of list of OutputLine
- _process_lines(rel_path, lines, regex, fixed, ignore_case, invert, before, after, max_count, replace, only_matching) -> FileResult
- _process_multiline(rel_path, text, regex, before, after, max_count, replace) -> FileResult
- _replace_spans(line, spans, template) -> (new text, new spans)
- worker(job: dict) -> FileResult
- _colorize_line(line, spans) -> str
- _emit_path(path: str, out_fh: TextIO, color: bool = True) -> None
- emit_result(result, args, out_fh, color: bool = True, heading: bool = True) -> None
- build_argparser() -> argparse.ArgumentParser
- _collect_files(args) -> list of Path
- _run_files_mode(args, cwd) -> int
- _search_quiet(files, cwd, regex_pattern, fixed, args) -> bool
- main(argv: list[str] | None = None) -> int

IgnoreMatcher: no-arg init; _load(d) returns cached rules for a directory as (compiled regex, negated, dir-only) triples; static _glob_to_regex(pattern, anchored) -> str; is_ignored(path, root) -> bool.

CLI (prog pyrg): positional pattern (nargs ?) and paths (nargs *, default ["."]). Flags: -r/--regexp (dest pattern_e); -e/--extension (append, EXT); -t/--type (append, TYPE); -i/--ignore-case; -F/--fixed-strings; -v/--invert-match; -m/--multiline; -o/--only-matching; -R/--replace REPL; -n/--line-number (default True); -N/--no-line-number; -l/--files-with-matches; -f/--files-without-match; -c/--count; -q/--quiet; -j/--json; -h/--heading (default None; -h is bound to heading, --help still works); -O/--no-heading; -s/--sort path or none, default none; --color auto, always or never, default auto; --no-color; -u/--out-file FILE; -A/--after-context int 0; -B/--before-context int 0; -C/--context int; -H/--hidden; -g/--glob append; -x/--exclude append; -E/--exclude-dir append; -a/--max-depth int; -X/--max-filesize int default 10000000; -M/--max-count int 0; -I/--no-ignore; -L/--follow; -d/--encoding default utf-8; -S/--files; -T/--stats; -G/--no-messages.

Exit codes: 0 when at least one file matched (or --files success); 1 no match or no candidate files; 2 missing pattern, invalid regex, or unknown type preset; 130 on Ctrl-C. Entry: raise SystemExit(main()).

## Behavior and Invariants

File selection: -e extension filters and -t type presets merge into one extension set. Literal file arguments pass the post-filters; directory arguments are walked. The walk is an explicit-stack depth-first scan over os.scandir: scandir or stat failures skip the entry silently; dot-entries are skipped unless --hidden; symlinks are skipped unless --follow, and when following, (device, inode) pairs are remembered to break cycles; directories named in --exclude-dir or SKIP_DIRS are pruned; directories that would place children beyond --max-depth are not descended; ignore rules prune files and directories before yielding unless --no-ignore. Post-filters per candidate: the lowercased suffix must belong to the extension set when one is set; the size must not exceed --max-filesize (unreadable files are dropped); when include globs are set at least one must match the full path or base name; exclude globs must match neither. Path arguments that are neither file nor directory are silently skipped.

Ignore files: per directory load .gitignore then .ignore (UTF-8, undecodable bytes replaced), cached per directory. Skip blank lines and comments (optional indent then hash). A backslash before a leading hash or bang escapes it. A leading bang negates; a trailing slash restricts the rule to directories; a leading slash anchors it. Glob conversion: single star matches within one path segment, double star matches anything, a double star followed by a slash makes the whole prefix optional, question mark matches one non-slash character, bracket classes convert with bang as negation, an unterminated bracket stays literal, everything else is escaped. Rules match by searching the candidate path relative to the rule directory; unanchored rules get an implicit any-prefix and all rules get an implicit optional trailing-slash-and-rest suffix; invalid patterns are dropped. Matching: every (ancestor directory, relative suffix) pair is tested; within one level later matches override earlier ones; directory-only rules never match files; paths outside the walk root are never ignored.

Matching core: -C sets both after and before context. Regex mode compiles with MULTILINE always, plus IGNORECASE with -i and DOTALL with --multiline. Fixed-string mode scans case-folded text for non-overlapping occurrences; an empty needle never matches. Line mode: spans per line; -v inverts the per-line verdict and clears spans; --max-count stops after the limit per file. Multiline mode (regex with --multiline and not inverted) runs the regex over the whole file: zero-length matches are skipped, each match maps to the range of lines it touches via binary search over line-start offsets, touched lines get clipped spans (a touched line with no visible span gets a whole-line span), and --max-count counts distinct touched lines. Only-matching emits one row per span (one row per accepted line when inverted) carrying the span text or its replacement and a full-row highlight.

Replacement (preview only, never writes files): line mode with a regex expands the template per match, supporting numbered and named backreferences, falling back to the literal template when the template is invalid; fixed mode substitutes literally, or via a case-insensitive substitution whose replacement is taken literally; multiline mode substitutes the literal template text. Highlight spans are recomputed after replacement.

worker(job) is a module-level pure function over a payload dict (path, cwd, regex, fixed, ignore_case, invert, before, after, max_count, multiline, encoding, replace, only_matching) so it can be pickled for the pool. It displays the path relative to cwd when possible; a per-file compile failure yields an error result with an invalid-regex message; binary files (is_binary) are skipped silently; the file is read whole with the chosen encoding, undecodable bytes replaced and newlines untranslated; OSError becomes an error result carrying the strerror; other processing failures become error results (a regex-error or exception-name message) and never abort the run.

Concurrency: with MAX_WORKERS <= 1 workers run sequentially in file order; otherwise all jobs are submitted to a ProcessPoolExecutor of MAX_WORKERS workers and results are consumed in completion order (streaming, unsorted). A worker crash surfaces as an error result with the pseudo-path <worker>.

Emission: -l prints matching paths only; -f also prints zero-match files as plain paths; -c prints one path:count line per searched file, never colored; --json prints one object per match line with keys path, line, col (1-based column of the first span) and text, ASCII escaping disabled, color disabled. Default rendering: when heading is on (the default when colored) print the file path once in bold cyan, then two-space indented lines; otherwise prefix each line with the palette-colored path and a separator, colon for matches and dash for context. Line numbers print by default, in green when colored. Match highlights insert bold blue before each span and reset after; contiguous groups are separated by a -- line. Per-path palette color is picked by the stable hash of the parent directory. Color decision: never or always directly; auto requires writing to stdout, an isatty stdout and no NO_COLOR; heading defaults to the color decision when not given. -u/--out-file redirects all output (opened for writing UTF-8 with untranslated newlines, closed at the end) and stderr then notes the results file; this works for --files too.

Modes and exit: --files lists the candidate files relative to cwd (sorted by path string when --sort path) and exits 0. --sort path also sorts before searching. --quiet suppresses all output and runs jobs with max-count 1, no context and no replacement; the pool short-circuits by cancelling remaining futures on the first match; exit 0 on any match else 1. An empty candidate set prints a no-files message on stderr (suppressed by --no-messages), exit 1. A missing pattern prints a usage hint on stderr, exit 2; an invalid regex prints Invalid regex plus the reason, exit 2; an unknown type preset prints its ValueError message, exit 2. Ctrl-C prints a cancelled note, exit 130. --stats prints to stderr: the number of files searched, files matched, total matches, elapsed seconds to two decimals, plus an error count when any. Final exit is 0 when any file matched else 1.

## Constraints

Keep the shebang and future-annotations import. Third parties exactly dh and loguru as used above; everything else is stdlib (argparse, bisect, fnmatch, json, os, pathlib, re, sys, time, typing, zlib, dataclasses, collections.abc, and concurrent.futures imported lazily inside main and the quiet search). Read each file once, whole (the multiline path needs the full text). Keep collection separate from search; results may arrive out of order while stats and emission stay consistent.

## Spec Gaps

- Exact SGR escape values for the palette and roles are implementation constants; any fixed set consistent with the roles above is acceptable.
- Log file contents are unspecified; only the sink location and the removal of the stderr sink are contractual.
"""

from __future__ import annotations
import argparse
import bisect
from collections.abc import Iterator
from dataclasses import dataclass, field
import fnmatch
import json
import os
from pathlib import Path
import re
import sys
import time
from typing import TYPE_CHECKING, Any, TextIO
from zlib import crc32

from dh import MAX_WORKERS, SKIP_DIRS, is_binary
from loguru import logger


logger.remove()
log_path = Path.home() / "tmp" / "apps" / "pyrg.log"
if not log_path.parent.exists():
    log_path.parent.mkdir()
logger.add(log_path)
TYPE_PRESETS: dict[str, set[str]] = {
    "py": {".py", ".pyi", ".pyx", ".pyw"},
    "md": {".md", ".markdown", ".mdx"},
    "json": {".json", ".jsonl", ".geojson"},
    "log": {".log"},
    "js": {".js", ".jsx", ".mjs", ".cjs"},
    "ts": {".ts", ".tsx"},
    "rust": {".rs"},
    "go": {".go"},
    "c": {".c", ".h"},
    "cpp": {".cpp", ".cc", ".cxx", ".hpp", ".hxx", ".hh"},
    "java": {".java"},
    "rb": {".rb"},
    "php": {".php"},
    "html": {".html", ".htm"},
    "css": {".css", ".scss", ".sass", ".less"},
    "yaml": {".yaml", ".yml"},
    "toml": {".toml"},
    "sh": {".sh", ".bash", ".zsh"},
    "sql": {".sql"},
    "xml": {".xml"},
    "csv": {".csv", ".tsv"},
}
ANSI_RESET: str = "\x1b[0m"
ANSI_BOLD: str = "\x1b[1m"
ANSI_BLUE: str = "\x1b[38;5;123m"
ANSI_CYAN: str = "\x1b[38;5;81m"
ANSI_GREEN: str = "\x1b[38;5;118m"
ANSI_YELLOW: str = "\x1b[38;5;15m"
ANSI_MAGENTA: str = "\x1b[38;5;10m"
_PATH_PALETTE: tuple[str, ...] = (
    ANSI_CYAN,
    ANSI_GREEN,
    ANSI_YELLOW,
    ANSI_MAGENTA,
    "\x1b[38;5;10m",
    "\x1b[38;5;14m",
    "\x1b[38;5;7m",
)


def _stable_hash(s: str) -> int:

    return crc32(str(s).encode("utf-8"))


def color_for_path(path: str, enabled: bool) -> str:
    if not enabled:
        return ""
    d = str(Path(path).parent or ".")
    return _PATH_PALETTE[_stable_hash(d) % len(_PATH_PALETTE)]


def normalize_extension(value: str) -> str:
    v = value.strip().lower().rstrip(".")
    if not v:
        return ""
    if not v.startswith("."):
        v = "." + v
    return v


def parse_extension_args(raw_exts: list[str] | None) -> set[str]:
    out: set[str] = set()
    if not raw_exts:
        return out
    for raw in raw_exts:
        for piece in raw.split(","):
            ext = normalize_extension(piece)
            if ext:
                out.add(ext)
    return out


def resolve_type_presets(types: list[str] | None) -> set[str]:
    out: set[str] = set()
    if not types:
        return out
    for raw in types:
        for piece in raw.split(","):
            key = piece.strip().lower()
            if not key:
                continue
            if key not in TYPE_PRESETS:
                msg = f"unknown type preset {key!r}; known presets: {', '.join(sorted(TYPE_PRESETS))}"
                raise ValueError(msg)
            out |= TYPE_PRESETS[key]
    return out


def matches_any_glob(path: Path, patterns: list[str]) -> bool:

    name = path.name
    s = str(path)
    return any(fnmatch.fnmatch(s, p) or fnmatch.fnmatch(name, p) for p in patterns)


def _open_output(path: str | None) -> tuple[TextIO, bool]:

    if not path:
        return sys.stdout, False
    return open(path, "w", encoding="utf-8", newline=""), True


def _should_color(args: argparse.Namespace, is_stdout: bool) -> bool:

    if args.color == "never":
        return False
    if args.color == "always":
        return True
    if not is_stdout:
        return False
    if os.environ.get("NO_COLOR"):
        return False
    return sys.stdout.isatty()


class IgnoreMatcher:
    def __init__(self) -> None:

        self._cache: dict[str, list[tuple[re.Pattern[str], bool, bool]]] = {}

    def _load(self, d: Path) -> list[tuple[re.Pattern[str], bool, bool]]:

        key = str(d)
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        rules: list[tuple[re.Pattern[str], bool, bool]] = []
        for fname in (".gitignore", ".ignore"):
            f = d / fname
            if not f.is_file():
                continue
            try:
                text = f.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            for raw in text.splitlines():
                line = raw.rstrip()
                if not line or line.lstrip().startswith("#"):
                    continue
                if line.startswith(("\\#", "\\!")):
                    line = line[1:]
                negated = line.startswith("!")
                if negated:
                    line = line[1:]
                dir_only = line.endswith("/")
                if dir_only:
                    line = line[:-1]
                anchored = line.startswith("/")
                if anchored:
                    line = line[1:]
                if not line:
                    continue
                try:
                    rx = re.compile(self._glob_to_regex(line, anchored))
                except re.error:
                    continue
                rules.append((rx, negated, dir_only))
        self._cache[key] = rules
        return rules

    @staticmethod
    def _glob_to_regex(pattern: str, anchored: bool) -> str:

        out: list[str] = [r"^" if anchored else r"(?:^|.*/)"]
        i, n = 0, len(pattern)
        while i < n:
            c = pattern[i]
            if c == "*":
                if i + 1 < n and pattern[i + 1] == "*":
                    i += 2
                    if i < n and pattern[i] == "/":
                        i += 1
                        out.append(r"(?:.*/)?")
                    else:
                        out.append(r".*")
                else:
                    out.append(r"[^/]*")
                    i += 1
            elif c == "?":
                out.append(r"[^/]")
                i += 1
            elif c == "[":
                j = i + 1
                if j < n and pattern[j] in "!^":
                    j += 1
                if j < n and pattern[j] == "]":
                    j += 1
                while j < n and pattern[j] != "]":
                    j += 1
                if j >= n:
                    out.append(re.escape(c))
                    i += 1
                else:
                    cls = pattern[i + 1 : j]
                    if cls.startswith("!"):
                        cls = "^" + cls[1:]
                    out.append("[" + cls + "]")
                    i = j + 1
            else:
                out.append(re.escape(c))
                i += 1
        out.append(r"(?:/.*)?$")
        return "".join(out)

    def is_ignored(self, path: Path, root: Path) -> bool:
        try:
            rel = path.relative_to(root)
        except ValueError:
            return False
        parts = rel.parts
        for i in range(1, len(parts) + 1):
            is_dir = i < len(parts)
            ignored = False
            for j in range(i):
                d = root if j == 0 else root / Path(*parts[:j])
                rel_from_d = Path(*parts[j:i]).as_posix()
                for rx, neg, dir_only in self._load(d):
                    if dir_only and not is_dir:
                        continue
                    if rx.search(rel_from_d):
                        ignored = not neg
            if ignored:
                return True
        return False


OutputLine = tuple[int, str, bool, list[tuple[int, int]]]


@dataclass(slots=True)
class FileResult:
    path: str
    groups: list[list[OutputLine]] = field(default_factory=list)
    match_count: int = 0
    error: str | None = None


def _walk_dir(
    root: Path,
    *,
    max_depth: int | None,
    follow_symlinks: bool,
    exclude_dirs: set[str],
    ignore_matcher: IgnoreMatcher | None,
    search_hidden: bool,
) -> Iterator[Path]:

    seen: set[tuple[int, int]] = set()
    stack: list[tuple[Path, int]] = [(root, 0)]
    while stack:
        d, depth = stack.pop()
        try:
            entries = list(os.scandir(d))
        except OSError:
            continue
        for entry in entries:
            try:
                is_symlink = entry.is_symlink()
            except OSError:
                continue
            if is_symlink and not follow_symlinks:
                continue
            name = entry.name
            if not search_hidden and name.startswith("."):
                continue
            try:
                is_dir = entry.is_dir(follow_symlinks=follow_symlinks)
                is_file = entry.is_file(follow_symlinks=follow_symlinks)
            except OSError:
                continue
            if is_dir:
                if name in exclude_dirs or name in SKIP_DIRS:
                    continue
                if max_depth is not None and depth + 1 > max_depth:
                    continue
                p = Path(entry.path)
                if ignore_matcher is not None and ignore_matcher.is_ignored(p, root):
                    continue
                if follow_symlinks:
                    try:
                        st = entry.stat(follow_symlinks=True)
                    except OSError:
                        continue
                    key = (st.st_dev, st.st_ino)
                    if key in seen:
                        continue
                    seen.add(key)
                stack.append((p, depth + 1))
            elif is_file:
                p = Path(entry.path)
                if ignore_matcher is not None and ignore_matcher.is_ignored(p, root):
                    continue
                yield p


def get_files(
    paths: list[str],
    include_globs: list[str],
    exclude_globs: list[str],
    exclude_dirs: set[str],
    search_hidden: bool,
    max_size: int,
    extensions: set[str],
    max_depth: int | None,
    follow_symlinks: bool,
    ignore_matcher: IgnoreMatcher | None,
) -> Iterator[Path]:

    def _post_filter(p: Path) -> bool:
        if extensions and p.suffix.lower() not in extensions:
            return False
        if max_size:
            try:
                if p.stat().st_size > max_size:
                    return False
            except OSError:
                return False
        if include_globs and not matches_any_glob(p, include_globs):
            return False
        return not (exclude_globs and matches_any_glob(p, exclude_globs))

    for p_str in paths:
        p = Path(p_str)
        if p.is_file():
            if _post_filter(p):
                yield p
            continue
        if not p.is_dir():
            continue
        for f in _walk_dir(
            p,
            max_depth=max_depth,
            follow_symlinks=follow_symlinks,
            exclude_dirs=exclude_dirs,
            ignore_matcher=ignore_matcher,
            search_hidden=search_hidden,
        ):
            if _post_filter(f):
                yield f


def _spans_for_line(line: str, regex: re.Pattern[str] | None, fixed: str, ignore_case: bool) -> list[tuple[int, int]]:
    if regex is not None:
        return [(m.start(), m.end()) for m in regex.finditer(line)]
    if not fixed:
        return []
    hay = line.lower() if ignore_case else line
    needle = fixed.lower() if ignore_case else fixed
    spans: list[tuple[int, int]] = []
    start = 0
    L = max(1, len(needle))
    while True:
        idx = hay.find(needle, start)
        if idx == -1:
            break
        spans.append((idx, idx + len(needle)))
        start = idx + L
    return spans


def _apply_replace_line(line: str, matches: list[re.Match[str]], template: str) -> tuple[str, list[tuple[int, int]]]:

    if not matches:
        return line, []
    parts: list[str] = []
    spans: list[tuple[int, int]] = []
    pos = 0
    out_len = 0
    for m in matches:
        prefix = line[pos : m.start()]
        parts.append(prefix)
        out_len += len(prefix)
        try:
            repl = m.expand(template)
        except re.error:
            repl = template
        spans.append((out_len, out_len + len(repl)))
        parts.append(repl)
        out_len += len(repl)
        pos = m.end()
    parts.append(line[pos:])
    return "".join(parts), spans


def _replace_fixed(text: str, needle: str, repl: str, ignore_case: bool) -> str:

    if not needle:
        return text
    if ignore_case:
        return re.sub(re.escape(needle), lambda _m: repl, text, flags=re.IGNORECASE)
    return text.replace(needle, repl)


def _build_groups(
    lines: list[str], match_lines: dict[int, tuple[str, list[tuple[int, int]]]], context_before: int, context_after: int
) -> list[list[OutputLine]]:
    context_set: set[int] = set()
    for lineno in match_lines:
        start = max(1, lineno - context_before)
        end = min(len(lines), lineno + context_after)
        for c in range(start, end + 1):
            context_set.add(c)
    groups: list[list[OutputLine]] = []
    current: list[OutputLine] = []
    prev: int | None = None
    for c in sorted(context_set):
        if prev is not None and c != prev + 1:
            groups.append(current)
            current = []
        if c in match_lines:
            text, spans = match_lines[c]
            current.append((c, text, True, spans))
        else:
            current.append((c, lines[c - 1], False, []))
        prev = c
    if current:
        groups.append(current)
    return groups


def _process_lines(
    rel_path: str,
    lines: list[str],
    regex: re.Pattern[str] | None,
    fixed: str,
    ignore_case: bool,
    invert: bool,
    context_before: int,
    context_after: int,
    max_count: int,
    replace: str | None,
    only_matching: bool,
) -> FileResult:

    hits: list[tuple[int, list[tuple[int, int]]]] = []
    for idx, line in enumerate(lines):
        spans = _spans_for_line(line, regex, fixed, ignore_case)
        matched = bool(spans) != invert
        if not matched:
            continue
        if invert:
            spans = []
        hits.append((idx + 1, spans))
        if max_count and len(hits) >= max_count:
            break
    if not hits:
        return FileResult(path=rel_path)
    match_count = len(hits)
    if only_matching:
        current: list[OutputLine] = []
        for lineno, spans in hits:
            line = lines[lineno - 1]
            if not spans:
                current.append((lineno, line, True, []))
                continue
            for s, e in spans:
                piece = line[s:e]
                if replace is not None and regex is not None:
                    m = next((mm for mm in regex.finditer(line) if mm.start() == s and mm.end() == e), None)
                    if m is not None:
                        try:
                            piece = m.expand(replace)
                        except re.error:
                            piece = replace
                elif replace is not None and regex is None:
                    piece = replace
                current.append((lineno, piece, True, [(0, len(piece))]))
        return FileResult(path=rel_path, groups=[current] if current else [], match_count=match_count)
    match_lines: dict[int, tuple[str, list[tuple[int, int]]]] = {}
    for lineno, spans in hits:
        text = lines[lineno - 1]
        if replace is not None and regex is not None:
            matches = list(regex.finditer(text))
            new_text, new_spans = _apply_replace_line(text, matches, replace)
            match_lines[lineno] = (new_text, new_spans)
        elif replace is not None and regex is None:
            new_text = _replace_fixed(text, fixed, replace, ignore_case)
            match_lines[lineno] = (new_text, [])
        else:
            match_lines[lineno] = (text, spans)
    groups = _build_groups(lines, match_lines, context_before, context_after)
    return FileResult(path=rel_path, groups=groups, match_count=match_count)


def _process_multiline(
    rel_path: str,
    text: str,
    regex: re.Pattern[str],
    context_before: int,
    context_after: int,
    max_count: int,
    replace: str | None,
) -> FileResult:
    lines = text.splitlines()
    line_starts = [0]
    for i, ch in enumerate(text):
        if ch == "\n":
            line_starts.append(i + 1)

    def to_line_idx(offset: int) -> int:

        return max(0, bisect.bisect_right(line_starts, offset) - 1)

    hits: dict[int, list[tuple[int, int]]] = {}
    order: list[int] = []
    for m in regex.finditer(text):
        if m.start() == m.end():
            continue
        ls = to_line_idx(m.start())
        le = to_line_idx(max(m.start(), m.end() - 1))
        for li in range(ls, le + 1):
            line_start = line_starts[li]
            line_text = lines[li] if li < len(lines) else ""
            span_start = max(0, m.start() - line_start)
            span_end = min(len(line_text), m.end() - line_start)
            if li not in hits:
                hits[li] = []
                order.append(li)
            if span_start < span_end:
                hits[li].append((span_start, span_end))
            else:
                hits[li].append((0, len(line_text)))
        if max_count and len(order) >= max_count:
            break
    if not order:
        return FileResult(path=rel_path)
    match_lines: dict[int, tuple[str, list[tuple[int, int]]]] = {}
    for li in order:
        line_text = lines[li]
        spans = hits[li]
        if replace is not None:
            new_text, new_spans = _replace_spans(line_text, spans, replace)
            match_lines[li + 1] = (new_text, new_spans)
        else:
            match_lines[li + 1] = (line_text, spans)
    groups = _build_groups(lines, match_lines, context_before, context_after)
    return FileResult(path=rel_path, groups=groups, match_count=len(order))


def _replace_spans(line: str, spans: list[tuple[int, int]], template: str) -> tuple[str, list[tuple[int, int]]]:
    if not spans:
        return line, []
    parts: list[str] = []
    new_spans: list[tuple[int, int]] = []
    pos = 0
    out_len = 0
    for s, e in sorted(spans):
        prefix = line[pos:s]
        parts.append(prefix)
        out_len += len(prefix)
        parts.append(template)
        new_spans.append((out_len, out_len + len(template)))
        out_len += len(template)
        pos = e
    parts.append(line[pos:])
    return "".join(parts), new_spans


def worker(job: dict[str, Any]) -> FileResult:

    path_str: str = job["path"]
    cwd_str: str = job["cwd"]
    regex_pattern = job["regex"]
    fixed: str = job["fixed"]
    ignore_case: bool = job["ignore_case"]
    invert: bool = job["invert"]
    before: int = job["before"]
    after: int = job["after"]
    max_count: int = job["max_count"]
    multiline: bool = job["multiline"]
    encoding: str = job["encoding"]
    replace = job["replace"]
    only_matching: bool = job["only_matching"]
    path = Path(path_str)
    cwd = Path(cwd_str)
    try:
        rel_path = str(path.relative_to(cwd))
    except ValueError:
        rel_path = path_str
    compiled: re.Pattern[str] | None = None
    if regex_pattern is not None:
        flags = re.MULTILINE
        if ignore_case:
            flags |= re.IGNORECASE
        if multiline:
            flags |= re.DOTALL
        try:
            compiled = re.compile(regex_pattern, flags)
        except re.error as ex:
            return FileResult(path=rel_path, error=f"invalid regex: {ex}")
    try:
        if is_binary(path):
            return FileResult(path=rel_path)
    except Exception:
        pass
    try:
        with path.open(encoding=encoding, errors="replace", newline="") as fh:
            text = fh.read()
    except OSError as ex:
        return FileResult(path=rel_path, error=ex.strerror or str(ex))
    except Exception as ex:
        return FileResult(path=rel_path, error=f"{type(ex).__name__}: {ex}")
    try:
        if multiline and compiled is not None and not invert:
            return _process_multiline(rel_path, text, compiled, before, after, max_count, replace)
        return _process_lines(
            rel_path,
            text.splitlines(),
            compiled,
            fixed,
            ignore_case,
            invert,
            before,
            after,
            max_count,
            replace,
            only_matching,
        )
    except re.error as ex:
        return FileResult(path=rel_path, error=f"regex error: {ex}")
    except Exception as ex:
        return FileResult(path=rel_path, error=f"{type(ex).__name__}: {ex}")


def _colorize_line(line: str, spans: list[tuple[int, int]]) -> str:
    if not spans:
        return line
    chars = list(line)
    for s, e in sorted(spans, key=lambda x: x[0], reverse=True):
        chars.insert(e, ANSI_RESET)
        chars.insert(s, ANSI_BLUE + ANSI_BOLD)
    return "".join(chars)


def _emit_path(path: str, out_fh: TextIO, color: bool = True) -> None:
    if color:
        print(f"{color_for_path(path, color)}{path}{ANSI_RESET}", file=out_fh)
    else:
        print(path, file=out_fh)


def emit_result(
    result: FileResult, args: argparse.Namespace, out_fh: TextIO, color: bool = True, heading: bool = True
) -> None:

    if args.files_with_matches:
        _emit_path(result.path, out_fh, color)
        return
    if args.count:
        print(f"{result.path}:{result.match_count}", file=out_fh)
        return
    if args.json:
        for group in result.groups:
            for lineno, text, is_match, spans in group:
                if not is_match:
                    continue
                col = spans[0][0] + 1 if spans else 1
                print(
                    json.dumps({"path": result.path, "line": lineno, "col": col, "text": text}, ensure_ascii=False),
                    file=out_fh,
                )
        return
    if heading:
        path_col = color_for_path(result.path, color)
        reset = ANSI_RESET if color else ""
        print(f"{ANSI_CYAN + ANSI_BOLD}{result.path}{reset}", file=out_fh)
        indent = "  "
    else:
        indent = ""
    first_group = True
    for group in result.groups:
        if not first_group:
            print("--", file=out_fh)
        first_group = False
        for lineno, text, is_match, spans in group:
            if is_match:
                body = _colorize_line(text, spans) if color and spans else text
            else:
                body = text
            sep = ":" if is_match else "-"
            if heading:
                prefix = indent
            else:
                pcol = color_for_path(result.path, color)
                reset = ANSI_RESET if color else ""
                prefix = f"{pcol}{result.path}{reset}{sep}"
            if args.line_number:
                if color:
                    print(f"{prefix}{ANSI_GREEN}{lineno}{ANSI_RESET}{sep}{body}", file=out_fh)
                else:
                    print(f"{prefix}{lineno}{sep}{body}", file=out_fh)
            else:
                print(f"{prefix}{body}", file=out_fh)


def build_argparser() -> argparse.ArgumentParser:

    p = argparse.ArgumentParser(prog="pyrg", description="ripgrep-like recursive search in Python")
    p.add_argument("pattern", nargs="?", help="Regex pattern (or use -r/--regexp)")
    p.add_argument("-r", "--regexp", dest="pattern_e", help="Pattern (alternative to the positional argument)")
    p.add_argument(
        "-e",
        "--extension",
        dest="extensions",
        action="append",
        metavar="EXT",
        help="Only search files with the given extension(s). Accepts dotless, dotted and comma-separated values.",
    )
    p.add_argument(
        "-t",
        "--type",
        dest="types",
        action="append",
        metavar="TYPE",
        help=f"Only search files matching a curated type preset. Known: {', '.join(sorted(TYPE_PRESETS))}",
    )
    p.add_argument("-i", "--ignore-case", action="store_true")
    p.add_argument("-F", "--fixed-strings", action="store_true")
    p.add_argument("-v", "--invert-match", action="store_true")
    p.add_argument("-m", "--multiline", action="store_true", help="Allow the pattern to span multiple lines (DOTALL)")
    p.add_argument(
        "-o", "--only-matching", action="store_true", help="Print only the matched (or replaced) parts of lines"
    )
    p.add_argument(
        "-R",
        "--replace",
        metavar="REPL",
        help="Replace matches with REPL in output (\\1 backrefs). Does NOT modify files.",
    )
    p.add_argument("-n", "--line-number", action="store_true", default=True)
    p.add_argument("-N", "--no-line-number", dest="line_number", action="store_false")
    p.add_argument("-l", "--files-with-matches", action="store_true")
    p.add_argument("-f", "--files-without-match", action="store_true")
    p.add_argument("-c", "--count", action="store_true")
    p.add_argument("-q", "--quiet", action="store_true", help="Suppress output; exit status indicates match")
    p.add_argument("-j", "--json", action="store_true", help="Emit one JSON object per match")
    p.add_argument("-h", "--heading", action="store_true", default=None)
    p.add_argument("-O", "--no-heading", dest="heading", action="store_false")
    p.add_argument("-s", "--sort", choices=("path", "none"), default="none")
    p.add_argument("--color", choices=("auto", "always", "never"), default="auto")
    p.add_argument("--no-color", dest="color", action="store_const", const="never")
    p.add_argument(
        "-u",
        "--out-file",
        dest="out_file",
        metavar="FILE",
        default=None,
        help="Write matches to FILE instead of stdout",
    )
    p.add_argument("-A", "--after-context", type=int, default=0, metavar="N")
    p.add_argument("-B", "--before-context", type=int, default=0, metavar="N")
    p.add_argument("-C", "--context", type=int, default=None, metavar="N", help="Shorthand for -A N -B N")
    p.add_argument("-H", "--hidden", action="store_true")
    p.add_argument("-g", "--glob", action="append")
    p.add_argument("-x", "--exclude", action="append")
    p.add_argument("-E", "--exclude-dir", action="append", default=[], metavar="NAME")
    p.add_argument("-a", "--max-depth", type=int, default=None, metavar="N")
    p.add_argument(
        "-X", "--max-filesize", type=int, default=10_000_000, metavar="BYTES", help="Skip files larger than BYTES"
    )
    p.add_argument("-M", "--max-count", type=int, default=0, metavar="N", help="Stop after N matches per file")
    p.add_argument("-I", "--no-ignore", action="store_true", help="Do not honour .gitignore / .ignore files")
    p.add_argument("-L", "--follow", action="store_true", help="Follow symlinks (with cycle detection)")
    p.add_argument("-d", "--encoding", default="utf-8", metavar="ENC")
    p.add_argument("-S", "--files", action="store_true", help="List files that would be searched, then exit")
    p.add_argument("-T", "--stats", action="store_true", help="Print a summary to stderr at the end")
    p.add_argument("-G", "--no-messages", action="store_true", help="Suppress per-file error reporting")
    p.add_argument("paths", nargs="*", default=["."], help="Files or directories to search (default: .)")
    return p


def _collect_files(args: argparse.Namespace) -> list[Path]:
    extensions = parse_extension_args(args.extensions)
    extensions |= resolve_type_presets(args.types)
    ignore_matcher = None if args.no_ignore else IgnoreMatcher()
    exclude_dirs = set(args.exclude_dir or [])
    return list(
        get_files(
            paths=args.paths,
            include_globs=args.glob or [],
            exclude_globs=args.exclude or [],
            exclude_dirs=exclude_dirs,
            search_hidden=args.hidden,
            max_size=args.max_filesize,
            extensions=extensions,
            max_depth=args.max_depth,
            follow_symlinks=args.follow,
            ignore_matcher=ignore_matcher,
        )
    )


def _run_files_mode(args: argparse.Namespace, cwd: Path) -> int:
    files = _collect_files(args)
    if args.sort == "path":
        files.sort(key=str)
    out_fh, should_close = _open_output(args.out_file)
    try:
        for f in files:
            try:
                rel = f.relative_to(cwd)
            except ValueError:
                rel = f
            print(str(rel), file=out_fh)
    finally:
        if should_close:
            out_fh.close()
    return 0


def _search_quiet(
    files: list[Path], cwd: Path, regex_pattern: str | None, fixed: str, args: argparse.Namespace
) -> bool:

    from concurrent.futures import ProcessPoolExecutor, as_completed

    jobs = [
        {
            "path": str(p),
            "cwd": str(cwd),
            "regex": regex_pattern,
            "fixed": fixed,
            "ignore_case": args.ignore_case,
            "invert": args.invert_match,
            "before": 0,
            "after": 0,
            "max_count": 1,
            "multiline": args.multiline and not args.invert_match,
            "encoding": args.encoding,
            "replace": None,
            "only_matching": False,
        }
        for p in files
    ]
    if MAX_WORKERS <= 1:
        return any(worker(j).match_count for j in jobs)
    with ProcessPoolExecutor(max_workers=MAX_WORKERS) as ex:
        futures = [ex.submit(worker, j) for j in jobs]
        for fut in as_completed(futures):
            try:
                r = fut.result()
            except Exception:
                continue
            if r.match_count:
                for f in futures:
                    f.cancel()
                return True
    return False


def main(argv: list[str] | None = None) -> int:

    from concurrent.futures import ProcessPoolExecutor, as_completed

    cwd = Path.cwd()
    args = build_argparser().parse_args(argv)
    if args.context is not None:
        args.after_context = args.context
        args.before_context = args.context
    if args.files:
        return _run_files_mode(args, cwd)
    pattern = args.pattern_e or args.pattern
    if not pattern:
        print("No pattern provided. Use positional PATTERN or -r/--regexp PATTERN.", file=sys.stderr)
        return 2
    regex_pattern: str | None
    fixed: str
    if args.fixed_strings:
        regex_pattern, fixed = None, pattern
    else:
        regex_pattern, fixed = pattern, ""
        flags = re.MULTILINE
        if args.ignore_case:
            flags |= re.IGNORECASE
        if args.multiline:
            flags |= re.DOTALL
        try:
            re.compile(pattern, flags)
        except re.error as ex:
            print(f"Invalid regex: {ex}", file=sys.stderr)
            return 2
    try:
        files = _collect_files(args)
    except ValueError as ex:
        print(str(ex), file=sys.stderr)
        return 2
    if args.sort == "path":
        files.sort(key=str)
    if not files:
        if not args.no_messages:
            print("pyrg: no files matched the search filters", file=sys.stderr)
        return 1
    out_fh, should_close = _open_output(args.out_file)
    color = _should_color(args, out_fh is sys.stdout) and not args.json
    heading = args.heading if args.heading is not None else color
    t0 = time.monotonic()
    if args.quiet:
        try:
            any_match = _search_quiet(files, cwd, regex_pattern, fixed, args)
        finally:
            if should_close:
                out_fh.close()
        return 0 if any_match else 1
    jobs = [
        {
            "path": str(p),
            "cwd": str(cwd),
            "regex": regex_pattern,
            "fixed": fixed,
            "ignore_case": args.ignore_case,
            "invert": args.invert_match,
            "before": args.before_context,
            "after": args.after_context,
            "max_count": args.max_count,
            "multiline": args.multiline and not args.invert_match,
            "encoding": args.encoding,
            "replace": args.replace,
            "only_matching": args.only_matching,
        }
        for p in files
    ]
    files_searched = 0
    files_matched = 0
    files_errored = 0
    total_matches = 0
    any_match = False

    def _consume(results: Iterator[FileResult]) -> None:

        nonlocal files_searched, files_matched, files_errored, total_matches, any_match
        for result in results:
            if result.error:
                files_errored += 1
                if not args.no_messages:
                    print(f"{result.path}: {result.error}", file=sys.stderr)
                continue
            files_searched += 1
            if result.match_count:
                any_match = True
                files_matched += 1
                total_matches += result.match_count
                emit_result(result, args, out_fh, color, heading)
            elif args.files_without_match:
                _emit_path(result.path, out_fh, color)

    try:
        if MAX_WORKERS <= 1:
            _consume(worker(j) for j in jobs)
        else:
            with ProcessPoolExecutor(max_workers=MAX_WORKERS) as ex:
                futures = [ex.submit(worker, j) for j in jobs]

                def _gen() -> Iterator[FileResult]:

                    for fut in as_completed(futures):
                        try:
                            yield fut.result()
                        except Exception as exc:
                            yield FileResult(path="<worker>", error=str(exc))

                _consume(_gen())
    except KeyboardInterrupt:
        print("\nSearch cancelled.", file=sys.stderr)
        return 130
    finally:
        if should_close:
            out_fh.close()
            if args.out_file:
                print(f"Results written to: {args.out_file}", file=sys.stderr)
    elapsed = time.monotonic() - t0
    if args.stats:
        parts = [
            f"{files_searched} files searched",
            f"{files_matched} matched",
            f"{total_matches} matches",
            f"{elapsed:.2f}s",
        ]
        if files_errored:
            parts.append(f"{files_errored} errors")
        print(", ".join(parts), file=sys.stderr)
    return 0 if any_match else 1


if __name__ == "__main__":
    raise SystemExit(main())
