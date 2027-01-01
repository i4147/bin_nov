#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a CSS merger and minifier CLI whose join subcommand concatenates and rewrites font URLs and whose minify subcommand drives the cleancss utility.

## Interface
argparse with subparsers dest "command", required; help texts "Join CSS files and rewrite font URLs" and "Minify CSS files using 'cleancss' utility":
- join: -i/--input (nargs "+", default ["."]; input directories or CSS files); -o/--output (default "merged.css"); -f/--font-dir (default "/sdcard/_static/fonts"; local path to rewrite external fonts to); handler cmd_join.
- minify: -i/--input (default "*.css"; a single value handed to cleancss verbatim); -o/--output (default "merged.css"); -l/--level (type int, default 2); handler cmd_minify.
- main() -> None; failures exit via sys.exit.

Constants:
- GOOGLE_FONTS_RE: compiled, case-insensitive pattern matching an @import url(...) statement whose URL references fonts.googleapis, with an optional trailing semicolon; such statements are deleted.
- FONT_URL_RE: compiled, case-insensitive pattern matching url(...) wrappers (value optionally wrapped in single or double quotes) around http/https URLs ending in woff, woff2, ttf, otf, or eot.

Functions:
- get_css_files(paths: list[str]) -> list[Path]: plain .css files are taken directly; directories are searched recursively with a sorted pathlib glob for *.css; resolved paths are deduplicated preserving first-seen order; anything else prints "Skipping invalid path: <p>" to stderr.
- process_css_files(files: list[Path], font_dir: str) -> tuple[Optional[str], list[tuple[Path, str]]].
- cmd_join(args) -> None; cmd_minify(args) -> None.

## Behavior & Invariants
- Per file in process_css_files: read with errors ignored; remove Google-Fonts import statements; rewrite every remote font URL to url("<font_dir>/<basename of the URL>"); strip @charset lines, remembering only the first one (in stripped form) as the merged charset; each file's content ends up stripped of surrounding whitespace.
- cmd_join: the charset line first (plus a newline) when present; then one banner comment per file of the form /*=====<basename>=====*/ followed by that file's content; the joined text is stripped and terminated with a single newline; it is written with dh.atomic_write (UTF-8); prints "Joined <N> files -> <output>". No input files: "No CSS files found." on stderr and exit 1.
- cmd_minify runs: cleancss -O<level> removeDuplicateRules:on <input> -o <output> with check=True; FileNotFoundError prints "Error: 'cleancss' command not found. Please install it via npm." and exits 1; CalledProcessError prints "Error executing cleancss: <e>" and exits 1; success prints "Successfully minified '<input>' -> <output>".

## Constraints
- Shebang: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations.
- Stdlib: argparse, pathlib, re, subprocess, sys, typing (TYPE_CHECKING, Optional). External: dh.atomic_write, an atomic text-file writer used in cmd_join with encoding utf-8.
"""

from __future__ import annotations
import argparse
from pathlib import Path
import re
import subprocess
import sys
from typing import TYPE_CHECKING, Optional

from dh import atomic_write


GOOGLE_FONTS_RE = re.compile(r"@import\s+url\([^)]+fonts\.googleapis[^)]+\);?", re.IGNORECASE)
FONT_URL_RE = re.compile(r'url\((["\']?)(https?://[^)]+?\.(?:woff2?|ttf|otf|eot))\1\)', re.IGNORECASE)


def get_css_files(paths: list[str]) -> list[Path]:

    seen = set()
    files = []
    for path_str in paths:
        p = Path(path_str)
        if p.is_file() and p.suffix.lower() == ".css":
            resolved = p.resolve()
            if resolved not in seen:
                seen.add(resolved)
                files.append(resolved)
        elif p.is_dir():
            for f in sorted(p.glob("**/*.css")):
                resolved = f.resolve()
                if resolved not in seen:
                    seen.add(resolved)
                    files.append(resolved)
        else:
            print(f"Skipping invalid path: {p}", file=sys.stderr)
    return files


def process_css_files(files: list[Path], font_dir: str) -> tuple[Optional[str], list[tuple[Path, str]]]:
    charset = None
    processed_files = []

    def replace_font_url(match: re.Match) -> str:
        url = match.group(2)
        filename = url.split("/")[-1]
        return f'url("{font_dir}/{filename}")'

    for file_path in files:
        content = file_path.read_text(errors="ignore")
        content = GOOGLE_FONTS_RE.sub("", content)
        content = FONT_URL_RE.sub(replace_font_url, content)
        lines = content.splitlines()
        filtered_lines = []
        for line in lines:
            stripped_lower = line.strip().lower()
            if stripped_lower.startswith("@charset"):
                if charset is None:
                    charset = line.strip()
                continue
            filtered_lines.append(line)
        processed_files.append((file_path, "\n".join(filtered_lines).strip()))
    return charset, processed_files


def cmd_join(args: argparse.Namespace) -> None:

    files = get_css_files(args.input)
    if not files:
        print("No CSS files found.", file=sys.stderr)
        sys.exit(1)
    charset, processed_files = process_css_files(files, args.font_dir)
    output_lines = []
    if charset:
        output_lines.append(charset + "\n")
    for file_path, content in processed_files:
        output_lines.append(f"\n/*====={file_path.name}=====*/\n{content}\n")
    final_output = "\n".join(output_lines).strip() + "\n"
    atomic_write(Path(args.output), final_output, encoding="utf-8")
    print(f"Joined {len(files)} files -> {args.output}")


def cmd_minify(args: argparse.Namespace) -> None:

    cmd = ["cleancss", f"-O{args.level}", "removeDuplicateRules:on", args.input, "-o", args.output]
    try:
        subprocess.run(cmd, check=True)
        print(f"Successfully minified '{args.input}' -> {args.output}")
    except FileNotFoundError:
        print("Error: 'cleancss' command not found. Please install it via npm.", file=sys.stderr)
        sys.exit(1)
    except subprocess.CalledProcessError as e:
        print(f"Error executing cleancss: {e}", file=sys.stderr)
        sys.exit(1)


def main() -> None:

    parser = argparse.ArgumentParser(description="Unified CSS Merger and Minifier")
    subparsers = parser.add_subparsers(dest="command", required=True)
    parser_join = subparsers.add_parser("join", help="Join CSS files and rewrite font URLs")
    parser_join.add_argument("-i", "--input", nargs="+", default=["."], help="Input directories or CSS files")
    parser_join.add_argument("-o", "--output", default="merged.css", help="Output file path")
    parser_join.add_argument(
        "-f", "--font-dir", default="/sdcard/_static/fonts", help="Local path to rewrite external fonts to"
    )
    parser_join.set_defaults(func=cmd_join)
    parser_minify = subparsers.add_parser("minify", help="Minify CSS files using 'cleancss' utility")
    parser_minify.add_argument("-i", "--input", default="*.css", help="Input glob pattern for CSS files")
    parser_minify.add_argument("-o", "--output", default="merged.css", help="Output file path")
    parser_minify.add_argument("-l", "--level", type=int, default=2, help="Optimization level (e.g., 2 for -O2)")
    parser_minify.set_defaults(func=cmd_minify)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
