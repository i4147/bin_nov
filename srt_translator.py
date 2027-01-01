#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement an asyncio Termux CLI that batch-translates .srt subtitle files between English and Persian with googletrans, auto-detecting each file's language and writing translated siblings atomically under a rich progress bar.

## Goal
Scan a directory for .srt subtitle files, detect per file whether the subtitle text is English or Persian, and produce the opposite-language sibling: an English file becomes "{stem}_fa.srt" (Persian), a Persian file becomes "{stem}_en.srt" (English). Subtitle indexes and timing lines are never touched; only text bodies are sent to the translator in batches with retries, rate limiting, and a byte-based progress bar. Outputs are our own files afterwards and are skipped as inputs unless --overwrite.

## Interface
Module-level names (part of the contract):
- console: a rich Console instance used for all terminal output.
- PERSIAN_RE: compiled regex matching any character in the Arabic and Persian script Unicode blocks U+0600 through U+06FF, U+0750 through U+077F, U+FB50 through U+FDFF, U+FE70 through U+FEFF.
- LATIN_RE: compiled regex matching a single ASCII letter A-Z or a-z.
- OUTPUT_SUFFIXES: tuple ("_fa", "_en") naming the suffixes of files this tool produced.

Functions: parse_srt(text) -> list of (header_lines, body_lines) blocks; detect_language(blocks) -> "fa", "en", or None; atomic_write(path: Path, content: str) -> None; _maybe_await(value) (async); translate_texts(translator, texts, src, dest, args, on_batch) (async) -> list[str]; process_file(path, translator, args, progress, task, size) (async) -> "done" or "skipped"; collect_files(root, recursive) -> list[Path]; run(args) (async); parse_args() -> argparse.Namespace; main() -> None.

- parse_srt: split the stripped document on blank-line runs; within each block the header is every line up to and including the first line containing "-->" (the timing line) and the body is the remainder; a block with no timing line is malformed and is kept verbatim as header with an empty body.
- detect_language: count PERSIAN_RE vs LATIN_RE matches across all body text (headers excluded); no letters at all -> None; otherwise "fa" when Persian count strictly exceeds Latin count, else "en" (ties go to English).
- atomic_write: write content to a sibling temp file named "{filename}.tmp" with UTF-8 and LF newlines, then os.replace it over the target, so partial outputs never survive a crash.
- CLI: argparse, prog default, description "Translate .srt files between English and Persian." Flags: --dir default "." (directory to scan); -r/--recursive store_true (also scan subdirectories); --overwrite store_true (overwrite existing outputs); --dry-run store_true (show what would be translated without writing); --batch-size int default 25 (subtitle blocks per API request); --retries int default 3 (attempts per batch before giving up); --delay float default 0.5 (seconds between batches). parse_args rejects batch-size < 1, retries < 1, or delay < 0 with the argparse error "--batch-size and --retries must be >= 1, --delay must be >= 0".
- External contracts: googletrans.Translator() constructed once; translator.translate(batch, src=src, dest=dest) may be sync or async depending on the library version (hence _maybe_await, which awaits awaitables and passes through anything else) and returns objects with a .text attribute, one per input string or a single object; rich Console and rich.progress columns (TextColumn, BarColumn, DownloadColumn, TransferSpeedColumn, TimeRemainingColumn) drive the UI. googletrans and rich.progress are imported lazily inside run; rich.console at module top; inspect lazily inside _maybe_await.

## Behavior and Invariants
- collect_files: with --recursive use the scandir-based rglob (skipping symlinks and heavy dirs like .git, caches, venvs, node_modules), otherwise the directory's immediate children; keep only sorted regular files whose lowercased suffix is .srt; drop files whose lowercased stem ends with _fa or _en so produced outputs are never re-translated.
- run: with no files print a yellow "No .srt files found in {resolved dir}" and finish. Otherwise print bold "Found {n} subtitle file(s), {kb} KB total" followed by a blank line, create the Translator, and run a rich Progress (bold-blue task description, bar, downloaded-bytes column, transfer speed, ETA) with one overall task whose total is the sum of input file sizes. Each file's turn updates the task description to the file name.
- process_file: read the file as UTF-8 with BOM tolerance and undecodable bytes replaced; normalize CRLF and bare CR line endings to LF. Language detection None -> yellow "Skipping {name}: no English or Persian text found" and return "skipped". Existing output without --overwrite -> yellow "Skipping {name}: {output} exists (use --overwrite)". Dry run -> cyan "Would translate {name} ({lang} -> {target}) into {output}" and "skipped" without any API call. Only blocks with non-empty bodies are translated; the block headers are preserved byte-for-byte. Progress advances proportionally to characters translated (size times batch characters over total characters). Bodies are re-joined with the translated text split on newlines so multi-line subtitle blocks survive; the file is re-serialized as blocks separated by one blank line with a final trailing newline and written atomically. Success prints a green check line "{name} ({lang} -> {target}) saved as {output}" and returns "done". A finally clause tops up the progress bar to the file's full size so skips and failures never leave it short.
- translate_texts: iterate fixed-size batches in order; each batch is retried up to --retries times; results are coerced to a list and a result-count mismatch raises ValueError; between attempts sleep exponentially (2 raised to the attempt number); a batch that exhausts its retries prints a yellow "Batch failed after {n} tries, keeping original text: {exc}" and keeps the original strings for that batch (translation is never partially destructive); after every batch invoke the on_batch callback with the batch's character total and sleep --delay seconds when positive.
- Concurrency: asyncio-driven but effectively sequential per file (files are processed one at a time); the only parallelism is the batched API call itself.
- Failure isolation: an exception during one file is caught by run, counted as failed, printed as a red "{name}: {exc}", and the loop continues. Final summary is bold "Finished: {done} translated, {skipped} skipped, {failed} failed".
- main runs the coroutine with asyncio.run; Ctrl+C prints a red "Interrupted by user." and exits with code 130. Entry calls main() directly (no extra SystemExit wrapper).

