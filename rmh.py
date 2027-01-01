#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI that strips single-line and block comments from C/C++ source files in parallel, preserving string literals and blank-line structure, with a dry-run preview, worker-pool processing, a summary report, and optional .bak cleanup.

## Goal
Removes // line comments and slash-star block comments from files with extensions .h .hpp .c .cpp .cc .cxx .hxx under given targets (files or directories, default current directory), rewriting each file in place. Intended for Termux/Android where the multiprocessing pool and tqdm progress bar work fine. Reports per-file and aggregate savings.

## Interface
Functions and classes (module-level):
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: scandir-based recursive matcher (no symlink following, prune-set of VCS/cache/venv/build dirs, fnmatchcase, slash-containing patterns delegate to Path.rglob).
- find_source_files(root_dir: Path) -> list[Path]: if root is a file, accept it only when its suffix is one of the seven C/C++ extensions; otherwise collect rglob matches for each extension pattern; result sorted.
- collect_source_files(targets: list[str]) -> list[Path]: resolves each target, logs "Path not found: X" (warning) and skips missing ones, unions the found files in a set, returns them sorted.
- process_files_parallel(paths: list[Path], num_workers: int | None = None) -> list[ProcessResult]: workers default to cpu_count when None; multiprocessing Pool running CommentRemover.process_file over paths via imap_unordered, wrapped in a tqdm progress bar (total, desc "Processing files", unit "file"); returns the result list.
- _format_bytes(bytes_val: int) -> str: human-readable with units B KB MB GB (then TB), two decimal places.
- print_summary(results: list[ProcessResult], targets: list[Path]) -> None: two 40-character equals-separator blocks; "Processing Summary:" (files processed, successful, failed, total comments removed, total lines removed) and "Disk Space Summary:" (space freed, final file size, backup files size, total space used via _format_bytes); then "Successful files:" listing per file "NAME: N comments, M lines removed, freed X", and a warning-level log block "Failed files:" with per-file error strings.
- main(targets: list[str] | None = None, num_workers: int | None = None, keep_backups: bool = True, dry_run: bool = False) -> int: see behavior.

Class ProcessResult dataclass fields: path (resolved Path), success, original_lines, final_lines, comments_removed, original_size, final_size, backup_size, error (str | None, default None); properties space_freed = max(0, original_size minus final_size) and total_space_used = final_size plus backup_size.

Class CommentRemover: __init__ compiles three regexes: a string-literal pattern matching double- or single-quoted literals whose contents may include backslash-escaped characters (must compile cleanly; see Known Issues), a single-line comment pattern (two slashes through end of line), and a block-comment pattern (slash-star to star-slash, DOTALL). remove_comments(text: str) -> tuple[str, int]: replaces every string literal with unique placeholders of the form __STRING_PLACEHOLDER_N__, counts and removes single-line and block comments from the protected text, right-strips each line, collapses runs of blank lines to a single blank line (first of each run kept), restores the strings, returns (text, comment count). Strings are never modified and comment markers inside strings are ignored. process_file(path: Path) -> ProcessResult: resolves the path, reads UTF-8, records original line/byte counts, cleans, writes a copy of the original to a sibling .bak file and then writes the cleaned text in place; UnicodeDecodeError yields a failed result with error "Encoding error: EXC"; any other exception yields "Processing error: EXC"; all-zero counters on failure.

CLI (built in the __main__ guard): description "Remove comments from C/C++ files recursively" with an epilog examples block (RawDescriptionHelpFormatter). Positional targets (nargs="*", default current directory). Flags: -w/--workers (int, default CPU count); --no-backup (store_true, removes the .bak files after processing); --dry-run (store_true). Exit code: 1 when any file failed, else 0; also 1 when a target path does not exist (error logged).

