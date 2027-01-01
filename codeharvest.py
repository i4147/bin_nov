#!/data/data/com.termux/files/usr/bin/env python
# File: xcodepy.py

"""PROMPT: Implement a fenced-code-block extractor that saves every Markdown code fence or package-METADATA example block into uniquely named, atomically written snippet files.

## Goal
Two modes: markdown scans *.md files; metadata scans files named exactly METADATA (typically inside site-packages dist-info directories). Blocks go into -o (default extracted_code/, created if needed). Each saved block is the fence body stripped of surrounding whitespace plus one trailing newline, named "{stem}_block_{index}{ext}" where the stem is "extracted_{md stem}" for markdown or "pkg_{Name}_v{Version}" from the METADATA header (defaults "unknown_package" and "0.0.0"), and the extension comes from a language map (python/js/ts/bash/shell/zsh/html/css/json/c/cpp/rust/go/yaml/sql and aliases yml to .yaml; unknown languages get .txt). Stems are sanitized to word characters, hyphens, and underscores; collisions gain _1, _2 suffixes. Console: "Saved: {label} -> {file}" per block, skip and failure notices, and a final "Processing finished. Extracted {n} total code blocks into '{dir}'."; a non-directory input is a parser.error.

## Interface
- Constants: EXTENSION_MAP as described; DEFAULT_OUTPUT Path("extracted_code"); MODES {"markdown": "*.md", "metadata": "METADATA"}; FENCE_PATTERN matching an opening fence with optional language word, the body, and the closing fence across lines (DOTALL plus MULTILINE); UNSAFE_CHARS matching anything outside word characters and the hyphen; EPILOG examples block shown via RawDescriptionHelpFormatter.
- _RGLIB_SKIP_DIRS standard skip set; rglob(root, pattern="*", skip_dirs=None) scandir-based recursive matcher (no symlink following, prune skip_dirs, swallow OSError, delegate slashed patterns).
- extract_fenced_blocks(content: str) -> list[tuple[str, str]]: (lowercased language, stripped code) pairs, empty bodies dropped.
- parse_metadata_header(content: str) -> dict[str, str]: read only the leading header block (stop at the first blank line), updating Name and Version from "Key: value" lines.
- unique_path(directory: Path, stem: str, extension: str) -> Path: sanitize the stem, then append _1, _2, ... until the path is unused.
- atomic_write_text(path: Path, text: str) -> None: temp file in the target directory, write UTF-8, flush, fsync, chmod 0644, os.replace; temp removed on any failure.
- process_file(source: Path, mode: str, output_dir: Path) -> int (blocks saved); run(root: Path, mode: str, output_dir: Path) -> None; build_parser() -> argparse.ArgumentParser; main() -> None.

CLI: positional mode (choices sorted(MODES)); positional directory (nargs "?", type Path, default "."); -o/--output type Path default DEFAULT_OUTPUT.

## Behavior & Invariants
- Unreadable or non-UTF-8 sources print "Skipping {source}: {err}" and contribute nothing; sources without blocks contribute nothing silently.
- run skips any source that lives inside the output directory (never reprocesses its own output).
- Write failures print "Failed writing {name}: {err}" and continue counting the remaining blocks.

## Constraints
Stdlib argparse, fnmatch, os, pathlib, re, tempfile. No third-party modules.  and from __future__ import annotations required. Entrypoint raises SystemExit(main()).
"""

from __future__ import annotations
import argparse
from fnmatch import fnmatchcase
import os
from pathlib import Path
import re
import tempfile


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


EXTENSION_MAP: dict[str, str] = {
    "python": ".py",
    "py": ".py",
    "javascript": ".js",
    "js": ".js",
    "typescript": ".ts",
    "ts": ".ts",
    "bash": ".sh",
    "sh": ".sh",
    "shell": ".sh",
    "zsh": ".zsh",
    "html": ".html",
    "css": ".css",
    "json": ".json",
    "c": ".c",
    "cpp": ".cpp",
    "rust": ".rs",
    "rs": ".rs",
    "go": ".go",
    "yaml": ".yaml",
    "yml": ".yaml",
    "sql": ".sql",
}

