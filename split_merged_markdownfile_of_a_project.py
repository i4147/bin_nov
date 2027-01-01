#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a splitter that reconstructs a folder tree plus files from a merged Markdown project document made of path headings with fenced bodies and an optional ASCII tree block.

## Interface
- Patterns: HEADING_RE matches 2 to 6 leading hash characters, the heading text, and optional trailing hashes; FENCE_RE matches a line starting (after optional spaces) with three backticks; TREE_RE matches tree lines of zero or more four-character connector units (vertical bar plus space, or spaces) followed by a corner connector, two dashes, and the entry name, anchored at line end; PATH_RE matches one or more slash-separated segments of word characters, dots or hyphens (the class also admits a literal backslash) with an optional trailing slash, anchored at both ends. PLACEHOLDERS = {"...", and the single-character ellipsis}.
- clean_path(text) -> str or None: strip, strip backticks and backslashes from the edges, strip again; reject unless PATH_RE matches and the text contains a dot or a slash; trailing slashes removed.
- is_safe(rel) -> bool: non-empty, not absolute (PurePosixPath), no ".." part, not ".".
- parse_document(text) -> (files dict path to body lines, tree lines list): a heading sets the pending path (None when the heading is not a path); a fence collects body lines until the next fence line; with a pending path the body is stored under it, otherwise, when any body line matches TREE_RE, the body is appended to the tree lines; pending resets after each fence; content outside headings and fences is ignored.
- parse_tree(lines) -> dict path to is_dir: depth = connector units // 4; name = text before any "#" comment, stripped; empty names skipped; a trailing slash marks directories; node paths are joined from a parent stack; repeated entries OR their is_dir flag.
- build(out, files, tree_entries, dry_run) -> None: directory set = tree directories plus every ancestor of every path; file set = tree files plus content sections, minus directories that have no content section; sorted directories print "[dir ] {target}" and are created with parents unless dry-run; a path that is both a tree directory and a file section prints "[warn] {d} is both a folder and a file section; skipping file" to stderr and the file is skipped; sorted files: with content -> "[file] {target} ({n} lines)" and write the joined lines plus one trailing newline (parents created); without content -> "[file] {target} (empty)" and touch when absent. Dry-run prints everything, writes nothing.
- main() -> None: positional input ("merged Markdown file"); -o/--out default "." ("output directory (default: current directory)"); -d/--dry-run ("show what would be created without writing"); -s/--skip-placeholders ("create empty files for sections whose content is only '...'").

## Behavior & Invariants
- Input read utf-8; a missing input file fails naturally with FileNotFoundError.
- Unsafe paths skipped with "[skip] unsafe path ignored: {path}" on stderr; tree entries filtered the same way.
- With -s, sections whose stripped content is a placeholder (or empty) become empty files; without -s the placeholder text is written literally.
- No file sections and no tree entries -> "Nothing found: no file sections and no tree block." to stderr, exit 1. End: "Done." plus " (dry run, nothing written)" in dry-run.

## Known Issues
- TREE_RE and PATH_RE ended with an escaped dollar sign (requiring a literal dollar character at the end of the line), so ordinary paths and tree lines never matched and the tool always exited 1. The corrected patterns must anchor at end of line so normal headings and tree connectors match.