## Behavior & Invariants
- main prints "Scanning for C/C++ files..." and "Targets: joined list", then "Found N source files" and "File types: .h, .hpp, .c, .cpp, .cc, .cxx, .hxx"; an empty result logs "No C/C++ source files found." and returns 0.
- Dry-run never writes: it previews the first five files ("  NAME: N comments, would free X"), logs a per-file error on failure, and when more files exist prints "... and N more files" plus "Preview: Would free approximately X (for 5 processed files)"; returns 0.
- Parallel run prints "Using W workers for parallel processing", processes all files, prints the summary, and with --no-backup prints "Removing backup files...", deletes each successful result's .bak, and prints "Removed N backup files".
- Failure of any file yields exit code 1; KeyboardInterrupt is not specially handled.
- Line counts are computed by splitting on newline; sizes by UTF-8 encoding length.

## Constraints
Stdlib: dataclasses, fnmatch, os, pathlib, re, sys, argparse, multiprocessing; loguru and tqdm imported lazily inside functions (logger for warnings/errors, tqdm only in the parallel runner). from __future__ import annotations required. Third-party: loguru, tqdm (pinned). Shebang: #!/data/data/com.termux/files/usr/bin/env python. Keep the protect-strings/remove-comments/restore pipeline, the sorted deterministic file list, and the Pool-imap_unordered batching. Entry: parse args in the __main__ guard and call main, exiting with its code via sys.exit.

