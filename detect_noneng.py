#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a dry-run-by-default CLI that scans a directory for files containing Chinese, Japanese, Korean or Persian script and optionally copies matches into per-language folders.

## Goal
Recursively find files (10 MB cap, text-like only) containing CJK, kana, hangul or Arabic script; print a "Matches" report of relative paths and detected languages; with -c copy each match into ~/tmp/langs/{language}/ with collision-avoiding names; always end with a summary line. Termux/Android.

## Interface
- Script-range constants: CJK_RE covers U+3400-U+4DBF, U+4E00-U+9FFF and U+F900-U+FAFF; KANA_RE U+3040-U+30FF; HANGUL_RE U+1100-U+11FF, U+3130-U+318F and U+AC00-U+D7AF; ARABIC_RE U+0600-U+06FF, U+0750-U+077F, U+FB50-U+FDFF and U+FE70-U+FEFF. MAX_BYTES = 10 MiB.
- dh.SKIP_DIRS: a collection of directory names to prune during the walk (VCS, caches, venvs, node_modules and similar).
- InterpreterPoolExecutor: concurrent.futures.InterpreterPoolExecutor on Python 3.14+, aliased to ProcessPoolExecutor on older interpreters.
- _looks_like_text(data: bytes) -> bool: empty is False; a NUL byte within the first 8192 bytes is False; otherwise more than 90 percent of the first 8192 bytes must be printable (byte 32 or above, or tab, newline, carriage return).
- detect(path_str: str) -> tuple[str, list[str]] | None: skip symlinks; skip empty files and files over MAX_BYTES; skip unreadable (OSError) and non-text files; decode UTF-8 ignoring errors; languages in order: any kana means "japanese"; CJK ideographs without kana means "chinese"; hangul means "korean"; Arabic means "persian"; return (path, langs) or None.
- _walk(root: Path) -> list[str]: iterative stack walk; unreadable directories skipped; symlinks skipped; directories named in SKIP_DIRS pruned; returns file path strings.
- _unique_dest(dest_dir: Path, name: str) -> Path: the plain name when free, else the first free "{stem}_{n}{suffix}" from n = 1.
- main() -> int: argparse description "Recursively detect Chinese/Persian/Japanese/Korean text in files. Dry run by default."; -c / --copy, store_true ("copy matched files into ~/tmp/langs/<lang>/ directories"); positional directory, nargs="?", default "." ("root directory to scan (default: current dir)"). The root is expanduser plus resolve; not a directory prints "error: not a directory: {root}" to stderr and returns 2. The walk runs under a rich console.status ("Walking {root} ..." then "Walking done — {n} file(s)"); scanning submits detect per file to an InterpreterPoolExecutor with as_completed, worker exceptions swallowed as non-matches; a rich Progress with spinner, bar, M-of-N column, elapsed, ETA and a "{found} hits" field updates per completion. Matches print under a "[bold green]Matches" rule, sorted by (path, langs), as "{relative path} → {joined langs}" (full path when not relative); copying runs under console.status("[bold cyan]Copying ..."), creates ~/tmp/langs/{lang} with parents, and copy2 each source to a unique destination. Final line: "Scanned {n} file(s); {hits} match(es). {copied | would copy (dry run)} → {dest_root}/<lang>/". Return 0. Entry: raise SystemExit(main()).

## Behavior & Invariants
- Default is a pure dry run; nothing is copied without -c.
- File contents are never modified; only files at or under MAX_BYTES are read.

## Constraints
 Stdlib plus rich (Console and progress columns) and shutil for copy2; external dh (SKIP_DIRS only).
