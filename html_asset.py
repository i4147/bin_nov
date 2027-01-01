#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a CLI that extracts inline style and script blocks from HTML files into external asset files, either rewriting the HTML to link them or just dumping the block bodies.

## Goal
For every HTML/HTM/XHTML file given (files or directories, default current directory), find inline <style> and <script> (without src) blocks and, in rewrite mode, write each block to a content-hashed file under an assets directory and replace the block in the HTML with a <link> or <script src> tag; in dump mode, write block bodies to css/ and js/ directories and leave the HTML untouched. Exact source spans (not regex re-scanning) drive the replacement so duplicate blocks cannot collide. Files are processed in parallel with a process pool. Exit 1 only when some file errored.

## Interface
Dataclasses (slots): InlineBlock(kind: str, content: str, attrs: dict[str, str | None], start: int, end: int) where kind is "css" or "js" and start/end are character offsets of the opening tag and just past the closing tag; FileResult(path: Path, css: int = 0, js: int = 0, error: str = "").
Parser: InlineParser(html.parser.HTMLParser) constructed with convert_charrefs=False: __init__(source) precomputes line-start offsets so _offset() converts getpos() (line, col) pairs into absolute character offsets; handle_starttag begins capture for <style> and for <script> lacking a src attribute (attrs kept as a dict, valueless attributes stored as None); handle_data appends to the open chunk list while a block is open; handle_entityref and handle_charref append the raw reference text (ampersand form) only inside js blocks; handle_endtag closes a kind-matching block; content is the joined chunks stripped, and only non-empty content is recorded, with end computed as the offset after the next ">" from the close-tag start.
Functions:
- parse_blocks(source: str, min_size: int) -> list[InlineBlock]: feed plus close; any parser exception yields []; blocks shorter than min_size are filtered out.
- attrs_text(attrs: dict[str, str | None], skip: set[str]) -> str: rebuild attributes (bare key when value is None, key="value" otherwise) skipping keys in skip; leading space when non-empty.
- unique_file(directory: Path, stem: str, suffix: str) -> Path: first free "{stem}{suffix}", then "{stem}_{n}{suffix}" from n = 1.
- process_rewrite(path, assets_name, min_size, dry_run) -> FileResult; process_dump(path, out_root, min_size, dry_run) -> FileResult.
- process_one(job: tuple[Path, str, str, int, bool]) -> FileResult: pool-worker dispatch; files over MAX_FILE_BYTES return error "file too large (>50 MiB)"; OSError becomes error str(exc); dump mode uses Path.cwd() as out_root.
- find_html_files(inputs: Sequence[Path]) -> list[Path]: inputs or [cwd]; directories walked with rglob; accept files whose lowercased suffix is in HTML_SUFFIXES ({.html, .htm, .xhtml}) and whose size is greater than zero; dedupe by resolved path; sorted.
- cmd_extract(args) -> int; build_parser() -> argparse.ArgumentParser; main(argv: Sequence[str] | None = None) -> int; entry raise SystemExit(main()).
Constants: HTML_SUFFIXES, MAX_FILE_BYTES = 52428800, _RGLIB_SKIP_DIRS, and the shared scandir-based rglob walker (skips symlinks and heavy directories).
External: from dh import atomic_write - atomic_write(path, text, encoding="utf-8") writes through a temp file plus rename so a crash never leaves a truncated file.

## Behavior & Invariants
rewrite mode per file: asset name "{stem}_{sha256(content) first 12 hex chars}{.css|.js}" inside {parent}/{assets_name}/{css|js}; when the hash name already exists, unique_file picks the next free variant; href = "{assets_name}/{subdir}/{filename}"; the css replacement tag is a link tag with rel=stylesheet, the href, and leftover attributes minus href/rel; the js replacement is a script tag with the src and leftover attributes minus src. Unless dry-run: directories are created, the block content plus a trailing newline is written with atomic_write, then all replacements are spliced into the source in descending start order and the rewritten HTML is written back with atomic_write. css/js counters increment per extracted block.
dump mode: each block body is written to {cwd}/{css|js}/{random name from secrets.token_hex(5)}{suffix} via unique_file plus atomic_write; the HTML file is never modified.
cmd_extract: no files -> "No HTML files found." exit 0; a concurrent.futures ProcessPoolExecutor with max_workers = max(1, workers value) maps process_one over all jobs; error results print "error: {path}: {msg}" to stderr and are counted; good results accumulate and, unless -q, print "{path}: {would extract|extracted} {c} CSS, {j} JS" when either count is nonzero (the verb is "would extract" under --dry-run); summary "Summary: {n} file(s), {c} CSS, {j} JS, {e} error(s)."; exit 1 if any errors else 0.
CLI: required subcommand extract (dest "command") with: positional paths nargs "*" type=Path; -m/--mode choices rewrite|dump default rewrite; -a/--assets-dir default "assets"; -M/--min-size int default 0; -w/--workers int default 8; -q/--quiet; -n/--dry-run store_true.