## Known Issues
- The source's string-literal regex is malformed (an unterminated character class) and raises re.error "unterminated character set" the moment CommentRemover is constructed, crashing every run. The spec requires the corrected pattern: a quoted literal, either quote type, whose body is a sequence of escaped characters (backslash plus any character) or characters other than the quote mark and backslash.
- The source never actually writes the .bak backup it advertises (backup_size merely mirrors the original size and --no-backup deletes files that were never created). The required behavior: process_file writes the .bak copy of the original before overwriting, making backup_size, the summary line, and --no-backup meaningful.
"""

from __future__ import annotations
from dataclasses import dataclass
from fnmatch import fnmatchcase
import os
from pathlib import Path
import re
import sys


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


@dataclass
class ProcessResult:
    path: Path
    success: bool
    original_lines: int
    final_lines: int
    comments_removed: int
    original_size: int
    final_size: int
    backup_size: int
    error: str | None = None

    @property
    def space_freed(self) -> int:
        return max(0, self.original_size - self.final_size)

    @property
    def total_space_used(self) -> int:
        return self.final_size + self.backup_size


class CommentRemover:
    STRING_PATTERN = r"(?:\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*')"
    SINGLE_COMMENT_PATTERN = r"//.*?(?=\n|$)"
    MULTI_COMMENT_PATTERN = r"/\*.*?\*/"

    def __init__(self):
        self.string_regex = re.compile(self.STRING_PATTERN)
        self.single_comment_regex = re.compile(self.SINGLE_COMMENT_PATTERN)
        self.multi_comment_regex = re.compile(self.MULTI_COMMENT_PATTERN, re.DOTALL)

    def _protect_strings(self, text: str) -> tuple[str, dict]:
        protected_strings = {}
        placeholder_counter = [0]

        def replace_string(match):
            placeholder = f"__STRING_PLACEHOLDER_{placeholder_counter[0]}__"
            protected_strings[placeholder] = match.group(0)
            placeholder_counter[0] += 1
            return placeholder

        protected_text = self.string_regex.sub(replace_string, text)
        return (protected_text, protected_strings)

    def _restore_strings(self, text: str, protected_strings: dict) -> str:
        for placeholder, original in protected_strings.items():
            text = text.replace(placeholder, original)
        return text

    def remove_comments(self, text: str) -> tuple[str, int]:
        protected_text, protected_strings = self._protect_strings(text)
        single_count = len(self.single_comment_regex.findall(protected_text))
        multi_count = len(self.multi_comment_regex.findall(protected_text))
        total_comments = single_count + multi_count
        protected_text = self.single_comment_regex.sub("", protected_text)
        protected_text = self.multi_comment_regex.sub("", protected_text)
        lines = protected_text.split("\n")
        cleaned_lines = []
        for line in lines:
            stripped = line.rstrip()
            cleaned_lines.append(stripped)
        final_lines = []
        prev_empty = False
        for line in cleaned_lines:
            if not line.strip():
                if not prev_empty:
                    final_lines.append(line)
                prev_empty = True
            else:
                final_lines.append(line)
                prev_empty = False
        protected_text = "\n".join(final_lines)
        cleaned_text = self._restore_strings(protected_text, protected_strings)
        return (cleaned_text, total_comments)

    def process_file(self, path: Path) -> ProcessResult:
        try:
            path = path.resolve()
            original_content = path.read_text(encoding="utf-8")
            original_lines = len(original_content.split("\n"))
            original_size = len(original_content.encode("utf-8"))
            cleaned_content, comments_removed = self.remove_comments(original_content)
            final_lines = len(cleaned_content.split("\n"))
            final_size = len(cleaned_content.encode("utf-8"))
            backup_size = len(original_content.encode("utf-8"))
            path.write_text(cleaned_content, encoding="utf-8")
            return ProcessResult(
                path=path,
                success=True,
                original_lines=original_lines,
                final_lines=final_lines,
                comments_removed=comments_removed,
                original_size=original_size,
                final_size=final_size,
                backup_size=backup_size,
            )
        except UnicodeDecodeError as e:
            return ProcessResult(
                path=path,
                success=False,
                original_lines=0,
                final_lines=0,
                comments_removed=0,
                original_size=0,
                final_size=0,
                backup_size=0,
                error=f"Encoding error: {e}",
            )
        except Exception as e:
            return ProcessResult(
                path=path,
                success=False,
                original_lines=0,
                final_lines=0,
                comments_removed=0,
                original_size=0,
                final_size=0,
                backup_size=0,
                error=f"Processing error: {e}",
            )


def find_source_files(root_dir: Path) -> list[Path]:
    extensions = {".h", ".hpp", ".c", ".cpp", ".cc", ".cxx", ".hxx"}
    files = []
    if root_dir.is_file():
        if root_dir.suffix in extensions:
            files.append(root_dir)
    else:
        for ext in extensions:
            files.extend(rglob(root_dir, f"*{ext}"))
    return sorted(files)


def collect_source_files(targets: list[str]) -> list[Path]:
    from loguru import logger

    all_files = set()
    for target in targets:
        path = Path(target).resolve()
        if not path.exists():
            logger.warning(f"Path not found: {target}")
            continue
        found_files = find_source_files(path)
        all_files.update(found_files)
    return sorted(all_files)


def process_files_parallel(paths: list[Path], num_workers: int | None = None) -> list[ProcessResult]:
    from multiprocessing import Pool, cpu_count
    from tqdm import tqdm

    num_workers = num_workers or cpu_count()
    remover = CommentRemover()
    with Pool(num_workers) as pool:
        results = list(
            tqdm(
                pool.imap_unordered(remover.process_file, paths), total=len(paths), desc="Processing files", unit="file"
            )
        )
    return results


def _format_bytes(bytes_val: int) -> str:
    for unit in ["B", "KB", "MB", "GB"]:
        if bytes_val < 1024:
            return f"{bytes_val:.2f} {unit}"
        bytes_val /= 1024
    return f"{bytes_val:.2f} TB"


def print_summary(results: list[ProcessResult], targets: list[Path]) -> None:
    from loguru import logger

    successful = [r for r in results if r.success]
    failed = [r for r in results if not r.success]
    total_comments = sum(r.comments_removed for r in successful)
    total_lines_removed = sum(r.original_lines - r.final_lines for r in successful)
    total_space_freed = sum(r.space_freed for r in successful)
    total_final_size = sum(r.final_size for r in successful)
    total_backup_size = sum(r.backup_size for r in successful)
    total_space_used = total_final_size + total_backup_size
    print("=" * 40)
    print("Processing Summary:")
    print(f"  Files processed: {len(results)}")
    print(f"  Successful: {len(successful)}")
    print(f"  Failed: {len(failed)}")
    print(f"  Total comments removed: {total_comments}")
    print(f"  Total lines removed: {total_lines_removed}")
    print("=" * 40)
    print("Disk Space Summary:")
    print(f"  Space freed: {_format_bytes(total_space_freed)}")
    print(f"  Final file size: {_format_bytes(total_final_size)}")
    print(f"  Backup files size: {_format_bytes(total_backup_size)}")
    print(f"  Total space used: {_format_bytes(total_space_used)}")
    print("=" * 40)
    if successful:
        print("Successful files:")
        for result in successful:
            print(
                f"  {result.path.name}: {result.comments_removed} comments, {result.original_lines - result.final_lines} lines removed, freed {_format_bytes(result.space_freed)}"
            )
    if failed:
        logger.warning("Failed files:")
        for result in failed:
            logger.warning(f"  {result.path.name}: {result.error}")


def main(
    targets: list[str] | None = None, num_workers: int | None = None, keep_backups: bool = True, dry_run: bool = False
) -> int:
    from multiprocessing import cpu_count
    from loguru import logger

    if not targets:
        targets = ["."]
    target_paths = []
    for target in targets:
        path = Path(target).resolve()
        if not path.exists():
            logger.error(f"Path not found: {target}")
            return 1
        target_paths.append(path)
    print("Scanning for C/C++ files...")
    print(f"Targets: {', '.join(str(p) for p in target_paths)}")
    source_files = collect_source_files(targets)
    if not source_files:
        logger.warning("No C/C++ source files found.")
        return 0
    print(f"Found {len(source_files)} source files")
    print("File types: .h, .hpp, .c, .cpp, .cc, .cxx, .hxx")
    if dry_run:
        print("DRY RUN MODE: No files will be modified")
        remover = CommentRemover()
        total_preview_freed = 0
        for path in source_files[:5]:
            try:
                content = path.read_text(encoding="utf-8")
                cleaned, comments = remover.remove_comments(content)
                original_size = len(content.encode("utf-8"))
                final_size = len(cleaned.encode("utf-8"))
                freed = original_size - final_size
                total_preview_freed += freed
                print(f"  {path.name}: {comments} comments, would free {_format_bytes(freed)}")
            except Exception as e:
                logger.error(f"  {path.name}: {e}")
        if len(source_files) > 5:
            print(f"  ... and {len(source_files) - 5} more files")
            print(f"Preview: Would free approximately {_format_bytes(total_preview_freed)} (for {5} processed files)")
        return 0
    print(f"Using {num_workers or cpu_count()} workers for parallel processing")
    results = process_files_parallel(source_files, num_workers)
    print_summary(results, target_paths)
    if not keep_backups:
        print("Removing backup files...")
        backup_count = 0
        for result in results:
            if result.success:
                backup_path = result.path.with_suffix(result.path.suffix + ".bak")
                if backup_path.exists():
                    backup_path.unlink()
                    backup_count += 1
        print(f"Removed {backup_count} backup files")
    failed = [r for r in results if not r.success]
    return 1 if failed else 0


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Remove comments from C/C++ files recursively",
        epilog="Examples:\n  %(prog)s                           # Process current directory\n  %(prog)s src/ include/             # Process multiple directories\n  %(prog)s file.cpp                  # Process single file\n  %(prog)s src/ file.h               # Process directory and file\n",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("targets", nargs="*", help="Files or directories to process (default: current directory)")
    parser.add_argument("-w", "--workers", type=int, help="Number of parallel workers (default: CPU count)")
    parser.add_argument("--no-backup", action="store_true", help="Remove .bak backup files after processing")
    parser.add_argument("--dry-run", action="store_true", help="Preview changes without modifying files")
    args = parser.parse_args()
    targets = args.targets if args.targets else None
    exit_code = main(targets=targets, num_workers=args.workers, keep_backups=not args.no_backup, dry_run=args.dry_run)
    sys.exit(exit_code)