## Constraints
- Shebang: #!/data/data/com.termux/files/usr/bin/env python. This module does NOT include from __future__ import annotations.
- Stdlib: argparse, asyncio, fnmatch, os, pathlib, re, sys, inspect (lazy). Third-party: rich (Console at top level; progress columns lazy), googletrans (lazy). Keep the lazy imports so parsing/scan-only invocations stay cheap.
- Keep: batching by block count, per-batch retry with exponential backoff, original-text fallback on failure, atomic output writes, the _fa/_en output-suffix convention, and the byte-proportional progress accounting.
"""

import argparse
import asyncio
from fnmatch import fnmatchcase
import os
from pathlib import Path
import re
import sys

from rich.console import Console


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


console = Console()

# Unicode blocks for Arabic/Persian script letters
PERSIAN_RE = re.compile(r"[\u0600-\u06FF\u0750-\u077F\uFB50-\uFDFF\uFE70-\uFEFF]")
LATIN_RE = re.compile(r"[A-Za-z]")
OUTPUT_SUFFIXES = ("_fa", "_en")  # files we produced; skipped as inputs


# ----------------------------------------------------------------------
# SRT parsing / writing
# ----------------------------------------------------------------------
def parse_srt(text):
    """
    Split an SRT document into blocks of (header_lines, body_lines).
    header = index line + timing line (kept untouched)
    body   = subtitle text lines (translated)
    """
    blocks = []
    for raw in re.split(r"\n\s*\n", text.strip()):
        lines = raw.splitlines()
        if not lines:
            continue
        timing_idx = next((i for i, ln in enumerate(lines) if "-->" in ln), None)
        if timing_idx is None:  # malformed block: keep as-is
            blocks.append((lines, []))
        else:
            blocks.append((lines[: timing_idx + 1], lines[timing_idx + 1 :]))
    return blocks


def detect_language(blocks):
    """
    Auto-detect the subtitle language by counting script characters
    in the subtitle text (timestamps and indexes are ignored).
    Returns 'fa', 'en', or None if no letters are found.
    """
    sample = " ".join("\n".join(body) for _, body in blocks)
    fa_count = len(PERSIAN_RE.findall(sample))
    en_count = len(LATIN_RE.findall(sample))
    if fa_count == 0 and en_count == 0:
        return None
    return "fa" if fa_count > en_count else "en"


def atomic_write(path: Path, content: str):
    """Write to a temp file first, then replace, so partial files are never left behind."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(content, encoding="utf-8", newline="\n")
    os.replace(tmp, path)


# ----------------------------------------------------------------------
# Translation
# ----------------------------------------------------------------------
async def _maybe_await(value):
    """googletrans versions differ on sync/async; handle both."""
    import inspect

    return await value if inspect.isawaitable(value) else value


async def translate_texts(translator, texts, src, dest, args, on_batch):
    """Translate a list of strings in batches, with retries. Failed batches keep the original text."""
    results = list(texts)
    for start in range(0, len(texts), args.batch_size):
        batch = texts[start : start + args.batch_size]
        translated = None

        for attempt in range(1, args.retries + 1):
            try:
                res = await _maybe_await(translator.translate(batch, src=src, dest=dest))
                if not isinstance(res, list):
                    res = [res]
                if len(res) != len(batch):
                    raise ValueError(f"expected {len(batch)} results, got {len(res)}")
                translated = [r.text for r in res]
                break
            except Exception as exc:
                if attempt == args.retries:
                    console.print(f"[yellow]  Batch failed after {attempt} tries, keeping original text: {exc}")
                else:
                    await asyncio.sleep(2**attempt)  # exponential backoff

        if translated is not None:
            results[start : start + len(batch)] = translated

        on_batch(sum(len(t) for t in batch))
        if args.delay > 0:
            await asyncio.sleep(args.delay)  # be gentle with the endpoint
    return results


