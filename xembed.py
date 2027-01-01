#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI tool that scans HTML/CSS/JS/JSON/SVG sources for embedded base64 data-URIs, extracts each payload into a hash-named file under an assets folder, optionally rewrites the sources to relative links, and iterates until newly written text assets are clean.

## Goal
Given files and/or directories, find every data-URI of the form "data:[mime][params];base64,payload", decode the payload, store it as a 16-hex-character SHA-256 prefix plus a resolved extension inside the assets directory, and (with -x) replace each URI in the source with a relative URL-quoted link to the asset. Newly created text assets (css, svg, js, json, html, htm, txt, xml) are themselves scanned in later passes until no new assets appear or a pass limit is reached. Finish with a per-file report and a summary via rich.

## Interface
CLI (argparse, ArgumentDefaultsHelpFormatter):
- inputs: nargs="*", type=Path — files and/or directories to scan (default: current directory).
- -x/--replace: store_true — replace data-URIs with relative links and keep extracting until clean.
- -a/--assets: type=Path, default Path("assets") — output folder; a relative path resolves against the single input directory when exactly one directory input is given, otherwise against the cwd.
- -s/--suffixes: nargs="+", default from DEFAULT_SUFFIXES (".html", ".css", ".svg", ".js", ".json") — file suffixes scanned inside directories.
- -e/--exclude: nargs="*", default from dh.SKIP_DIRS — directory basenames to skip.
- -m/--min-size: int, default 0, metavar BYTES — ignore decoded payloads smaller than this.
- -b/--backup: store_true — write "<name>.bak" copies of originals before rewriting (never for asset files themselves).
- -d/--dry-run: store_true — report actions without writing anything.
- -M/--manifest: store_true — write/update assets/manifest.json.
- -o/--overwrite: store_true — overwrite existing asset files sharing the same hash name.
- -v/--verbose: store_true — per-file actions and pass progress.
- -A/--max-passes: int, default 32, metavar N — safety limit on iterative extraction passes.
main(argv: Sequence[str] | None = None) -> int: 0 normally, 1 when any errors were recorded, 2 for inputs that cannot be resolved (stderr "cannot resolve {raw}") or do not exist (stderr "not found: {raw}"). parse_args(argv) is public.

Dataclasses: Options (frozen, slots) with fields roots: tuple[Path, ...], assets: Path, suffixes: frozenset[str], exclude: frozenset[str], min_size: int, replace, backup, dry_run, manifest, verbose, overwrite: bool, max_passes: int. ManifestEntry: mime: str, size: int, sources: list[str] defaulting to empty. Stats: int counters files_scanned, files_changed, found, saved, duplicates, skipped, errors, passes (all default 0) plus manifest: dict[str, ManifestEntry] and per_file: list[tuple[str, int]].

Functions: decode_payload(raw: str) -> bytes | None; sniff_extension(payload: bytes) -> str | None; resolve_extension(mime: str | None, payload: bytes) -> str; safe_relative_to(path: Path, start: Path) -> Path; build_link(asset: Path, source: Path) -> str; should_skip_dir(name: str, exclude: frozenset[str]) -> bool; iter_sources(opts) -> Iterator[Path]; source_label(path, opts) -> str; process_file(path, opts, stats, *, is_asset: bool = False) -> list[Path]; run_until_clean(opts, stats) -> None; write_manifest(opts, stats) -> None; print_report(console, stats) -> None; print_summary(console, opts, stats) -> None.

Constants: PATTERN, a compiled DOTALL regex matching a data-URI: an optional MIME type (type/subtype characters), optional semicolon-separated parameters, the literal ";base64," and the base64 body (letters, digits, plus, slash or URL-safe hyphen/underscore, up to two "="), with a lookbehind preventing a match when the preceding character is alphanumeric, underscore, plus, slash, or hyphen. MIME_EXT maps: image/jpeg->.jpg, image/svg+xml->.svg, image/x-icon and image/vnd.microsoft.icon->.ico, image/webp, image/png, image/gif, text/plain->.txt, text/css->.css, text/html->.html, application/javascript->.js, application/json->.json, font/woff2->.woff2, font/woff->.woff, font/ttf->.ttf, font/otf->.otf, application/font-woff->.woff, application/font-woff2->.woff2, application/x-font-ttf->.ttf, application/x-font-woff->.woff, application/vnd.ms-fontobject->.eot, application/octet-stream->"" (empty string means sniff instead). SIGNATURES, in order: PNG magic -> .png, JPEG (ff d8 ff) -> .jpg, GIF87a and GIF89a -> .gif, "%PDF-" -> .pdf, "wOF2" -> .woff2, "wOFF" -> .woff, "OTTO" -> .otf, TTF (00 01 00 00) -> .ttf, ICO (00 00 01 00) -> .ico. TEXT_ASSET_SUFFIXES frozenset: .css, .svg, .js, .json, .html, .htm, .txt, .xml. DEFAULT_SUFFIXES as above.

