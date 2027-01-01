#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a scanner that flags files whose extension promises text but whose content is binary.

## Goal
Walk the current directory honoring ignore rules (via the rignore package), inspect every file whose name suggests a text format, and report those whose bytes look binary. Results go to errors.txt and stdout. No CLI arguments.

## Interface
Constants:
- TEXT_EXTENSIONS: a comprehensive set of text suffixes covering plain text and markup (.txt, .md, .rst, .log, .csv, .tsv, .tex), config (.ini, .cfg, .conf, .toml, .yaml, .yml, .json, .xml, .env), web (.html, .css, .scss, .svg, .vue, .svelte), scripts (.py, .rb, .pl, .php, .lua, .sh, .js, .ts, .sql), systems and compiled sources (.c, .h, .cpp, .cs, .java, .kt, .scala, .go, .rs, .swift, .asm), plus whole dotfile names .gitignore, .gitattributes, .dockerignore, .editorconfig, .makefile and build suffixes .mk, .cmake, .gradle, .pom.
- BINARY_SIGNATURES: magic prefixes tested with startswith: ELF, MZ, PNG, JPEG (bytes ff d8 ff), GIF87a, GIF89a, ZIP (PK plus 03 04), gzip, bzip2, xz, zstandard, PDF, OLE, Java class and Mach-O fat (ca fe ba be), WebAssembly, "SQLite format 3".
- SAMPLE_SIZE: 8192 bytes inspected.

Functions:
- is_binary_file(path: str) -> bool: read up to SAMPLE_SIZE bytes; unreadable (OSError/IOError) counts as binary; an empty file counts as text; a signature prefix or any NUL byte means binary; otherwise compute the share of bytes outside the text whitelist (control bytes 7 through 13 and 27, plus every byte from 0x20 through 0xFF): a share above 0.30 means binary.
- has_text_extension(path: str) -> bool: basename lowercased; a pure dotfile name (starts with a dot and contains exactly one dot) is matched whole against TEXT_EXTENSIONS; otherwise the splitext suffix is matched.
- walk_files(root: str = "."): yield whatever rignore's walk API produces; call rignore.walk(root) and on TypeError rignore.walk([root]); if rignore lacks walk, try the attributes walk_files, iter_files, FileWalker with the same list fallback; when nothing works raise RuntimeError listing the module's attributes.
- main() -> None: root is "."; accept both 3-tuple yields (dirpath, dirnames, filenames) and bare path yields (with an isfile check); count scanned files; a match requires has_text_extension AND is_binary_file.

## Behavior & Invariants
- Import failure: print "Error: 'rignore' library not found. Install it with: pip install rignore" and exit 1.
- errors.txt (cwd) always written, even with zero matches: header comment line "# Files with text-based extension but binary content", "# Scanned: {n} files", "# Found:   {m} mismatches", a blank line, then one match path per line.
- Stdout: "Scanned {n} files; found {m} text/binary mismatches.", "Results written to errors.txt", then each match indented two spaces. Exit 0.

## Spec Gaps
The full member list of TEXT_EXTENSIONS is large; any comprehensive set covering the categories above is acceptable, provided the whole dotfile names listed are matched as complete names.

## Constraints
 (no future import). Stdlib: os, sys. Third-party: rignore (pip install rignore), used only for directory walking with ignore-rule support.