## Constraints
Stdlib: argparse, collections.abc, dataclasses, fnmatch, hashlib, html.parser, os, pathlib, secrets, sys, typing, concurrent.futures (imported inside cmd_extract). External: dh.atomic_write as above. Keep the HTMLParser span-tracking design (no regex-based block replacement), content-hash naming in rewrite mode, random naming in dump mode, and the process-pool batching. Shebang: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations required; main guarded.
"""

from __future__ import annotations
import argparse
from collections.abc import Sequence
from dataclasses import dataclass
from fnmatch import fnmatchcase
import hashlib
import html.parser
import os
from pathlib import Path
import secrets
import sys
from typing import TYPE_CHECKING

from dh import atomic_write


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


HTML_SUFFIXES: frozenset[str] = frozenset({".html", ".htm", ".xhtml"})
MAX_FILE_BYTES: int = 50 * 1024 * 1024


@dataclass(slots=True)
class InlineBlock:
    """One inline <style>/<script> block with its source span."""

    kind: str  # "css" | "js"
    content: str
    attrs: dict[str, str | None]
    start: int  # offset of "<style"/"<script"
    end: int  # offset just past "</style>"/"</script>"


@dataclass(slots=True)
class FileResult:
    """Counts from processing one HTML file."""

    path: Path
    css: int = 0
    js: int = 0
    error: str = ""


class InlineParser(html.parser.HTMLParser):
    """Collect inline style/script blocks with exact character spans."""

    def __init__(self, source: str) -> None:
        super().__init__(convert_charrefs=False)
        self._source: str = source
        self._line_starts: list[int] = [0] + [i + 1 for i, ch in enumerate(source) if ch == "\n"]
        self.blocks: list[InlineBlock] = []
        self._open_kind: str | None = None
        self._open_attrs: dict[str, str | None] = {}
        self._open_start: int = 0
        self._chunks: list[str] = []

    def _offset(self) -> int:
        line, col = self.getpos()
        return self._line_starts[line - 1] + col

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map: dict[str, str | None] = dict(attrs)
        if tag == "style":
            self._begin("css", attr_map)
        elif tag == "script" and "src" not in attr_map:
            self._begin("js", attr_map)

    def _begin(self, kind: str, attrs: dict[str, str | None]) -> None:
        self._open_kind = kind
        self._open_attrs = attrs
        self._open_start = self._offset()
        self._chunks = []

    def handle_data(self, data: str) -> None:
        if self._open_kind is not None:
            self._chunks.append(data)

    def handle_entityref(self, name: str) -> None:
        if self._open_kind == "js":
            self._chunks.append(f"&{name};")

    def handle_charref(self, name: str) -> None:
        if self._open_kind == "js":
            self._chunks.append(f"&#{name};")

    def handle_endtag(self, tag: str) -> None:
        expected: str | None = {"style": "css", "script": "js"}.get(tag)
        if expected is None or expected != self._open_kind:
            return
        close_start: int = self._offset()
        close_end: int = self._source.find(">", close_start) + 1
        content: str = "".join(self._chunks).strip()
        if content:
            self.blocks.append(InlineBlock(expected, content, self._open_attrs, self._open_start, close_end))
        self._open_kind = None
        self._chunks = []


def parse_blocks(source: str, min_size: int) -> list[InlineBlock]:
    """Return inline blocks of at least *min_size* characters."""
    parser = InlineParser(source)
    try:
        parser.feed(source)
        parser.close()
    except Exception:
        return []
    return [b for b in parser.blocks if len(b.content) >= min_size]


def attrs_text(attrs: dict[str, str | None], skip: set[str]) -> str:
    """Render leftover HTML attributes for a replacement tag."""
    parts: list[str] = []
    for key, value in attrs.items():
        if key in skip:
            continue
        parts.append(key if value is None else f'{key}="{value}"')
    return (" " + " ".join(parts)) if parts else ""


def unique_file(directory: Path, stem: str, suffix: str) -> Path:
    """First free ``stem[.N]suffix`` path inside *directory*."""

    candidate: Path = directory / f"{stem}{suffix}"
    counter: int = 1
    while candidate.exists():
        candidate = directory / f"{stem}_{counter}{suffix}"
        counter += 1
    return candidate


def process_rewrite(path: Path, assets_name: str, min_size: int, dry_run: bool) -> FileResult:
    """Extract blocks to hash-named files and link them from the HTML."""

    source: str = path.read_text(encoding="utf-8", errors="replace")
    blocks: list[InlineBlock] = parse_blocks(source, min_size)
    if not blocks:
        return FileResult(path)
    result = FileResult(path)
    replacements: list[tuple[int, int, str]] = []
    for block in blocks:
        digest: str = hashlib.sha256(block.content.encode()).hexdigest()[:12]
        subdir: str = "css" if block.kind == "css" else "js"
        target_dir: Path = path.parent / assets_name / subdir
        suffix: str = ".css" if block.kind == "css" else ".js"
        target: Path = target_dir / f"{path.stem}_{digest}{suffix}"
        if target.exists():
            target = unique_file(target_dir, f"{path.stem}_{digest}", suffix)
        href: str = f"{assets_name}/{subdir}/{target.name}"
        if block.kind == "css":
            tag: str = f'<link rel="stylesheet" href="{href}"{attrs_text(block.attrs, {"href", "rel"})}>'
            result.css += 1
        else:
            tag = f'<script src="{href}"{attrs_text(block.attrs, {"src"})}></script>'
            result.js += 1
        if not dry_run:
            target_dir.mkdir(parents=True, exist_ok=True)
            atomic_write(target, block.content + "\n", encoding="utf-8")
        replacements.append((block.start, block.end, tag))
    if not dry_run:
        rewritten: str = source
        for start, end, tag in sorted(replacements, reverse=True):
            rewritten = rewritten[:start] + tag + rewritten[end:]
        atomic_write(path, rewritten, encoding="utf-8")
    return result


def process_dump(path: Path, out_root: Path, min_size: int, dry_run: bool) -> FileResult:
    """Dump block bodies into css/ / js/ without touching the HTML."""

    source: str = path.read_text(encoding="utf-8", errors="replace")
    result = FileResult(path)
    for block in parse_blocks(source, min_size):
        directory: Path = out_root / ("css" if block.kind == "css" else "js")
        suffix: str = ".css" if block.kind == "css" else ".js"
        if not dry_run:
            directory.mkdir(parents=True, exist_ok=True)
            target: Path = unique_file(directory, secrets.token_hex(5), suffix)
            atomic_write(target, block.content + "\n", encoding="utf-8")
        if block.kind == "css":
            result.css += 1
        else:
            result.js += 1
    return result


def process_one(job: tuple[Path, str, str, int, bool]) -> FileResult:
    """Dispatch one file to the chosen mode (pool-worker friendly)."""

    path, mode, assets_name, min_size, dry_run = job
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            return FileResult(path, error="file too large (>50 MiB)")
        if mode == "dump":
            return process_dump(path, Path.cwd(), min_size, dry_run)
        return process_rewrite(path, assets_name, min_size, dry_run)
    except OSError as exc:
        return FileResult(path, error=str(exc))


def find_html_files(inputs: Sequence[Path]) -> list[Path]:
    """Collect HTML files from file/dir arguments."""

    roots: list[Path] = list(inputs) or [Path.cwd()]
    found: set[Path] = set()
    for root in roots:
        candidates = rglob(root, "*") if root.is_dir() else iter((root,))
        for path in candidates:
            if path.is_file() and path.suffix.lower() in HTML_SUFFIXES and path.stat().st_size > 0:
                found.add(path.resolve())
    return sorted(found)


def cmd_extract(args: argparse.Namespace) -> int:
    """Run the ``extract`` subcommand."""

    from concurrent.futures import ProcessPoolExecutor

    files: list[Path] = find_html_files(args.paths)
    if not files:
        print("No HTML files found.")
        return 0
    jobs: list[tuple[Path, str, str, int, bool]] = [
        (p, args.mode, args.assets_dir, args.min_size, args.dry_run) for p in files
    ]
    totals = FileResult(Path())
    errors: int = 0
    with ProcessPoolExecutor(max_workers=max(1, args.workers)) as pool:
        for result in pool.map(process_one, jobs):
            if result.error:
                errors += 1
                print(f"error: {result.path}: {result.error}", file=sys.stderr)
                continue
            totals.css += result.css
            totals.js += result.js
            if not args.quiet and (result.css or result.js):
                verb: str = "would extract" if args.dry_run else "extracted"
                print(f"{result.path}: {verb} {result.css} CSS, {result.js} JS")
    print(f"Summary: {len(files)} file(s), {totals.css} CSS, {totals.js} JS, {errors} error(s).")
    return 1 if errors else 0


def build_parser() -> argparse.ArgumentParser:
    """Create the command-line parser."""

    parser = argparse.ArgumentParser(description="Extract inline CSS/JS from HTML.")
    sub = parser.add_subparsers(dest="command", required=True)
    ex = sub.add_parser("extract", help="Extract inline <style>/<script> blocks")
    ex.add_argument("paths", nargs="*", type=Path, help="Files or dirs (default: .)")
    ex.add_argument(
        "-m",
        "--mode",
        choices=("rewrite", "dump"),
        default="rewrite",
        help="rewrite: assets/ + link tags; dump: css//js/ only",
    )
    ex.add_argument("-a", "--assets-dir", default="assets", help="Assets dir name (rewrite mode)")
    ex.add_argument("-M", "--min-size", type=int, default=0, help="Skip blocks shorter than N chars")
    ex.add_argument("-w", "--workers", type=int, default=8)
    ex.add_argument("-q", "--quiet", action="store_true")
    ex.add_argument("-n", "--dry-run", action="store_true")
    ex.set_defaults(handler=cmd_extract)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point."""

    args: argparse.Namespace = build_parser().parse_args(argv)
    return int(args.handler(args))


if __name__ == "__main__":
    raise SystemExit(main())
