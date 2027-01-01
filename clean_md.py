#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement clean_md.py, a Termux CLI tool that strips marketing badges and images from Markdown files below the current directory using a pool of 8 worker processes.

## Goal
Remove Markdown image syntax and HTML badge blocks (image-containing paragraphs, image-containing anchors, and standalone img tags) from every .md and .markdown file in the current tree, rewriting only files that changed, and print one status line per file. No arguments.

## Interface
- rglob(root, pattern="*", skip_dirs=None): recursive fnmatch matcher built on os.scandir; returns a list of Path; never follows or returns symlinks; silently ignores unreadable directories (OSError); does not descend into names in the skip-dir set (default _RGLIB_SKIP_DIRS: .git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle); entries inside skipped dirs still match if their name fits the pattern; patterns containing a slash delegate to pathlib root.rglob(pattern).
- MD_IMAGE_PATTERN: matches Markdown image syntax, an exclamation mark followed by bracketed alt text and a parenthesized URL.
- HTML_BADGE_BLOCK_PATTERN: IGNORECASE alternation matching a paragraph tag whose body contains an img tag, an anchor tag whose body contains an img tag, or a standalone img tag (with or without a self-closing slash), each matched with non-greedy spans across newlines.
- clean_file(path: Path): returns one of "Updated: {path}", "Skipped (No changes): {path}", or "Error processing {path}: {e}".
- main(). Entry: raise SystemExit(main()) under the main guard.

## Behavior and Invariants
clean_file reads the file as utf-8 with errors ignored, applies MD_IMAGE_PATTERN then HTML_BADGE_BLOCK_PATTERN substitutions with empty replacements, writes back as utf-8 only when the text changed, and never raises (all exceptions become the Error status string). main: target directory is the current one; collect rglob matches for "*.md" plus "*.markdown"; with no files print "No markdown files discovered in the current path subtree." and return. Otherwise print "Discovered {n} files. Spawning 8 worker processes...", run a multiprocessing Pool of 8 with one apply_async(clean_file) per file, and print each result via res.get() in submission order.

## Constraints
; from __future__ import annotations. Stdlib only: fnmatch (fnmatchcase), os, pathlib, re, multiprocessing (imported inside main is acceptable if behavior is identical).
"""

from __future__ import annotations
from fnmatch import fnmatchcase
import os
from pathlib import Path
import re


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


MD_IMAGE_PATTERN = re.compile(r"!\[.*?\]\(.*?\)")
HTML_BADGE_BLOCK_PATTERN = re.compile(
    r"<p\b[^>]*>[\s\S]*?<img\b[\s\S]*?</p>|" r"<a\b[^>]*>\s*<img\b[\s\S]*?</a>|" r"<img\b[^>]*\/?>", re.IGNORECASE
)


def clean_file(path: Path):
    try:
        content = path.read_text(encoding="utf-8", errors="ignore")
        cleaned_content = MD_IMAGE_PATTERN.sub("", content)
        cleaned_content = HTML_BADGE_BLOCK_PATTERN.sub("", cleaned_content)
        if content != cleaned_content:
            path.write_text(cleaned_content, encoding="utf-8")
            return f"Updated: {path}"
        return f"Skipped (No changes): {path}"
    except Exception as e:
        return f"Error processing {path}: {e}"


def main():
    import multiprocessing as mp

    target_dir = Path(".")
    md_files = list(rglob(target_dir, "*.md")) + list(rglob(target_dir, "*.markdown"))
    if not md_files:
        print("No markdown files discovered in the current path subtree.")
        return
    print(f"Discovered {len(md_files)} files. Spawning 8 worker processes...")
    with mp.Pool(processes=8) as pool:
        results = []
        for path in md_files:
            async_res = pool.apply_async(clean_file, args=(path,))
            results.append(async_res)
        for res in results:
            print(res.get())


if __name__ == "__main__":
    raise SystemExit(main())
