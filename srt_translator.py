#!/data/data/com.termux/files/usr/bin/env python
"""
srt_translator.py Translate .srt subtitle files between English (en)
and Persian (fa).
The source language is auto-detected per file.

English file -> <stem>_fa.srt (Persian) Persian file -> <stem>_en.srt
(English)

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