"""

import os
import sys


try:
    import rignore
except ImportError:
    print("Error: 'rignore' library not found. Install it with: pip install rignore")
    sys.exit(1)

# Common text-based file extensions
# Plain text / markup
# Config
# Web
# Scripts
# Systems / compiled-source
# Other
TEXT_EXTENSIONS: set[str] = {
    ".txt",
    ".text",
    ".md",
    ".markdown",
    ".rst",
    ".log",
    ".csv",
    ".tsv",
    ".org",
    ".adoc",
    ".asciidoc",
    ".tex",
    ".ini",
    ".cfg",
    ".conf",
    ".config",
    ".toml",
    ".yaml",
    ".yml",
    ".json",
    ".jsonl",
    ".xml",
    ".properties",
    ".env",
    ".html",
    ".htm",
    ".xhtml",
    ".css",
    ".scss",
    ".sass",
    ".less",
    ".svg",
    ".vue",
    ".svelte",
    ".py",
    ".pyi",
    ".pyx",
    ".rb",
    ".pl",
    ".pm",
    ".php",
    ".lua",
    ".sh",
    ".bash",
    ".zsh",
    ".fish",
    ".bat",
    ".cmd",
    ".ps1",
    ".js",
    ".mjs",
    ".cjs",
    ".ts",
    ".tsx",
    ".jsx",
    ".sql",
    ".r",
    ".jl",
    ".tcl",
    ".awk",
    ".sed",
    ".c",
    ".h",
    ".cpp",
    ".hpp",
    ".cc",
    ".hh",
    ".cxx",
    ".hxx",
    ".cs",
    ".java",
    ".kt",
    ".kts",
    ".scala",
    ".go",
    ".rs",
    ".swift",
    ".m",
    ".mm",
    ".f",
    ".f90",
    ".f95",
    ".asm",
    ".s",
    ".gitignore",
    ".gitattributes",
    ".dockerignore",
    ".editorconfig",
    ".makefile",
    ".mk",
    ".cmake",
    ".gradle",
    ".pom",
}

# Bytes that are a strong indicator of binary content
# ELF executables
# Windows PE
# PNG
# JPEG
# ZIP / Office / JAR
# Gzip
# Bzip2
# XZ
# Zstandard
# PDF
# OLE (old Office)
# Java class / Mach-O fat
# WebAssembly
# SQLite
BINARY_SIGNATURES: list[bytes] = [
    b"\x7fELF",
    b"MZ",
    b"\x89PNG\r\n",
    b"\xff\xd8\xff",
    b"GIF87a",
    b"GIF89a",
    b"PK\x03\x04",
    b"\x1f\x8b",
    b"BZh",
    b"\xfd7zXZ",
    b"\x28\xb5\x2f\xfd",
    b"%PDF",
    b"\xd0\xcf\x11\xe0",
    b"\xca\xfe\xba\xbe",
    b"\x00asm",
    b"SQLite format 3",
]

SAMPLE_SIZE: int = 8192  # bytes to inspect


def is_binary_file(path: str) -> bool:
    """Return True if the file looks binary, False if it looks text."""
    try:
        with open(path, "rb") as f:
            chunk = f.read(SAMPLE_SIZE)
    except (OSError, IOError):
        # Unreadable files are treated as errors
        return True

    if not chunk:
        # Empty file — treat as text, not binary
        return False

    # Known binary magic bytes
    for sig in BINARY_SIGNATURES:
        if chunk.startswith(sig):
            return True

    # Null byte is a very strong binary signal
    if b"\x00" in chunk:
        return True

    # Heuristic: proportion of non-text bytes
    text_chars = bytearray({7, 8, 9, 10, 11, 12, 13, 27} | set(range(0x20, 0x100)))
    nontext = chunk.translate(None, text_chars)
    if len(nontext) / len(chunk) > 0.30:
        return True

    return False


def has_text_extension(path: str) -> bool:
    """Check if the filename ends with a known text extension."""

    name = os.path.basename(path).lower()
    # Handle dotfiles like '.gitignore'
    if name.startswith(".") and name.count(".") == 1:
        return name in TEXT_EXTENSIONS
    ext = os.path.splitext(name)[1]
    return ext in TEXT_EXTENSIONS


def walk_files(root: str = "."):
    """Walk files under root using rignore."""
    # rignore.walk accepts paths and yields (root, dirs, files)
    if hasattr(rignore, "walk"):
        try:
            yield from rignore.walk(root)
        except TypeError:
            # Some versions require a list of paths
            yield from rignore.walk([root])
    else:
        # Fallback: try common alternatives
        for name in ("walk_files", "iter_files", "FileWalker"):
            if hasattr(rignore, name):
                obj = getattr(rignore, name)
                try:
                    yield from obj(root)
                except TypeError:
                    yield from obj([root])
                return
        raise RuntimeError("rignore does not expose a walk API. Available attributes: " + ", ".join(dir(rignore)))


def main() -> None:

    root = "."
    matches = []
    scanned = 0

    for entry in walk_files(root):
        # rignore.walk may yield 3-tuples (dirpath, dirnames, filenames)
        if isinstance(entry, tuple) and len(entry) == 3:
            dirpath, _dirnames, filenames = entry
            for fname in filenames:
                fpath = os.path.join(dirpath, fname)
                scanned += 1
                if not has_text_extension(fpath):
                    continue
                if is_binary_file(fpath):
                    matches.append(fpath)
        else:
            # rignore may yield full paths
            fpath = str(entry)
            if not os.path.isfile(fpath):
                continue
            scanned += 1
            if not has_text_extension(fpath):
                continue
            if is_binary_file(fpath):
                matches.append(fpath)

    # Save results
    out_path = "errors.txt"
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(f"# Files with text-based extension but binary content\n")
        f.write(f"# Scanned: {scanned} files\n")
        f.write(f"# Found:   {len(matches)} mismatches\n\n")
        for p in matches:
            f.write(p + "\n")

    print(f"Scanned {scanned} files; found {len(matches)} text/binary mismatches.")
    print(f"Results written to {out_path}")
    for p in matches:
        print(f"  {p}")


if __name__ == "__main__":
    raise SystemExit(main())
