#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement an empty-directory remover that walks deepest-first under exclusion rules, with dry-run and verbose modes and a final removal summary.

## Interface
- EXCLUDED_NAMES: {"tmp", "cache", "bin", ".git", "etc", "config", "var"} — a directory whose own name matches is excluded.
- EXCLUDED_PATH_COMPONENTS: {".git", "tmp", "etc", "var", "config"} — any component of the path relative to the scan root excludes the directory.
- is_excluded(path: Path, root_path: Path) -> bool: True when the name is in EXCLUDED_NAMES, or any relative component is in EXCLUDED_PATH_COMPONENTS (a ValueError from relative_to is ignored), or the name starts with "mc" while the parent directory is named "tmp".
- delete_empty_dirs_iterative(root: Path, dry_run: bool = False, verbose: bool = False) -> tuple[int, list[Path]].
- main() -> None.

CLI: positional path (nargs "?", type Path, default Path.cwd(); the scan root); --dry-run (store_true; show what would be deleted without deleting); -v/--verbose (store_true; show skipped and found directories).

## Behavior & Invariants
- Candidate ordering: all directories from rglob(root, "*") sorted by decreasing path depth (deepest first), with the root itself appended last, so emptied children are tested before their parents.
- Emptiness test: a directory is empty when iterating it yields no entry that is a file or a directory. An empty, non-excluded directory is removed with rmdir (counted and recorded) unless dry-run is active; verbose mode prints "Empty directory found: <rel>" before and "  --> Removed: <rel>" after a real removal. Dry-run prints "  (Dry Run) Would remove: <rel>".
- Excluded directories print "Skipping excluded directory: <rel>" in verbose mode.
- Per-directory error handling (the scan continues): PermissionError prints "[ERROR] Permission denied for: <rel>" to stderr; other OSError prints "[ERROR] Could not process <rel>: <e>"; any other exception prints "[ERROR] An unexpected error occurred with <rel>: <e>". All displayed paths are relative to the root.
- main: resolves the root; a non-directory prints "Error: The provided path '<p>' is not a valid directory." to stderr and exits 1. Dry-run prints the banner "--- DRY RUN MODE (no changes will be made) ---". Summary: with a positive removed count it prints "removed <N>" (or "Would have removed <N> empty directories:" in dry-run) followed by sorted "- <rel>" lines; otherwise "No empty dir.".

## Known Issues
- In the original, dry-run never updates the removed counter or list (they change only after a real rmdir), so a dry run that reports would-be removals still ends with the "No empty dir." summary. The corrected behavior: dry-run must count and record would-be-removed directories so the "Would have removed <N> empty directories:" summary and its list are actually printed.

## Constraints
- Shebang: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations.
- Stdlib: argparse, fnmatch, os, pathlib, sys. rglob follows the corpus-standard scandir contract (no symlink following, heavy-directory skip list, per-subtree OSError tolerance). No third-party dependencies.
"""

from __future__ import annotations
import argparse
from fnmatch import fnmatchcase
import os
from pathlib import Path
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


EXCLUDED_NAMES: set[str] = {"tmp", "cache", "bin", ".git", "etc", "config", "var"}
EXCLUDED_PATH_COMPONENTS: set[str] = {".git", "tmp", "etc", "var", "config"}


def is_excluded(path: Path, root_path: Path) -> bool:
    if path.name in EXCLUDED_NAMES:
        return True
    try:
        relative_parts = path.relative_to(root_path).parts
        if any(part in EXCLUDED_PATH_COMPONENTS for part in relative_parts):
            return True
    except ValueError:
        pass
    return bool(path.name.startswith("mc") and path.parent.name == "tmp")


def delete_empty_dirs_iterative(root: Path, dry_run: bool = False, verbose: bool = False) -> tuple[int, list[Path]]:
    removed_count: int = 0
    removed_dirs_list: list[Path] = []
    dirs_to_visit: list[Path] = [d for d in rglob(root, "*") if d.is_dir()]
    dirs_to_visit.sort(key=lambda p: len(p.parts), reverse=True)
    if root.is_dir():
        dirs_to_visit.append(root)
    for path in dirs_to_visit:
        if not path.is_dir():
            continue
        if is_excluded(path, root):
            if verbose:
                print(f"Skipping excluded directory: {path.relative_to(root)}")
            continue
        try:
            if not any(entry for entry in path.iterdir() if entry.is_dir() or entry.is_file()):
                if verbose:
                    print(f"Empty directory found: {path.relative_to(root)}")
                if not dry_run:
                    path.rmdir()
                    removed_count += 1
                    removed_dirs_list.append(path)
                    if verbose:
                        print(f"  --> Removed: {path.relative_to(root)}")
                else:
                    print(f"  (Dry Run) Would remove: {path.relative_to(root)}")
        except PermissionError:
            print(f"[ERROR] Permission denied for: {path.relative_to(root)}", file=sys.stderr)
        except OSError as e:
            print(f"[ERROR] Could not process {path.relative_to(root)}: {e}", file=sys.stderr)
        except Exception as e:
            print(f"[ERROR] An unexpected error occurred with {path.relative_to(root)}: {e}", file=sys.stderr)
    return removed_count, removed_dirs_list


def main() -> None:
    parser = argparse.ArgumentParser(description="Find and remove empty directories, excluding specified ones.")
    parser.add_argument(
        "path",
        nargs="?",
        type=Path,
        default=Path.cwd(),
        help="The root directory to start scanning from (default: current working directory).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Perform a dry run: show what would be deleted without actually deleting.",
    )
    parser.add_argument(
        "-v", "--verbose", action="store_true", help="Enable verbose output, showing skipped and found directories."
    )
    args = parser.parse_args()
    root_path = args.path.resolve()
    if not root_path.is_dir():
        print(f"Error: The provided path '{root_path}' is not a valid directory.", file=sys.stderr)
        sys.exit(1)
    if args.dry_run:
        print("--- DRY RUN MODE (no changes will be made) ---")
    removed_count, removed_dirs_list = delete_empty_dirs_iterative(
        root_path, dry_run=args.dry_run, verbose=args.verbose
    )
    if removed_count > 0:
        if args.dry_run:
            print(f"Would have removed {removed_count} empty directories:")
        else:
            print(f"removed {removed_count}")
        for d_path in sorted(removed_dirs_list):
            print(f"- {d_path.relative_to(root_path)}")
    else:
        print("No empty dir.")


if __name__ == "__main__":
    raise SystemExit(main())
