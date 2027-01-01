#!/data/data/com.termux/files/usr/bin/env python
# File: font_preview.py

"""PROMPT: Implement a CLI that generates a filterable HTML page previewing every font file found under a folder.

## Goal
Walk a directory (default cwd) for .ttf, .otf, .woff and .woff2 files and write an HTML page (default font_preview.html) with one @font-face rule plus a sample card per font; a search box filters cards client-side by filename. With -e the fonts are embedded as base64 data URIs so the HTML is a single portable file.

## Interface
- Constants: DEFAULT_OUTPUT = Path("font_preview.html"); FONT_FORMATS maps each extension to (mime type, CSS format): .ttf to (font/ttf, truetype), .otf to (font/otf, opentype), .woff to (font/woff, woff), .woff2 to (font/woff2, woff2); SKIP_DIRS frozenset of .git, .hg, .svn, __pycache__, .venv, venv, env, node_modules, .mypy_cache, .pytest_cache, .tox, build, dist; FONT_FACE_TEMPLATE, CARD_TEMPLATE and PAGE_TEMPLATE holding the page skeleton (placeholders __FONT_FACES__ and __CARDS__; PAGE includes a sticky search input and JavaScript that hides non-matching .font-card elements); _PLACEHOLDER matches both placeholders in a single pass so inserted content is never re-substituted; EPILOG listing example invocations, rendered with RawDescriptionHelpFormatter.
- find_fonts(root: Path, output: Path) -> list[Path]: os.walk with dirnames pruned to SKIP_DIRS and sorted; collects files whose lowercase suffix is in FONT_FORMATS, excluding the output file itself (resolved-path comparison); result sorted by lowercase path string.
- font_source(path: Path, output_dir: Path, embed: bool) -> str: embed returns a "data:{mime};base64,{payload}" URI; otherwise the POSIX-style path of the font relative to output_dir, URL-quoted with "/" safe.
- build_page(fonts: list[Path], root: Path, output_dir: Path, embed: bool) -> str: family names are PreviewFont0, PreviewFont1, ...; card labels are the HTML-escaped paths relative to root; both templates are filled by the single-pass placeholder substitution.
- atomic_write_text(path: Path, text: str) -> None: creates a temp file in the target directory (dot-prefixed name, ".tmp" suffix), writes UTF-8 bytes with flush and fsync, chmods to 0644, then os.replace; on any failure the temp file is removed and the error re-raised.
- build_parser() -> argparse.ArgumentParser: description "Build an HTML page that previews every font file under a folder."; positional directory, nargs="?", type=Path, default Path(".") ("Root folder to search recursively (default: current directory)."); -o / --output, type=Path, default DEFAULT_OUTPUT ("Path of the HTML file to create (default: font_preview.html)."); -e / --embed, action store_true ("Embed fonts as base64 so the HTML is a single portable file (uses more memory and produces a larger file).").
- main() -> int: root resolved; not a directory triggers parser.error (exit 2); the output parent is created with parents; no fonts prints "No supported fonts found under {root}" and returns 0; otherwise build the page, write it atomically, print "Found {n} font(s). Created {output}", return 0.

## Behavior & Invariants
- The output file is never mistaken for a font and never overwritten unless discovery succeeded; a failed write leaves the previous page intact.

## Constraints
- ; from __future__ import annotations; stdlib only (argparse, base64, html, os, pathlib, re, tempfile, urllib.parse). Entry: main() under the __main__ guard through SystemExit.
"""

from __future__ import annotations
import argparse
from base64 import b64encode
from html import escape
import os
from pathlib import Path
import re
import tempfile
from urllib.parse import quote


DEFAULT_OUTPUT: Path = Path("font_preview.html")
FONT_FORMATS: dict[str, tuple[str, str]] = {
    ".ttf": ("font/ttf", "truetype"),
    ".otf": ("font/otf", "opentype"),
    ".woff": ("font/woff", "woff"),
    ".woff2": ("font/woff2", "woff2"),
}
SKIP_DIRS: frozenset[str] = frozenset({
    ".git",
    ".hg",
    ".svn",
    "__pycache__",
    ".venv",
    "venv",
    "env",
    "node_modules",
    ".mypy_cache",
    ".pytest_cache",
    ".tox",
    "build",
    "dist",
})

FONT_FACE_TEMPLATE: str = """@font-face {{
    font-family: '{family}';
    src: url("{src}") format("{css_format}");
    font-style: normal;
    font-weight: 400;
}}
"""

