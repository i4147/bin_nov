#!/data/data/com.termux/files/usr/bin/env python
from __future__ import annotations
import argparse
from fnmatch import fnmatchcase
import os
from pathlib import Path
import re
import sys
from typing import Final

from loguru import logger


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


logger.remove()
logger.add(sys.stderr, level="INFO", format="{message}")
try:
    from googletrans import Translator

    HAS_GOOGLETRANS = True
except ImportError:
    HAS_GOOGLETRANS = False
try:
    from deep_translator import GoogleTranslator

    HAS_DEEP_TRANSLATOR = True
except ImportError:
    HAS_DEEP_TRANSLATOR = False
if not (HAS_GOOGLETRANS or HAS_DEEP_TRANSLATOR):
    logger.error("Please install either googletrans (4.0.0rc1) or deep-translator.")
    sys.exit(1)
SKIP_DIRS: Final[frozenset[str]] = frozenset({
    "lazy",
    ".git",
    "__pycache__",
    ".mypy_cache",
    ".ruff_cache",
    ".pytest_cache",
})
CHINESE_PATTERN: Final[re.Pattern] = re.compile(
    r"[\u4e00-\u9fff\u3400-\u4dbf\u20000-\u2a6df\u2a700-\u2b73f\u2b740-\u2b81f\u2b820-\u2ceaf\uf900-\ufaff]"
)


def is_chinese_text(text: str, threshold: float = 0.3) -> bool:
    clean_text = "".join(text.split())
    if not clean_text:
        return False
    chinese_chars = len(CHINESE_PATTERN.findall(clean_text))
    return chinese_chars / len(clean_text) >= threshold


def is_non_english(text: str) -> bool:
    if not text.strip():
        return False
    return is_chinese_text(text)


class UniversalTranslator:
    def __init__(self):
        if HAS_DEEP_TRANSLATOR:
            self.translator = GoogleTranslator(source="auto", target="en")
            self.mode = "deep"
        else:
            self.translator = Translator()
            self.mode = "google"

    def translate(self, text: str) -> str:
        if not text.strip():
            return text
        try:
            if self.mode == "deep":
                return self.translator.translate(text)
            else:
                return self.translator.translate(text, dest="en").text
        except Exception as e:
            logger.warning("Translation error: {}", e)
            return text


def process_file(path: Path, batch_size: int = 10) -> None:
    print("Processing: %s", path)
    try:
        source = path.read_text(encoding="utf-8", errors="ignore")
        lines = source.splitlines(keepends=True)
        target_indices = [i for i, line in enumerate(lines) if is_non_english(line)]
        if not target_indices:
            print("  No non-English (Chinese) lines found, skipping.")
            return
        translator = UniversalTranslator()
        translated_count = 0
        for i, idx in enumerate(target_indices):
            line = lines[idx]
            leading_ws = line[: len(line) - len(line.lstrip())]
            trailing_ws = line[len(line.rstrip()) :]
            stripped_line = line.strip()
            translated = translator.translate(stripped_line)
            lines[idx] = f"{leading_ws}{translated}{trailing_ws}"
            translated_count += 1
            if (i + 1) % batch_size == 0:
                print("  Progress: %d/%d lines translated", i + 1, len(target_indices))
        path.write_text("".join(lines), encoding="utf-8", errors="ignore")
        print("  ✓ Completed: %d lines translated", translated_count)
    except Exception as e:
        logger.error("  ✗ Error processing {}: {}", path, e)


def worker(args: tuple[Path, int]) -> None:
    process_file(*args)


def main() -> None:
    import multiprocessing as mp

    parser = argparse.ArgumentParser(description="Translate non-English (Chinese) lines in-place.")
    parser.add_argument("files", nargs="+", help="Files or directories to process")
    parser.add_argument(
        "--extensions",
        nargs="+",
        default=[".txt", ".md", ".py", ".js", ".html", ".css", ".json", ".xml", ".csv"],
        help="File extensions to process",
    )
    parser.add_argument(
        "--workers", type=int, default=mp.cpu_count(), help=f"Number of parallel workers (default: {mp.cpu_count()})"
    )
    parser.add_argument("--batch-size", type=int, default=10, help="Batch size for progress logging")
    parser.add_argument("--exclude", nargs="+", default=[], help="Paths to exclude")
    args = parser.parse_args()
    exclude_paths = {Path(p).resolve() for p in args.exclude}
    files_to_process: list[Path] = []
    for entry in args.files:
        path = Path(entry)
        if path.is_file():
            if path.resolve() not in exclude_paths:
                files_to_process.append(path)
        elif path.is_dir():
            for ext in args.extensions:
                for path in rglob(path, f"*{ext}"):
                    if (
                        path.is_file()
                        and path.resolve() not in exclude_paths
                        and (not any(part.startswith(".") for part in path.parts))
                    ):
                        files_to_process.append(path)
    if not files_to_process:
        print("No files to process.")
        return
    print("Found %d files. Using %d workers...", len(files_to_process), args.workers)
    tasks = [(fp, args.batch_size) for fp in files_to_process]
    if args.workers == 1:
        for t in tasks:
            worker(t)
    else:
        with mp.Pool(processes=args.workers) as pool:
            pool.map(worker, tasks)
    print("\n✓ All translations completed!")


if __name__ == "__main__":
    raise SystemExit(main())