"""

from __future__ import annotations
import argparse
from pathlib import Path
import re
import shutil
import sys
from typing import TYPE_CHECKING

from dh import SKIP_DIRS


if sys.version_info >= (3, 14):
    from concurrent.futures import InterpreterPoolExecutor
else:  # fallback for older interpreters
    from concurrent.futures import ProcessPoolExecutor as InterpreterPoolExecutor


CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
KANA_RE = re.compile(r"[\u3040-\u309f\u30a0-\u30ff]")
HANGUL_RE = re.compile(r"[\u1100-\u11ff\u3130-\u318f\uac00-\ud7af]")
ARABIC_RE = re.compile(r"[\u0600-\u06ff\u0750-\u077f\ufb50-\ufdff\ufe70-\ufeff]")
MAX_BYTES: int = 10 * 1024 * 1024


def _looks_like_text(data: bytes) -> bool:
    if not data:
        return False
    if b"\x00" in data[:8192]:
        return False
    sample = data[:8192]
    printable = sum(1 for b in sample if b >= 32 or b in (9, 10, 13))
    return printable / len(sample) > 0.90


def detect(path_str: str) -> tuple[str, list[str]] | None:

    path = Path(path_str)
    try:
        if path.is_symlink():
            return None
        size = path.stat().st_size
        if size == 0 or size > MAX_BYTES:
            return None
        data = path.read_bytes()
    except OSError:
        return None
    if not _looks_like_text(data):
        return None
    text = data.decode("utf-8", errors="ignore")
    has_kana = KANA_RE.search(text) is not None
    has_cjk = CJK_RE.search(text) is not None
    langs: list[str] = []
    if has_kana:
        langs.append("japanese")
    if has_cjk and not has_kana:
        langs.append("chinese")
    if HANGUL_RE.search(text):
        langs.append("korean")
    if ARABIC_RE.search(text):
        langs.append("persian")
    return (path_str, langs) if langs else None


def _walk(root: Path) -> list[str]:

    out: list[str] = []
    stack: list[Path] = [root]
    while stack:
        current = stack.pop()
        try:
            entries = list(current.iterdir())
        except OSError:
            continue
        for entry in entries:
            try:
                if entry.is_symlink():
                    continue
                if entry.is_dir():
                    if entry.name in SKIP_DIRS:
                        continue
                    stack.append(entry)
                elif entry.is_file():
                    out.append(str(entry))
            except OSError:
                continue
    return out


def _unique_dest(dest_dir: Path, name: str) -> Path:

    dest = dest_dir / name
    if not dest.exists():
        return dest
    stem, suffix = Path(name).stem, Path(name).suffix
    i = 1
    while True:
        candidate = dest_dir / f"{stem}_{i}{suffix}"
        if not candidate.exists():
            return candidate
        i += 1


def main() -> int:

    from concurrent.futures import as_completed
    from rich.console import Console
    from rich.progress import (
        BarColumn,
        MofNCompleteColumn,
        Progress,
        SpinnerColumn,
        TextColumn,
        TimeElapsedColumn,
        TimeRemainingColumn,
    )

    parser = argparse.ArgumentParser(
        description="Recursively detect Chinese/Persian/Japanese/Korean text in files. Dry run by default."
    )
    parser.add_argument(
        "-c", "--copy", action="store_true", help="copy matched files into ~/tmp/langs/<lang>/ directories"
    )
    parser.add_argument("directory", nargs="?", default=".", help="root directory to scan (default: current dir)")
    args = parser.parse_args()
    console = Console()
    root = Path(args.directory).expanduser().resolve()
    if not root.is_dir():
        print(f"error: not a directory: {root}", file=sys.stderr)
        return 2
    with console.status(f"[bold cyan]Walking[/] {root} …") as status:
        files = _walk(root)
        status.update(f"[bold cyan]Walking done[/] — {len(files)} file(s)")
    hits: list[tuple[str, list[str]]] = []
    progress = Progress(
        SpinnerColumn(),
        TextColumn("[bold blue]{task.description}"),
        BarColumn(),
        MofNCompleteColumn(),
        TextColumn("[dim]{task.fields[found]} hits"),
        TimeElapsedColumn(),
        TextColumn("eta"),
        TimeRemainingColumn(),
        console=console,
        transient=False,
    )
    with progress:
        task = progress.add_task("Scanning", total=len(files), found=0)
        with InterpreterPoolExecutor() as ex:
            futures = {ex.submit(detect, f): f for f in files}
            for fut in as_completed(futures):
                try:
                    result = fut.result()
                except Exception:
                    result = None
                if result is not None:
                    hits.append(result)
                progress.update(task, advance=1, found=len(hits))
    dest_root = Path.home() / "tmp" / "langs"
    if hits:
        console.rule("[bold green]Matches")
        for path_str, langs in sorted(hits):
            src = Path(path_str)
            try:
                rel = src.relative_to(root)
            except ValueError:
                rel = src
            console.print(f"{rel} [bold magenta]→[/] {', '.join(langs)}")
        if args.copy:
            with console.status("[bold cyan]Copying …"):
                for path_str, langs in hits:
                    src = Path(path_str)
                    for lang in langs:
                        dest_dir = dest_root / lang
                        dest_dir.mkdir(parents=True, exist_ok=True)
                        dest = _unique_dest(dest_dir, src.name)
                        shutil.copy2(src, dest)
    verb = "copied" if args.copy else "would copy (dry run)"
    console.print(
        f"\n[bold]Scanned[/] {len(files)} file(s); "
        f"[bold green]{len(hits)}[/] match(es). "
        f"[italic]{verb}[/] → {dest_root}/<lang>/"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
