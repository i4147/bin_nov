#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a CLI that converts HTML files to Markdown siblings (.md next to each source), stripping page boilerplate and parallelizing directory conversions.

## Goal
Convert .html and .htm files — a single file or recursively under a directory (default ".") — into .md files alongside them: remove script, style, comments, nav, footer, aside, iframe, noscript and form elements, convert the rest to GitHub-flavored Markdown via html-to-markdown, collapse excess blank lines, and report per-file success. Multi-file runs dispatch through a worker pool.

## Interface
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: recursive fnmatch over entry names below root returning Paths for files and directories; skips symlinks; prunes the default _RGLIB_SKIP_DIRS set (VCS, caches, venvs, node_modules, build/dist/target, IDE dirs); unreadable directories yield nothing; slashed patterns delegate to pathlib.Path.rglob.
- clean_html(html_content: str) -> str: BeautifulSoup(html, "html.parser"); decompose script, style, nav, footer, aside, iframe and noscript; remove comments; decompose form elements unless forms are being kept (see --keep-forms); return str(soup).
- convert_html_to_md(html_file: Path, options: Options | None = None) -> tuple[Path, bool]: a non-HTML suffix prints "Warning: {path} doesn't have .html/.htm extension, skipping." and returns (file, False); read UTF-8, clean, convert with the given options or the default Options(extract_headers=True, extract_links=True, extract_images=True, extract_structured_data=False, github_flavored=True); drop whitespace-only lines while keeping truly empty ones, then collapse runs of 3 or more newlines to 2; write html_file.with_suffix(".md") in UTF-8; print "✓ Converted: {name} -> {md name}"; return (md_file, True); any failure prints "✗ Error converting {name}: {e}" to stderr and returns (html_file, False).
- find_html_files(directory: Path, recursive: bool = True) -> list[Path]: rglob "*.html" plus "*.htm" when recursive, else directory.glob for both patterns; sorted result.
- process_file_wrapper(args: tuple) -> tuple[Path, bool]: unpacks (file, options) and delegates to convert_html_to_md.
- main() -> None: argparse description "Enhanced HTML to Markdown converter with better HTML5/JS/form handling", RawDescriptionHelpFormatter, epilog with example invocations; positional path, nargs="?", default "." ("HTML file or directory to process (default: current directory)"); -r / --recursive, store_true, default True; --no-recursive, store_false, dest "recursive"; --workers, type=int, default cpu_count(); --keep-forms, store_true ("Keep form elements (default: remove them)"); --github-flavored, store_true, default True. The path resolves; missing prints "Error: Path '{p}' does not exist." to stderr and exits 1; a directory with no matches prints "No HTML files found in {p}" and exits 0, otherwise prints "Found {n} HTML file(s) to process"; a single file converts directly; multiple files print "Using {workers} worker process(es)" and dispatch through a multiprocessing Pool of that size mapping process_file_wrapper over (file, options) pairs, then print a 40-character equals rule and "Conversion complete: {ok}/{total} files converted successfully".

## Behavior & Invariants
- Conversions never abort the batch; failures are reported per file and counted.
- The Markdown file replaces the extension, so "page.htm" becomes "page.md".

## Known Issues
- The source calls Pool without importing it, so multi-file runs raise NameError; the fixed module imports multiprocessing (or Pool) explicitly.
- --keep-forms is parsed but never used, so forms were always removed; the fixed behavior threads the flag through: when set, clean_html skips form removal.

## Constraints
 Third parties as used: bs4.BeautifulSoup (html.parser; decompose, extract, string search) and html_to_markdown (convert(html: str, options: Options) -> str; Options with extract_headers, extract_links, extract_images, extract_structured_data, github_flavored). multiprocessing.cpu_count imported lazily in main. Entry: main() under the __main__ guard through SystemExit.