## Constraints
Stdlib: argparse, pathlib (Path, PurePosixPath), re, sys, typing.Any. No third-party modules. Shebang + from __future__ import annotations.
"""

from __future__ import annotations
import argparse
from pathlib import Path, PurePosixPath
import re
import sys
from typing import Any


HEADING_RE = re.compile(r"^#{2,6}\s+(.+?)\s*#*\s*$")
FENCE_RE = re.compile(r"^\s*```")
TREE_RE = re.compile(r"^((?:[│ ]{4})*)[├└]──\s+(.+?)\s*\$")
PATH_RE = re.compile(r"^[\w.\\-]+(?:/[\w.\\-]+)*/?\$")
PLACEHOLDERS: set[str] = {"...", "…"}


def clean_path(text: str) -> str | None:
    """Return a file path from a heading, or None if the heading is not a path."""
    candidate = text.strip().strip(r"\`").strip()
    if not PATH_RE.match(candidate):
        return None
    if "." not in candidate and "/" not in candidate:
        return None
    return candidate.rstrip("/")


def is_safe(rel: str) -> bool:
    """Reject absolute paths and any path that escapes the output directory."""

    p = PurePosixPath(rel)
    return bool(rel) and not p.is_absolute() and ".." not in p.parts and rel != "."


def parse_document(text: str):
    """Return ({path: [lines]}, [tree lines])."""
    lines = text.splitlines()
    files, tree_lines = {}, []
    pending = None
    i = 0
    while i < len(lines):
        line = lines[i]

        heading = HEADING_RE.match(line)
        if heading:
            pending = clean_path(heading.group(1))
            i += 1
            continue

        if FENCE_RE.match(line):
            j = i + 1
            body = []
            while j < len(lines) and not FENCE_RE.match(lines[j]):
                body.append(lines[j])
                j += 1
            if pending:
                files[pending] = body
            elif any(TREE_RE.match(l) for l in body):
                tree_lines.extend(body)
            pending = None
            i = j + 1
            continue

        i += 1
    return files, tree_lines


def parse_tree(lines: list[Any]):
    """Return {path: is_dir} for every entry in the tree block."""
    entries = {}
    stack = []  # stack[depth] = full relative path of the node at that depth
    for raw in lines:
        m = TREE_RE.match(raw)
        if not m:
            continue
        depth = len(m.group(1)) // 4
        name = m.group(2).split("#")[0].strip()
        if not name:
            continue
        is_dir = name.endswith("/")
        rel = name.rstrip("/")
        parent = stack[depth - 1] if 0 < depth <= len(stack) else ""
        node = f"{parent}/{rel}" if parent else rel
        stack = stack[:depth] + [node]
        entries[node] = entries.get(node, False) or is_dir
    return entries


def build(out: Path, files: dict, tree_entries: dict, dry_run: bool) -> None:

    dirs = {p for p, is_dir in tree_entries.items() if is_dir}
    file_paths = {p for p, is_dir in tree_entries.items() if not is_dir}
    file_paths |= set(files)

    # Every ancestor of a path is a directory.
    for p in list(dirs | file_paths):
        for parent in PurePosixPath(p).parents:
            if str(parent) != ".":
                dirs.add(str(parent))

    # A tree entry that has children is a directory, not an empty file.
    file_paths = {p for p in file_paths if p not in dirs or p in files}

    for d in sorted(dirs):
        if p_conflict := (d in files):
            print(f"[warn] {d} is both a folder and a file section; skipping file", file=sys.stderr)
            continue
        target = out / d
        print(f"[dir ] {target}")
        if not dry_run:
            target.mkdir(parents=True, exist_ok=True)

    for f in sorted(file_paths):
        target = out / f
        if f in files:
            content = "\n".join(files[f]) + "\n" if files[f] else ""
            print(f"[file] {target} ({len(files[f])} lines)")
            if not dry_run:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content, encoding="utf-8")
        else:
            print(f"[file] {target} (empty)")
            if not dry_run:
                target.parent.mkdir(parents=True, exist_ok=True)
                if not target.exists():
                    target.touch()


def main() -> None:

    ap = argparse.ArgumentParser(description="Split a merged project document into files and folders.")
    ap.add_argument("input", help="merged Markdown file")
    ap.add_argument("-o", "--out", default=".", help="output directory (default: current directory)")
    ap.add_argument("-d", "--dry-run", action="store_true", help="show what would be created without writing")
    ap.add_argument(
        "-s",
        "--skip-placeholders",
        action="store_true",
        help="create empty files for sections whose content is only '...'",
    )
    args = ap.parse_args()

    text = Path(args.input).read_text(encoding="utf-8")
    raw_files, tree_lines = parse_document(text)
    tree_entries = parse_tree(tree_lines)

    files = {}
    for path, body in raw_files.items():
        if not is_safe(path):
            print(f"[skip] unsafe path ignored: {path}", file=sys.stderr)
            continue
        content = "\n".join(body) + "\n" if body else ""
        if args.skip_placeholders and content.strip() in PLACEHOLDERS | {""}:
            content = ""
        files[path] = content.splitlines() if content else []

    tree_entries = {p: d for p, d in tree_entries.items() if is_safe(p)}

    if not files and not tree_entries:
        print("Nothing found: no file sections and no tree block.", file=sys.stderr)
        sys.exit(1)

    out = Path(args.out)
    build(out, files, tree_entries, args.dry_run)
    print("Done." + (" (dry run, nothing written)" if args.dry_run else ""))


if __name__ == "__main__":
    raise SystemExit(main())