## Behavior & Invariants
decode_payload converts URL-safe base64 (hyphen to plus, underscore to slash), pads with "=" to a multiple of four, and decodes strictly; invalid payloads return None (the match stays untouched and counts as skipped). Extension resolution order: MIME_EXT on the normalized MIME (lowercased, parameters stripped); otherwise mimetypes.guess_extension(strict=False) with ".jpe" remapped to ".jpg"; otherwise magic-byte sniffing (SIGNATURES, then RIFF at bytes 0-3 with WEBP at 8-11, then an SVG check on the first 512 bytes stripped and lowercased: starts with "<svg", or starts with an XML declaration and contains "<svg"); otherwise ".bin".

Asset naming: the first 16 hex characters of the SHA-256 of the payload plus the extension. Identical payloads dedupe to one file: a manifest hit counts as a duplicate; an on-disk collision without -o also counts as a duplicate and is not rewritten; with -o it is rewritten. Asset files are written only outside dry-run through dh.atomic_write, creating the assets directory as needed.

Source iteration: explicit file inputs are honored regardless of suffix; directories are walked top-down without following symlinks, pruning hidden and excluded directories and the resolved assets directory itself, yielding sorted filenames filtered by lowercase suffix. Manifest labels are paths relative to the containing root (fallback: basename).

Per file: read errors count errors (verbose message on stderr); non-UTF-8 files count skipped; every regex match increments found before any size check; undecodable or below-min-size payloads keep the original text and count skipped. With -x and changed text: files_changed increments; dry-run prints "[dry-run] would rewrite: {path}" and stops; otherwise an optional .bak is written via atomic_write (failure warns) and the file is rewritten via atomic_write with UTF-8 bytes (failure counts an error). The per-file delta is the original byte length minus the rewritten byte length. Non-asset flag: files inside the assets folder never get .bak copies but are still rewritten.

Passes: work runs in passes until the queue empties or max_passes; text assets newly created during a pass are queued for the next pass; resolved paths already seen are never reprocessed. Concurrency: sequential when dh.MAX_WORKERS is 1 or the batch has fewer than 4 files, otherwise a ThreadPoolExecutor with MAX_WORKERS threads submits the whole pass and consumes futures as they complete (Stats is shared and updated inline; a worker exception prints "worker error: ..." to stderr and counts as an error). Exhausting max_passes with pending files prints a stderr warning.

Manifest (-M, never in dry-run, only when something was found): merges into an existing assets/manifest.json (unreadable or non-dict content starts fresh), unioning and sorting each entry's sources, then atomic-writes JSON with indent 2, sorted keys, ensure_ascii False, and a trailing newline. Reporting: print_report lists per-file deltas sorted by filename as a console-width-fitted index/name/delta table (positive delta yellow, negative green, zero dim; overlong names truncated with an ellipsis); print_summary prints passes, files scanned, base64 found, assets saved, duplicates, skipped (plus files rewritten when -x) prefixed "[dry-run] " in dry-run mode, and a red errors line when nonzero. main resolves each input with expanduser; a single directory input anchors relative --assets resolution.

