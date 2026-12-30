#!/data/data/com.termux/files/usr/bin/env python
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