CARD_TEMPLATE: str = """
<section class="font-card">
  <div class="font-name">{label}</div>
  <div class="sample" style="font-family: '{family}', sans-serif">
    The quick brown fox jumps over the lazy dog.<br>
    0123456789 &mdash; Aa Bb Cc
  </div>
</section>"""

PAGE_TEMPLATE: str = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Font Preview</title>
<style>
__FONT_FACES__
* { box-sizing: border-box; }
body {
    margin: 0;
    padding: 24px;
    color: #222;
    background: #f5f5f5;
    font: 16px system-ui, sans-serif;
}
h1 { margin-top: 0; }
.controls {
    position: sticky;
    top: 0;
    padding: 12px 0;
    background: #f5f5f5;
}
input { width: min(100%, 360px); padding: 8px; }
.font-card {
    margin: 12px 0;
    padding: 16px;
    border: 1px solid #ddd;
    border-radius: 8px;
    background: white;
}
.font-name { margin-bottom: 12px; color: #555; overflow-wrap: anywhere; }
.sample { font-size: 32px; line-height: 1.5; overflow-wrap: anywhere; }
</style>
</head>
<body>
<h1>Font Preview</h1>
<div class="controls">
    <label for="filter">Filter fonts: </label>
    <input id="filter" type="search" placeholder="Type a filename or folder">
</div>
__CARDS__
<script>
const filter = document.getElementById('filter');
filter.addEventListener('input', () => {
    const query = filter.value.toLowerCase();
    document.querySelectorAll('.font-card').forEach(card => {
        card.hidden = !card.querySelector('.font-name').textContent
            .toLowerCase().includes(query);
    });
});
</script>
</body>
</html>
"""

# Matches both placeholders in one pass, so text inside inserted content is never re-substituted.
_PLACEHOLDER = re.compile(r"__(FONT_FACES|CARDS)__")

EPILOG: str = """\
examples:
  python font_preview.py
  python font_preview.py ~/fonts
  python font_preview.py ~/fonts -o ~/fonts/preview.html
  python font_preview.py ~/fonts --embed
"""


def find_fonts(root: Path, output: Path) -> list[Path]:
    """Walk the tree, pruning skipped folders, and return font files sorted by path."""

    skip = output.resolve()
    found: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for name in filenames:
            path = Path(dirpath, name)
            if path.suffix.lower() in FONT_FORMATS and path.resolve() != skip:
                found.append(path)
    found.sort(key=lambda p: str(p).lower())
    return found


def font_source(path: Path, output_dir: Path, embed: bool) -> str:
    """Return a data URI (embed mode) or a URL relative to the HTML file."""

    if embed:
        mime_type = FONT_FORMATS[path.suffix.lower()][0]
        encoded = b64encode(path.read_bytes()).decode("ascii")
        return f"data:{mime_type};base64,{encoded}"
    relative = Path(os.path.relpath(path, output_dir)).as_posix()
    return quote(relative, safe="/")


def build_page(fonts: list[Path], root: Path, output_dir: Path, embed: bool) -> str:

    faces: list[str] = []
    cards: list[str] = []
    for index, path in enumerate(fonts):
        family = f"PreviewFont{index}"
        css_format = FONT_FORMATS[path.suffix.lower()][1]
        label = Path(os.path.relpath(path, root)).as_posix()
        faces.append(
            FONT_FACE_TEMPLATE.format(family=family, src=font_source(path, output_dir, embed), css_format=css_format)
        )
        cards.append(CARD_TEMPLATE.format(family=family, label=escape(label)))

    parts = {"FONT_FACES": "".join(faces), "CARDS": "".join(cards)}
    return _PLACEHOLDER.sub(lambda match: parts[match.group(1)], PAGE_TEMPLATE)


def atomic_write_text(path: Path, text: str) -> None:
    """Write to a temp file in the same directory, then rename it into place."""

    data = text.encode("utf-8")
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp_name, 0o644)
        os.replace(tmp_name, path)
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Build an HTML page that previews every font file under a folder.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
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
        help="Path of the HTML file to create (default: font_preview.html).",
    )
    parser.add_argument(
        "-e",
        "--embed",
        action="store_true",
        help="Embed fonts as base64 so the HTML is a single portable file "
        "(uses more memory and produces a larger file).",
    )
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    root = args.directory.resolve()
    if not root.is_dir():
        parser.error(f"'{args.directory}' is not a directory")

    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)

    fonts = find_fonts(root, output)
    if not fonts:
        print(f"No supported fonts found under {root}")
        return 0

    page = build_page(fonts, root, output.parent, args.embed)
    atomic_write_text(output, page)
    print(f"Found {len(fonts)} font(s). Created {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