## Constraints
Required stdlib: argparse, base64, binascii, collections, collections.abc, dataclasses, hashlib, json, mimetypes, os, pathlib, re, sys, typing, urllib.parse, concurrent.futures (imported lazily). Third-party exactly: dh (MAX_WORKERS int worker count; SKIP_DIRS collection of directory basenames used as the default exclusion list; atomic_write(path, data, encoding=None) doing temp-file plus rename writes, bytes by default or text with an encoding) and rich (Console for output; rich.text.Text imported lazily). Keep the single-PATTERN re.sub callback architecture, hash-based dedup, the multi-pass queue with seen-set, and thread-pool batching only for batches of at least 4. Shebang "#!/data/data/com.termux/files/usr/bin/env python"; "from __future__ import annotations"; full type hints; no network access.
"""

from __future__ import annotations
import argparse
import base64
import binascii
from collections import deque
from collections.abc import Iterator, Sequence
from dataclasses import asdict, dataclass, field
import hashlib
import json
import mimetypes
import os
from pathlib import Path
import re
import sys
from typing import Final
from urllib.parse import quote

from dh import MAX_WORKERS, SKIP_DIRS, atomic_write
from rich.console import Console


PATTERN: Final[re.Pattern[str]] = re.compile(
    r"(?<![A-Za-z0-9_+/-])"
    r"data:"
    r"(?P<mime>[A-Za-z0-9.+-]+/[A-Za-z0-9.+-]+)?"
    r"(?P<params>(?:;[A-Za-z0-9.+=_-]+)*?)"
    r";base64,"
    r"(?P<data>[A-Za-z0-9+/_-]+={0,2})",
    re.DOTALL,
)
MIME_EXT: Final[dict[str, str]] = {
    "image/jpeg": ".jpg",
    "image/svg+xml": ".svg",
    "image/x-icon": ".ico",
    "image/vnd.microsoft.icon": ".ico",
    "image/webp": ".webp",
    "image/png": ".png",
    "image/gif": ".gif",
    "text/plain": ".txt",
    "text/css": ".css",
    "text/html": ".html",
    "application/javascript": ".js",
    "application/json": ".json",
    "font/woff2": ".woff2",
    "font/woff": ".woff",
    "font/ttf": ".ttf",
    "font/otf": ".otf",
    "application/font-woff": ".woff",
    "application/font-woff2": ".woff2",
    "application/x-font-ttf": ".ttf",
    "application/x-font-woff": ".woff",
    "application/vnd.ms-fontobject": ".eot",
    "application/octet-stream": "",
}
SIGNATURES: Final[tuple[tuple[bytes, str], ...]] = (
    (b"\x89PNG\r\n\x1a\n", ".png"),
    (b"\xff\xd8\xff", ".jpg"),
    (b"GIF87a", ".gif"),
    (b"GIF89a", ".gif"),
    (b"%PDF-", ".pdf"),
    (b"wOF2", ".woff2"),
    (b"wOFF", ".woff"),
    (b"OTTO", ".otf"),
    (b"\x00\x01\x00\x00", ".ttf"),
    (b"\x00\x00\x01\x00", ".ico"),
)
TEXT_ASSET_SUFFIXES: Final[frozenset[str]] = frozenset({
    ".css",
    ".svg",
    ".js",
    ".json",
    ".html",
    ".htm",
    ".txt",
    ".xml",
})
DEFAULT_SUFFIXES: Final[tuple[str, ...]] = (".html", ".css", ".svg", ".js", ".json")


@dataclass(slots=True, frozen=True)
class Options:
    roots: tuple[Path, ...]
    assets: Path
    suffixes: frozenset[str]
    exclude: frozenset[str]
    min_size: int
    replace: bool
    backup: bool
    dry_run: bool
    manifest: bool
    verbose: bool
    overwrite: bool
    max_passes: int


@dataclass(slots=True)
class ManifestEntry:
    mime: str
    size: int
    sources: list[str] = field(default_factory=list)


@dataclass(slots=True)
class Stats:
    files_scanned: int = 0
    files_changed: int = 0
    found: int = 0
    saved: int = 0
    duplicates: int = 0
    skipped: int = 0
    errors: int = 0
    passes: int = 0
    manifest: dict[str, ManifestEntry] = field(default_factory=dict)
    per_file: list[tuple[str, int]] = field(default_factory=list)


def decode_payload(raw: str) -> bytes | None:
    cleaned = raw.replace("-", "+").replace("_", "/")
    cleaned += "=" * (-len(cleaned) % 4)
    try:
        return base64.b64decode(cleaned, validate=True)
    except (binascii.Error, ValueError):
        return None


def sniff_extension(payload: bytes) -> str | None:
    for signature, ext in SIGNATURES:
        if payload.startswith(signature):
            return ext
    if len(payload) >= 12 and payload[:4] == b"RIFF" and payload[8:12] == b"WEBP":
        return ".webp"
    head = payload[:512].lstrip().lower()
    if head.startswith(b"<svg") or (head.startswith(b"<?xml") and b"<svg" in head):
        return ".svg"
    return None


def resolve_extension(mime: str | None, payload: bytes) -> str:
    if mime:
        key = mime.lower().split(";", 1)[0].strip()
        ext = MIME_EXT.get(key)
        if ext is None:
            guessed = mimetypes.guess_extension(key, strict=False)
            if guessed:
                if guessed == ".jpe":
                    guessed = ".jpg"
                ext = guessed
        if ext:
            return ext
    return sniff_extension(payload) or ".bin"


def safe_relative_to(path: Path, start: Path) -> Path:
    try:
        return path.relative_to(start, walk_up=True)
    except TypeError:
        try:
            return path.relative_to(start)
        except ValueError:
            return path


def build_link(asset: Path, source: Path) -> str:
    relative = safe_relative_to(asset.resolve(), source.parent.resolve())
    return quote(relative.as_posix())


def should_skip_dir(name: str, exclude: frozenset[str]) -> bool:
    return name in exclude or name.startswith(".")


def iter_sources(opts: Options) -> Iterator[Path]:
    assets_resolved = opts.assets.resolve()
    for root in opts.roots:
        if root.is_file():
            # explicit file input: honour it regardless of suffix filter
            yield root
            continue
        if not root.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(root, topdown=True, followlinks=False):
            current = Path(dirpath)
            dirnames[:] = sorted(
                d
                for d in dirnames
                if not should_skip_dir(d, opts.exclude) and (current / d).resolve() != assets_resolved
            )
            for name in sorted(filenames):
                path = current / name
                if path.suffix.lower() in opts.suffixes:
                    yield path


def source_label(path: Path, opts: Options) -> str:
    for root in opts.roots:
        base = root if root.is_dir() else root.parent
        try:
            rel = path.relative_to(base)
        except ValueError:
            continue
        return rel.as_posix() if rel.parts else path.name
    return path.name


def process_file(path: Path, opts: Options, stats: Stats, *, is_asset: bool = False) -> list[Path]:

    newly_created_text_assets: list[Path] = []
    try:
        original = path.read_bytes()
    except OSError as exc:
        if opts.verbose:
            print(f"error reading {path}: {exc}", file=sys.stderr)
        stats.errors += 1
        return newly_created_text_assets
    try:
        text = original.decode("utf-8")
    except UnicodeDecodeError:
        if opts.verbose:
            print(f"skip (not utf-8): {path}", file=sys.stderr)
        stats.skipped += 1
        return newly_created_text_assets
    stats.files_scanned += 1
    label = source_label(path, opts)

    def substitute(match: re.Match[str]) -> str:

        stats.found += 1
        payload = decode_payload(match["data"])
        if payload is None or len(payload) < opts.min_size:
            stats.skipped += 1
            return match.group(0)
        ext = resolve_extension(match["mime"], payload)
        digest = hashlib.sha256(payload).hexdigest()[:16]
        name = f"{digest}{ext}"
        target = opts.assets / name
        entry = stats.manifest.get(name)
        created_this_run = False
        if entry is None:
            entry = ManifestEntry(mime=match["mime"] or "", size=len(payload))
            stats.manifest[name] = entry
            if target.exists() and not opts.overwrite:
                stats.duplicates += 1
            else:
                stats.saved += 1
                created_this_run = True
                if not opts.dry_run:
                    opts.assets.mkdir(parents=True, exist_ok=True)
                    if opts.overwrite or not target.exists():
                        atomic_write(target, payload)
        else:
            stats.duplicates += 1
        if label not in entry.sources:
            entry.sources.append(label)
        if created_this_run and ext.lower() in TEXT_ASSET_SUFFIXES:
            newly_created_text_assets.append(target)
        if not opts.replace:
            return match.group(0)
        return build_link(target, path)

    try:
        updated = PATTERN.sub(substitute, text)
    except re.error as exc:
        if opts.verbose:
            print(f"regex error in {path}: {exc}", file=sys.stderr)
        stats.errors += 1
        stats.per_file.append((path.name, 0))
        return newly_created_text_assets

    delta = 0
    if opts.replace and updated != text:
        delta = len(original) - len(updated.encode("utf-8"))
    stats.per_file.append((path.name, delta))

    if not opts.replace or updated == text:
        return newly_created_text_assets
    stats.files_changed += 1
    if opts.dry_run:
        if opts.verbose:
            print(f"[dry-run] would rewrite: {path}")
        return newly_created_text_assets
    if opts.backup and not is_asset:
        bak = path.with_name(f"{path.name}.bak")
        try:
            atomic_write(bak, original)
        except OSError as exc:
            print(f"warning: could not write backup {bak}: {exc}", file=sys.stderr)
    try:
        atomic_write(path, updated.encode("utf-8"))
        if opts.verbose:
            print(f"rewrote: {path}")
    except OSError as exc:
        print(f"error writing {path}: {exc}", file=sys.stderr)
        stats.errors += 1
    return newly_created_text_assets


def run_until_clean(opts: Options, stats: Stats) -> None:

    import concurrent.futures

    queue: deque[Path] = deque(iter_sources(opts))
    seen: set[Path] = set()
    pass_no = 0
    while queue and pass_no < opts.max_passes:
        pass_no += 1
        stats.passes = pass_no
        if opts.verbose:
            print(f"--- pass {pass_no} ({len(queue)} files) ---")
        batch = list(queue)
        queue.clear()
        new_assets: list[Path] = []
        if MAX_WORKERS == 1 or len(batch) < 4:
            for path in batch:
                resolved = path.resolve()
                if resolved in seen:
                    continue
                seen.add(resolved)
                is_asset = opts.assets in resolved.parents or resolved.parent == opts.assets
                created = process_file(path, opts, stats, is_asset=is_asset)
                new_assets.extend(created)
        else:
            with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
                futures = {}
                for path in batch:
                    resolved = path.resolve()
                    if resolved in seen:
                        continue
                    seen.add(resolved)
                    is_asset = opts.assets in resolved.parents or resolved.parent == opts.assets
                    fut = pool.submit(process_file, path, opts, stats, is_asset=is_asset)
                    futures[fut] = path
                for fut in concurrent.futures.as_completed(futures):
                    try:
                        created = fut.result()
                        new_assets.extend(created)
                    except Exception as exc:
                        print(f"worker error: {exc}", file=sys.stderr)
                        stats.errors += 1
        for asset in new_assets:
            resolved = asset.resolve()
            if resolved not in seen:
                queue.append(asset)
        if opts.verbose and not queue:
            print(f"--- clean after {pass_no} pass(es) ---")
    if queue and pass_no >= opts.max_passes:
        print(f"warning: reached max-passes={opts.max_passes}; {len(queue)} file(s) still pending", file=sys.stderr)


def write_manifest(opts: Options, stats: Stats) -> None:

    if not opts.manifest or opts.dry_run or not stats.manifest:
        return
    opts.assets.mkdir(parents=True, exist_ok=True)
    target = opts.assets / "manifest.json"
    merged: dict[str, dict[str, object]] = {}
    if target.exists():
        try:
            raw = json.loads(target.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                merged = raw
        except (json.JSONDecodeError, OSError) as exc:
            if opts.verbose:
                print(f"warning: could not read existing manifest: {exc}", file=sys.stderr)
    for name, entry in stats.manifest.items():
        current = asdict(entry)
        previous = merged.get(name)
        if isinstance(previous, dict):
            known = previous.get("sources", [])
            if isinstance(known, list):
                current["sources"] = sorted(set(known) | set(entry.sources))
        merged[name] = current
    atomic_write(target, json.dumps(merged, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    if opts.verbose:
        print(f"wrote manifest: {target}")


def print_report(console: Console, stats: Stats) -> None:
    from rich.text import Text

    entries = sorted(stats.per_file, key=lambda item: item[0])
    total = len(entries)
    if not total:
        return

    width = console.width or 80
    num_w = len(str(total))
    idx_w = len(f"[{total:>{num_w}}/{total}]")
    delta_w = max(1, max(len(str(delta)) for _, delta in entries))
    gap = 2
    fname_w = max(8, width - idx_w - delta_w - gap * 2)

    for i, (fname, delta) in enumerate(entries, 1):
        idx = f"[{i:>{num_w}}/{total}]"
        if len(fname) > fname_w:
            cut = max(1, fname_w - 1)
            shown_name = fname[:cut] + "…"
        else:
            shown_name = fname
        shown_name = shown_name.ljust(fname_w)

        if delta > 0:
            dstr = f"{delta:>{delta_w}}"
            style = "yellow"
        elif delta < 0:
            dstr = f"{delta:>{delta_w}}"
            style = "green"
        else:
            dstr = f"{0:>{delta_w}}"
            style = "dim"

        line = Text()
        line.append(idx, style="cyan")
        line.append(" " * gap)
        line.append(shown_name)
        line.append(" " * gap)
        line.append(dstr, style=style)
        console.print(line, highlight=False)


def print_summary(console: Console, opts: Options, stats: Stats) -> None:
    prefix = "[dry-run] " if opts.dry_run else ""
    lines = [
        f"{prefix}passes         : {stats.passes}",
        f"{prefix}files scanned  : {stats.files_scanned}",
        f"{prefix}base64 found   : {stats.found}",
        f"{prefix}assets saved   : {stats.saved}",
        f"{prefix}duplicates     : {stats.duplicates}",
        f"{prefix}skipped        : {stats.skipped}",
    ]
    if opts.replace:
        lines.append(f"{prefix}files rewritten: {stats.files_changed}")
    for line in lines:
        console.print(line, highlight=False, markup=False)
    if stats.errors:
        console.print(f"{prefix}errors         : {stats.errors}", style="red", highlight=False, markup=False)


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:

    parser = argparse.ArgumentParser(
        description=(
            "Recursively extract embedded base64 data-URIs from the given files/directories "
            "(default: current directory). When -x is used, newly written text assets "
            "(CSS/SVG/…) that still contain data-URIs are re-processed until none remain."
        ),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "inputs", nargs="*", type=Path, help="files and/or directories to scan (default: current directory)"
    )
    parser.add_argument(
        "-x",
        "--replace",
        action="store_true",
        help="replace data-URIs with relative links and keep extracting until clean",
    )
    parser.add_argument(
        "-a",
        "--assets",
        type=Path,
        default=Path("assets"),
        help=(
            "output folder for extracted assets "
            "(relative paths resolve against the single input dir, otherwise against cwd)"
        ),
    )
    parser.add_argument(
        "-s", "--suffixes", nargs="+", default=list(DEFAULT_SUFFIXES), help="file suffixes to scan inside directories"
    )
    parser.add_argument("-e", "--exclude", nargs="*", default=list(SKIP_DIRS), help="directory basenames to skip")
    parser.add_argument(
        "-m", "--min-size", type=int, default=0, metavar="BYTES", help="ignore decoded objects smaller than this"
    )
    parser.add_argument(
        "-b", "--backup", action="store_true", help="write .bak copies of original source files before rewriting"
    )
    parser.add_argument("-d", "--dry-run", action="store_true", help="report actions without writing anything")
    parser.add_argument("-M", "--manifest", action="store_true", help="write/update assets/manifest.json")
    parser.add_argument(
        "-o", "--overwrite", action="store_true", help="overwrite existing asset files that share the same hash name"
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="print per-file actions and pass progress")
    parser.add_argument(
        "-A", "--max-passes", type=int, default=32, metavar="N", help="safety limit on iterative extraction passes"
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    console = Console()

    raw_inputs = list(args.inputs) if args.inputs else [Path.cwd()]
    inputs: list[Path] = []
    for raw in raw_inputs:
        try:
            resolved = raw.expanduser().resolve()
        except OSError as exc:
            print(f"cannot resolve {raw}: {exc}", file=sys.stderr)
            return 2
        if not resolved.exists():
            print(f"not found: {raw}", file=sys.stderr)
            return 2
        inputs.append(resolved)

    if len(inputs) == 1 and inputs[0].is_dir():
        base = inputs[0]
    else:
        base = Path.cwd().resolve()

    assets = args.assets if args.assets.is_absolute() else (base / args.assets)
    assets = assets.resolve()

    opts = Options(
        roots=tuple(inputs),
        assets=assets,
        suffixes=frozenset(s if s.startswith(".") else f".{s}" for s in (x.lower() for x in args.suffixes)),
        exclude=frozenset(args.exclude),
        min_size=max(0, args.min_size),
        replace=args.replace,
        backup=args.backup,
        dry_run=args.dry_run,
        manifest=args.manifest,
        verbose=args.verbose,
        overwrite=args.overwrite,
        max_passes=max(1, args.max_passes),
    )

    stats = Stats()
    run_until_clean(opts, stats)
    write_manifest(opts, stats)
    print_report(console, stats)
    print_summary(console, opts, stats)
    return 1 if stats.errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
