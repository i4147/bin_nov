#!/data/data/com.termux/files/usr/bin/env python

"""
Report files with text-based extensions but binary content.
Uses rignore for directory walking and saves found files to errors.txt.
"""

import sys

try:
    import rignore
except ImportError:
    print("Error: 'rignore' library not found. Install it with: pip install rignore")
    sys.exit(1)

# Common text-based file extensions
TEXT_EXTENSIONS: set[str] = {
    # Plain text / markup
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
    # Config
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
    # Web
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
    # Scripts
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
    # Systems / compiled-source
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
    # Other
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
BINARY_SIGNATURES: list[bytes] = [
    b"\x7fELF",  # ELF executables
    b"MZ",  # Windows PE
    b"\x89PNG\r\n",  # PNG
    b"\xff\xd8\xff",  # JPEG
    b"GIF87a",
    b"GIF89a",
    b"PK\x03\x04",  # ZIP / Office / JAR
    b"\x1f\x8b",  # Gzip
    b"BZh",  # Bzip2
    b"\xfd7zXZ",  # XZ
    b"\x28\xb5\x2f\xfd",  # Zstandard
    b"%PDF",  # PDF
    b"\xd0\xcf\x11\xe0",  # OLE (old Office)
    b"\xca\xfe\xba\xbe",  # Java class / Mach-O fat
    b"\x00asm",  # WebAssembly
    b"SQLite format 3",  # SQLite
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
    import os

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
    import os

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
    main()