# ----------------------------------------------------------------------
# File processing
# ----------------------------------------------------------------------
async def process_file(path, translator, args, progress, task, size):
    """Translate one .srt file. Returns 'done' or 'skipped'. Always advances the bar by `size`."""
    advanced = 0.0

    def bump(nbytes):
        nonlocal advanced
        advanced += nbytes
        progress.advance(task, nbytes)

    try:
        raw = path.read_text(encoding="utf-8-sig", errors="replace")
        raw = raw.replace("\r\n", "\n").replace("\r", "\n")
        blocks = parse_srt(raw)

        lang = detect_language(blocks)
        if lang is None:
            console.print(f"[yellow]Skipping {path.name}: no English or Persian text found")
            return "skipped"

        target = "fa" if lang == "en" else "en"
        out_path = path.with_name(f"{path.stem}_{target}{path.suffix}")

        if out_path.exists() and not args.overwrite:
            console.print(f"[yellow]Skipping {path.name}: {out_path.name} exists (use --overwrite)")
            return "skipped"

        if args.dry_run:
            console.print(f"[cyan]Would translate {path.name} ({lang} -> {target}) into {out_path.name}")
            return "skipped"

        # Only blocks that have text get translated; headers/timings are untouched
        idx = [i for i, (_, body) in enumerate(blocks) if body]
        texts = ["\n".join(blocks[i][1]) for i in idx]
        total_chars = max(sum(len(t) for t in texts), 1)

        if texts:
            translated = await translate_texts(
                translator, texts, lang, target, args, on_batch=lambda chars: bump(size * chars / total_chars)
            )
            for i, new_text in zip(idx, translated):
                blocks[i] = (blocks[i][0], new_text.split("\n"))

        content = "\n\n".join("\n".join(header + body) for header, body in blocks) + "\n"
        atomic_write(out_path, content)
        console.print(f"[green]✓ {path.name} ({lang} -> {target}) saved as {out_path.name}")
        return "done"
    finally:
        if advanced < size:  # keep the bar accurate even on skip/error
            bump(size - advanced)


def collect_files(root, recursive):
    base = Path(root)
    candidates = rglob(base, "*") if recursive else base.iterdir()
    files = []
    for p in sorted(candidates):
        if not p.is_file() or p.suffix.lower() != ".srt":
            continue
        if p.stem.lower().endswith(OUTPUT_SUFFIXES):  # don't re-translate our own outputs
            continue
        files.append(p)
    return files


async def run(args):
    from googletrans import Translator
    from rich.progress import BarColumn, DownloadColumn, Progress, TextColumn, TimeRemainingColumn, TransferSpeedColumn

    files = collect_files(args.dir, args.recursive)
    if not files:
        console.print(f"[yellow]No .srt files found in {Path(args.dir).resolve()}")
        return

    total_bytes = sum(p.stat().st_size for p in files)
    translator = Translator()
    stats = {"done": 0, "skipped": 0, "failed": 0}

    console.print(f"[bold]Found {len(files)} subtitle file(s), {total_bytes / 1024:.1f} KB total\n")

    # downloaded / total, auto KB/MB
    # estimated time remaining
    with Progress(
        TextColumn("[bold blue]{task.description}"),
        BarColumn(),
        DownloadColumn(),
        TransferSpeedColumn(),
        TimeRemainingColumn(),
        console=console,
    ) as progress:
        overall = progress.add_task("Starting...", total=total_bytes)

        for path in files:
            size = path.stat().st_size
            progress.update(overall, description=path.name)
            try:
                status = await process_file(path, translator, args, progress, overall, size)
                stats[status] += 1
            except Exception as exc:
                stats["failed"] += 1
                console.print(f"[red]✗ {path.name}: {exc}")

    console.print(
        f"\n[bold]Finished:[/bold] {stats['done']} translated, {stats['skipped']} skipped, {stats['failed']} failed"
    )


def parse_args():
    p = argparse.ArgumentParser(description="Translate .srt files between English and Persian.")
    p.add_argument("--dir", default=".", help="Directory to scan (default: current directory)")
    p.add_argument("-r", "--recursive", action="store_true", help="Also scan subdirectories")
    p.add_argument("--overwrite", action="store_true", help="Overwrite existing *_fa.srt / *_en.srt files")
    p.add_argument("--dry-run", action="store_true", help="Show what would be translated without writing files")
    p.add_argument("--batch-size", type=int, default=25, help="Subtitle blocks per API request (default: 25)")
    p.add_argument("--retries", type=int, default=3, help="Attempts per batch before giving up (default: 3)")
    p.add_argument("--delay", type=float, default=0.5, help="Seconds to wait between batches (default: 0.5)")
    args = p.parse_args()
    if args.batch_size < 1 or args.retries < 1 or args.delay < 0:
        p.error("--batch-size and --retries must be >= 1, --delay must be >= 0")
    return args


def main():
    args = parse_args()
    try:
        asyncio.run(run(args))
    except KeyboardInterrupt:
        console.print("[red]Interrupted by user.")
        sys.exit(130)


if __name__ == "__main__":
    main()
