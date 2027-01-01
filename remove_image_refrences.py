#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement remove_image_refrences.py, a Termux CLI that strips remote images from documentation files in the current directory tree.

## Goal
Rewrites .html/.htm, .md, .rst, and .txt files in place, deleting only images whose source is remote: URLs starting with http://, https://, or a protocol-relative double slash. Local and relative image references are kept. Prints "Modified: <path>" for every changed file.

## Interface
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: os.scandir-based recursive fnmatch walk; never follows symlinks; skips a fixed set of heavy dirs (VCS, __pycache__, caches, venvs, node_modules, site-packages, dist, build, target, IDE dirs); patterns containing a slash delegate to Path.rglob.
- remove_remote_html_images(text: str) -> str: removes img tags whose src attribute is remote; other img tags untouched.
- remove_remote_md_images(text: str) -> str: removes remote inline images (exclamation mark, bracketed alt text, parenthesized URL), reference-style images whose definition URL is remote, and those remote reference definitions themselves; local references and their definitions survive.
- remove_remote_rst_images(text: str) -> str: deletes RST substitution image directive lines of the form two dots, space, pipe name, pipe, space, image:: followed by an http(s) URL.
- process_file(path: Path) -> None; main() -> None (entry under the main guard via raise SystemExit(main())).

## Behavior & Invariants
- Selection by lowercased suffix: .html/.htm get the HTML pass; .md the Markdown pass; .rst and .txt get the RST pass then the Markdown pass.
- Read as UTF-8 with decode errors ignored; write back UTF-8 only when the content changed.
- Matching is case-insensitive; alt text may be empty; the URL runs to the closing quote or parenthesis.
- Empty or unchanged text is never rewritten.

## Constraints
Termux shebang; from __future__ import annotations; stdlib only (fnmatch, os, pathlib, re).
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


REMOTE_PREFIXES = "http://", "https://", "//"
IMG_TAG_RE = re.compile(r"<img\b[^>]*\bsrc\s*=\s*[\"']([^\"']+)[\"'][^>]*>", re.IGNORECASE)


def remove_remote_html_images(text: str) -> str:
    def repl(match):
        src = match.group(1)
        if src.startswith(REMOTE_PREFIXES):
            return ""
        return match.group(0)

    return IMG_TAG_RE.sub(repl, text)


MD_INLINE_IMG_RE = re.compile(r"!\[.*?\]\((.*?)\)", re.IGNORECASE)
MD_REF_IMG_RE = re.compile(r"!\[.*?\]\[(.*?)\]", re.IGNORECASE)
MD_REF_DEF_RE = re.compile(r"^\s*\[(.*?)\]:\s*(\S+)", re.MULTILINE)
RST_IMG_RE = re.compile(r"^\s*\.\. \|[^|]+\| image:: https?://[^\s]+.*$", re.MULTILINE)


def remove_remote_md_images(text: str) -> str:
    def inline_repl(match):
        url = match.group(1)
        if url.startswith(REMOTE_PREFIXES):
            return ""
        return match.group(0)

    text = MD_INLINE_IMG_RE.sub(inline_repl, text)
    remote_ids = set()
    for m in MD_REF_DEF_RE.finditer(text):
        ref_id, url = m.groups()
        if url.startswith(REMOTE_PREFIXES):
            remote_ids.add(ref_id)

    def ref_repl(match):
        ref_id = match.group(1)
        if ref_id in remote_ids:
            return ""
        return match.group(0)

    text = MD_REF_IMG_RE.sub(ref_repl, text)

    def def_repl(match):
        ref_id, _url = match.groups()
        if ref_id in remote_ids:
            return ""
        return match.group(0)

    return MD_REF_DEF_RE.sub(def_repl, text)


def remove_remote_rst_images(text: str) -> str:
    return RST_IMG_RE.sub("", text)


def process_file(path: Path) -> None:
    path = Path(path)
    original = path.read_text(encoding="utf-8", errors="ignore")
    modified = original
    if path.suffix.lower() in {".html", ".htm"}:
        modified = remove_remote_html_images(original)
    elif path.suffix.lower() == ".md":
        modified = remove_remote_md_images(original)
    elif path.suffix.lower() in {".rst", ".txt"}:
        modified = remove_remote_rst_images(original)
        modified = remove_remote_md_images(modified)
    if modified != original:
        path.write_text(modified, encoding="utf-8")
        print(f"Modified: {path}")


def main() -> None:
    extensions = {".html", ".htm", ".md", ".rst", ".txt"}
    for file in rglob(Path(), "*"):
        if file.is_file() and file.suffix.lower() in extensions:
            process_file(file)


if __name__ == "__main__":
    raise SystemExit(main())