"""

from __future__ import annotations
import argparse
from fnmatch import fnmatchcase
import os
from multiprocessing import Pool
from pathlib import Path
import re
import sys

from html_to_markdown import Options, convert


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


def clean_html(html_content: str) -> str:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html_content, "html.parser")
    for script in soup.find_all("script"):
        script.decompose()
    for style in soup.find_all("style"):
        style.decompose()
    for comment in soup.find_all(string=lambda text: isinstance(text, str) and text.strip().startswith("<!--")):
        comment.extract()
    for tag in soup.find_all(["nav", "footer", "aside", "iframe", "noscript"]):
        tag.decompose()
    for form in soup.find_all("form"):
        form.decompose()
    return str(soup)


def convert_html_to_md(html_file: Path, options: Options | None = None) -> tuple[Path, bool]:
    if html_file.suffix.lower() not in {".html", ".htm"}:
        print(f"Warning: {html_file} doesn't have .html/.htm extension, skipping.")
        return html_file, False
    try:
        html_content = html_file.read_text(encoding="utf-8")
        cleaned_html = clean_html(html_content)
        if options is None:
            options = Options(
                extract_headers=True,
                extract_links=True,
                extract_images=True,
                extract_structured_data=False,
                github_flavored=True,
            )
        markdown_content = convert(cleaned_html, options=options)
        markdown_content = "\n".join(line for line in markdown_content.split("\n") if line.strip() or line == "")

        markdown_content = re.sub(r"\n{3,}", "\n\n", markdown_content)
        md_file = html_file.with_suffix(".md")
        md_file.write_text(markdown_content, encoding="utf-8")
        print(f"✓ Converted: {html_file.name} -> {md_file.name}")
        return md_file, True
    except Exception as e:
        print(f"✗ Error converting {html_file.name}: {e}", file=sys.stderr)
        return html_file, False


def find_html_files(directory: Path, recursive: bool = True) -> list[Path]:
    if recursive:
        html_files = list(rglob(directory, "*.html")) + list(rglob(directory, "*.htm"))
    else:
        html_files = list(directory.glob("*.html")) + list(directory.glob("*.htm"))
    return sorted(html_files)


def process_file_wrapper(args: tuple) -> tuple[Path, bool]:
    html_file, options = args
    return convert_html_to_md(html_file, options)


def main() -> None:
    from multiprocessing import cpu_count

    parser = argparse.ArgumentParser(
        description="Enhanced HTML to Markdown converter with better HTML5/JS/form handling",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s
  %(prog)s -r
  %(prog)s file.html
  %(prog)s /path/to/directory
  %(prog)s --no-recursive
        """,
    )
    parser.add_argument(
        "path", nargs="?", default=".", help="HTML file or directory to process (default: current directory)"
    )
    parser.add_argument(
        "-r", "--recursive", action="store_true", default=True, help="Process directories recursively (default: True)"
    )
    parser.add_argument("--no-recursive", action="store_false", dest="recursive", help="Disable recursive processing")
    parser.add_argument(
        "--workers", type=int, default=cpu_count(), help=f"Number of worker processes (default: {cpu_count()})"
    )
    parser.add_argument("--keep-forms", action="store_true", help="Keep form elements (default: remove them)")
    parser.add_argument(
        "--github-flavored", action="store_true", default=True, help="Use GitHub-flavored Markdown (default: True)"
    )
    args = parser.parse_args()
    options = Options(
        extract_headers=True,
        extract_links=True,
        extract_images=True,
        extract_structured_data=False,
        github_flavored=args.github_flavored,
    )
    input_path = Path(args.path).resolve()
    if not input_path.exists():
        print(f"Error: Path '{input_path}' does not exist.", file=sys.stderr)
        sys.exit(1)
    if input_path.is_file():
        html_files = [input_path]
    elif input_path.is_dir():
        html_files = find_html_files(input_path, args.recursive)
        if not html_files:
            print(f"No HTML files found in {input_path}")
            sys.exit(0)
        print(f"Found {len(html_files)} HTML file(s) to process")
    else:
        print(f"Error: '{input_path}' is neither a file nor a directory.", file=sys.stderr)
        sys.exit(1)
    if len(html_files) == 1:
        convert_html_to_md(html_files[0], options)
    else:
        print(f"Using {args.workers} worker process(es)")
        process_args = [(f, options) for f in html_files]
        with Pool(processes=args.workers) as pool:
            results = pool.map(process_file_wrapper, process_args)
        successful = sum(1 for _, success in results if success)
        print(f"\n{'=' * 40}")
        print(f"Conversion complete: {successful}/{len(html_files)} files converted successfully")


if __name__ == "__main__":
    raise SystemExit(main())