DEFAULT_OUTPUT: Path = Path("extracted_code")
FENCE_PATTERN = re.compile(r"^```(\w*)\n(.*?)^```", re.DOTALL | re.MULTILINE)
UNSAFE_CHARS = re.compile(r"[^\w\-]")

MODES: dict[str, str] = {"markdown": "*.md", "metadata": "METADATA"}

EPILOG: str = """\
examples:
  python xcodepy.py markdown notes/
  python xcodepy.py markdown . -o out/
  python xcodepy.py metadata $PREFIX/lib/python3.12/site-packages
  python xcodepy.py metadata . --output snippets/
"""


def extract_fenced_blocks(content: str) -> list[tuple[str, str]]:
    """Return (language, code) pairs for every non-empty fenced block."""
    blocks: list[tuple[str, str]] = []
    for lang, body in FENCE_PATTERN.findall(content):
        code = body.strip()
        if code:
            blocks.append((lang.lower().strip(), code))
    return blocks


def parse_metadata_header(content: str) -> dict[str, str]:
    """Read Name and Version from the header block of a METADATA file."""
    fields = {"Name": "unknown_package", "Version": "0.0.0"}
    for line in content.splitlines():
        if not line.strip():
            break
        key, sep, value = line.partition(":")
        key = key.strip()
        if sep and key in fields:
            fields[key] = value.strip()
    return fields


def unique_path(directory: Path, stem: str, extension: str) -> Path:
    """Return a non-existing path, appending _1, _2, ... as needed."""
    safe_stem = UNSAFE_CHARS.sub("_", stem)
    candidate = directory / f"{safe_stem}{extension}"
    counter = 1
    while candidate.exists():
        candidate = directory / f"{safe_stem}_{counter}{extension}"
        counter += 1
    return candidate


def atomic_write_text(path: Path, text: str) -> None:
    """Write to a temp file in the same directory, then rename it into place."""

    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp_name, 0o644)
        os.replace(tmp_name, path)
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise


def process_file(source: Path, mode: str, output_dir: Path) -> int:
    """Extract blocks from one source file and return how many were saved."""
    try:
        content = source.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError) as err:
        print(f"Skipping {source}: {err}")
        return 0

    blocks = extract_fenced_blocks(content)
    if not blocks:
        return 0

    if mode == "markdown":
        stem = f"extracted_{source.stem}"
        label = source.name
    else:
        fields = parse_metadata_header(content)
        stem = f"pkg_{fields['Name']}_v{fields['Version']}"
        label = f"{fields['Name']}=={fields['Version']}"

    saved = 0
    for index, (lang, code) in enumerate(blocks, start=1):
        extension = EXTENSION_MAP.get(lang, ".txt")
        destination = unique_path(output_dir, f"{stem}_block_{index}", extension)
        try:
            atomic_write_text(destination, code + "\n")
        except OSError as err:
            print(f"Failed writing {destination.name}: {err}")
            continue
        print(f"Saved: {label} -> {destination.name}")
        saved += 1
    return saved


def run(root: Path, mode: str, output_dir: Path) -> None:
    output_dir = output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    sources = [p for p in rglob(root, MODES[mode]) if p.is_file()]
    if not sources:
        target = "Markdown files" if mode == "markdown" else "METADATA files"
        print(f"No {target} found in the specified directory tree.")
        return

    total = 0
    for source in sources:
        # Never re-process files written by a previous run.
        if output_dir in source.resolve().parents:
            continue
        total += process_file(source, mode, output_dir)

    print(f"\nProcessing finished. Extracted {total} total code blocks into '{output_dir}'.")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Extract fenced code blocks from Markdown files or package METADATA files.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "mode", choices=sorted(MODES), help="'markdown' scans *.md files; 'metadata' scans METADATA files."
    )
    parser.add_argument(
        "directory",
        nargs="?",
        type=Path,
        default=Path("."),
        help="Root folder to search recursively (default: current directory).",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help="Folder where extracted snippets are saved (default: extracted_code).",
    )
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    if not args.directory.is_dir():
        parser.error(f"'{args.directory}' is not a directory")
    run(args.directory, args.mode, args.output)


if __name__ == "__main__":
    raise SystemExit(main())
