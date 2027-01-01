#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux duplicate-file finder and remover that scans the current directory recursively, groups files by size, confirms candidates with xxhash quick and full hashes in a multiprocessing pool, deduplicates hardlinks by inode, and deletes duplicates according to a keep policy with a dry-run mode.

## Goal
Find files with identical content under the current working directory and delete all but one representative of each duplicate set. Detection is a four-phase pipeline: group by size, quick hash (head and tail of the file), full hash (entire file), then inode-aware selection. Hashing runs in a process pool; deletion supports a dry-run that only lists what would go. Zero-size files are skipped by default; .git directories and symlinks (unless requested) are never scanned.

## Interface
Constants (part of the contract): DEFAULT_BLOCK: int = 32768 (legacy, currently unused by the pipeline); QUICK_READ: int = 4096 (bytes per quick-hash head/tail read); CHUNK_SIZE: int = 65536 (full-hash read chunk); POOL_WORKERS: int = 8 (process pool size).

Functions:
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: os.scandir-based recursive fnmatch walker; skips symlinks and a heavy-dir set (.git, caches, venvs, node_modules, site-packages, dist, build, target, IDE dirs, .gradle); slash patterns delegate to Path.rglob; unreadable directories are skipped.
- file_stat_key(p: Path) -> tuple[int, int] | None: (st_ino, st_dev) from stat, None on OSError.
- quick_hash(path: Path, n: int = QUICK_READ) -> str: xxhash xxh64 over the first n bytes; when the file is larger than 2n also the last n bytes (seek to size minus n); when the size is between n and 2n the remainder after the head; files of n bytes or less hash only the head. Any OSError during stat/read raises OSError("quick_hash error {path}: {e}") chained from the original. xxhash is imported lazily inside the function.
- full_hash(path: Path) -> tuple[str, Path]: returns ("", path) immediately for zero-size files and when stat fails or reading raises OSError; otherwise the xxh64 hexdigest over the whole file read in CHUNK_SIZE chunks plus the path.
- iter_files(root: Path, recursive: bool, follow_symlinks: bool, min_size: int) -> Iterator[Path]: rglob(root, "*") when recursive else root.iterdir(); skips any path containing a ".git" part, non-files, symlinks when not following them, and files whose stat size is below min_size (stat errors skip the file).
- choose_keep(files: list[Path], policy: str = "oldest") -> Path: an empty list raises ValueError("Empty file list"); "first" keeps the lexicographically smallest path string; "oldest" the smallest mtime; "newest" the largest mtime; any other policy value falls back to lexicographic first.
- main() -> None.
CLI: argparse, prog default, description "Find and delete duplicate files by content." Flags: -r/--recursive (store_true, default True, help "Search directories recursively (default: True)."); -n/--dry-run (store_true, default False); --follow-symlinks (store_true, default False); --min-size int default 1 ("Minimum file size (bytes) to consider. Default 1 (skip zero-size)."); -k/--keep choices first, oldest, newest, default "oldest". No positionals: the scan root is always the current working directory. Entry raises SystemExit(main()).

External contracts: xxhash.xxh64 (streaming xxHash64, hexdigest() returns the hash string), imported lazily; loguru logger for warnings and delete-failure errors, imported lazily in main; multiprocessing.Pool.apply_async for parallel hashing, imported lazily in main.

## Behavior and Invariants
- Phase 1 (size grouping): print "Phase 1: Scanning files and grouping by size...", iterate iter_files over cwd with the flags, group paths by st_size (stat failures skip the file), count the scanned total. Only sizes with more than one file are candidates. No candidates: print "Scanned {n} files. No potential duplicates found." and exit 0. Otherwise print "Phase 1 complete: {k} files in {g} size-groups to examine."
- Phase 2 (quick hash): print "Phase 2: Quick hash comparison..."; submit quick_hash for every candidate file to a Pool of POOL_WORKERS workers via apply_async, then collect: group by (size, hash); any per-file failure (worker exception) logs a loguru warning "Skipping {path}: {e}" and drops the file. Groups still holding more than one file proceed. None proceed: print "No duplicates found after quick hash comparison." and exit 0; else print "Phase 2 complete: {k} files in {g} groups need full hash."
- Phase 3 (full hash): print "Phase 3: Full hash comparison..."; per remaining file compute the inode key in the parent process and submit full_hash to a fresh Pool; group by hexdigest, ignoring empty hashes (the zero-size/unreadable sentinel); failures logged as in phase 2.
- Phase 4 (selection and deletion): print "Phase 4: Processing results...". For each digest group with at least two entries: bucket paths by inode key (None buckets together, representing stat failures); one representative per bucket, chosen as the lexicographically smallest path; if at least two representatives remain, choose_keep with the --keep policy picks the survivor and every other representative is queued for deletion. Hardlinked copies therefore never delete each other. Nothing queued: print "No duplicate files found." and exit 0.
- Reporting: a blank line, then "Found {n} duplicate files to delete." and either "DRY RUN - Files that would be deleted:" or "Files to be deleted:", followed by each path relative to cwd (absolute when it is not under cwd). Dry run ends with "Dry-run complete. {n} files would be deleted." and deletes nothing.
- Deletion: for each queued path, stat its size, Path.unlink() it, count it and its bytes as freed, and print "Deleted: {rel} ({size:,} bytes)"; OSError counts as failed and logs loguru error "Failed: {rel} - {e}". Final summary block under "Summary:": files scanned, duplicates found, successfully deleted, failed to delete (only when nonzero), and space freed as "{bytes:,} bytes ({mb:.2f} MB)" (only when nonzero). Failures never abort the run.
- The scan is always recursive: the -r flag is accepted but the default is True and no flag can disable recursion (see Known Issues).

## Constraints
- Shebang: #!/data/data/com.termux/files/usr/bin/env python. Include from __future__ import annotations.
- Stdlib: argparse, collections (defaultdict), collections.abc, fnmatch, os, pathlib; multiprocessing, loguru and xxhash imported lazily inside main / hashing functions. Third-party: xxhash (xxh64) and loguru, exactly those.
- Keep: the multi-phase narrowing pipeline (size, then quick hash, then full hash), the two separate pools with apply_async, inode deduplication before applying the keep policy, and pathlib-exclusive path handling with type annotations throughout.

## Known Issues
- The original defines -r/--recursive with action store_true but default True, which makes the flag a no-op: recursive scanning is always on and non-recursive mode is unreachable. Intended behavior per the module docstring is recursive-by-default; implement recursion as unconditional and keep -r accepted for compatibility (documented as having no effect), or equivalently treat any future --no-recursive addition as a separate feature.
- DEFAULT_BLOCK is defined but never used; keep it as a legacy constant or omit it, but the pipeline constants that matter are QUICK_READ, CHUNK_SIZE and POOL_WORKERS.
"""

from __future__ import annotations
import argparse
from collections import defaultdict
from collections.abc import Iterable, Iterator
from fnmatch import fnmatchcase
import os
from pathlib import Path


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


DEFAULT_BLOCK: int = 32768
QUICK_READ: int = 4096
CHUNK_SIZE: int = 65536
POOL_WORKERS: int = 8


def file_stat_key(p: Path) -> tuple[int, int] | None:
    try:
        st = p.stat()
        return (st.st_ino, st.st_dev)
    except OSError:
        return None


def quick_hash(path: Path, n: int = QUICK_READ) -> str:
    from xxhash import xxh64

    h = xxh64()
    try:
        size = path.stat().st_size
        with path.open("rb") as f:
            head = f.read(n)
            h.update(head)
            if size > n * 2:
                f.seek(max(size - n, 0))
                tail = f.read(n)
                h.update(tail)
            elif size > n:
                rest = f.read()
                h.update(rest)
    except OSError as e:
        raise OSError(f"quick_hash error {path}: {e}") from e
    return h.hexdigest()


def full_hash(path: Path) -> tuple[str, Path]:
    from xxhash import xxh64

    try:
        if not path.stat().st_size:
            return ("", path)
    except OSError:
        return ("", path)
    h = xxh64()
    try:
        with path.open("rb") as f:
            while True:
                chunk = f.read(CHUNK_SIZE)
                if not chunk:
                    break
                h.update(chunk)
        return (h.hexdigest(), path)
    except OSError:
        return ("", path)


def iter_files(root: Path, recursive: bool, follow_symlinks: bool, min_size: int) -> Iterator[Path]:
    if recursive:
        iterator: Iterable[Path] = rglob(root, "*")
    else:
        iterator = root.iterdir()
    for p in iterator:
        if ".git" in p.parts:
            continue
        if not p.is_file():
            continue
        if p.is_symlink() and not follow_symlinks:
            continue
        try:
            if p.stat().st_size >= min_size:
                yield p
        except OSError:
            continue


def choose_keep(files: list[Path], policy: str = "oldest") -> Path:
    if not files:
        raise ValueError("Empty file list")
    if policy == "first":
        return min(files, key=str)
    elif policy == "oldest":
        return min(files, key=lambda p: p.stat().st_mtime)
    elif policy == "newest":
        return max(files, key=lambda p: p.stat().st_mtime)
    else:
        return min(files, key=str)


def main() -> None:
    from multiprocessing import Pool
    from loguru import logger

    cwd = Path.cwd()
    p = argparse.ArgumentParser(description="Find and delete duplicate files by content.")
    p.add_argument(
        "-r", "--recursive", action="store_true", default=True, help="Search directories recursively (default: True)."
    )
    p.add_argument(
        "-n", "--dry-run", action="store_true", default=False, help="Don't delete; just show what would be done."
    )
    p.add_argument("--follow-symlinks", action="store_true", default=False, help="Follow symlinks to files.")
    p.add_argument(
        "--min-size", type=int, default=1, help="Minimum file size (bytes) to consider. Default 1 (skip zero-size)."
    )
    p.add_argument(
        "-k",
        "--keep",
        choices=("first", "oldest", "newest"),
        default="oldest",
        help="Which file to keep within duplicates.",
    )
    args = p.parse_args()

    root = Path.cwd()

    print("Phase 1: Scanning files and grouping by size...")
    size_groups: defaultdict[int, list[Path]] = defaultdict(list)
    total_files = 0
    for f in iter_files(root, args.recursive, args.follow_symlinks, args.min_size):
        total_files += 1
        try:
            size = f.stat().st_size
            size_groups[size].append(f)
        except OSError:
            continue

    candidates: dict[int, list[Path]] = {s: lst for s, lst in size_groups.items() if len(lst) > 1}
    if not candidates:
        print(f"Scanned {total_files} files. No potential duplicates found.")
        return

    candidate_count = sum(len(v) for v in candidates.values())
    print(f"Phase 1 complete: {candidate_count} files in {len(candidates)} size-groups to examine.")

    print("Phase 2: Quick hash comparison...")
    quick_groups: defaultdict[tuple[int, str], list[Path]] = defaultdict(list)

    with Pool(processes=POOL_WORKERS) as pool:
        futures: list[tuple[Path, object]] = []
        for files in candidates.values():
            for fpath in files:
                futures.append((fpath, pool.apply_async(quick_hash, (fpath,))))
        for fpath, fut in futures:
            try:
                h: str = fut.get()
                key = (fpath.stat().st_size, h)
                quick_groups[key].append(fpath)
            except Exception as e:  # noqa: BLE001
                logger.warning(f"Skipping {fpath}: {e}")

    need_full: list[list[Path]] = [group for group in quick_groups.values() if len(group) > 1]
    if not need_full:
        print("No duplicates found after quick hash comparison.")
        return

    full_candidates = sum(len(g) for g in need_full)
    print(f"Phase 2 complete: {full_candidates} files in {len(need_full)} groups need full hash.")

    print("Phase 3: Full hash comparison...")
    full_groups: defaultdict[str, list[tuple[Path, tuple[int, int] | None]]] = defaultdict(list)

    with Pool(processes=POOL_WORKERS) as pool:
        futures2: list[tuple[Path, tuple[int, int] | None, object]] = []
        for group in need_full:
            for fpath in group:
                st_key = file_stat_key(fpath)
                futures2.append((fpath, st_key, pool.apply_async(full_hash, (fpath,))))
        for fpath, st_key, fut in futures2:
            try:
                h, _ = fut.get()
                if h:
                    full_groups[h].append((fpath, st_key))
            except Exception as e:  # noqa: BLE001
                logger.warning(f"Skipping {fpath}: {e}")

    print("Phase 4: Processing results...")
    to_delete: list[Path] = []
    for entries in full_groups.values():
        if len(entries) < 2:
            continue
        inode_map: defaultdict[tuple[int, int] | None, list[Path]] = defaultdict(list)
        for p_path, stk in entries:
            inode_map[stk].append(p_path)
        group_reps: list[Path] = [min(ps, key=str) for ps in inode_map.values()]
        if len(group_reps) < 2:
            continue
        keep_file = choose_keep(group_reps, policy=args.keep)
        for rep in group_reps:
            if rep != keep_file:
                to_delete.append(rep)

    if not to_delete:
        print("No duplicate files found.")
        return

    print(f"\nFound {len(to_delete)} duplicate files to delete.")
    if args.dry_run:
        print("DRY RUN - Files that would be deleted:")
    else:
        print("Files to be deleted:")
    for p_del in to_delete:
        try:
            rel_path = p_del.relative_to(cwd)
        except ValueError:
            rel_path = p_del
        print(f"  {rel_path}")

    if args.dry_run:
        print(f"\nDry-run complete. {len(to_delete)} files would be deleted.")
        return

    removed = 0
    failed = 0
    freed_space = 0
    for p_del in to_delete:
        try:
            size = p_del.stat().st_size
            p_del.unlink()
            freed_space += size
            removed += 1
            try:
                print(f"Deleted: {p_del.relative_to(cwd)} ({size:,} bytes)")
            except ValueError:
                print(f"Deleted: {p_del} ({size:,} bytes)")
        except OSError as e:
            failed += 1
            try:
                logger.error(f"Failed: {p_del.relative_to(cwd)} - {e}")
            except ValueError:
                logger.error(f"Failed: {p_del} - {e}")

    print("\nSummary:")
    print(f"  Files scanned: {total_files}")
    print(f"  Duplicates found: {len(to_delete)}")
    print(f"  Successfully deleted: {removed}")
    if failed:
        print(f"  Failed to delete: {failed}")
    if freed_space:
        print(f"  Space freed: {freed_space:,} bytes ({freed_space / 1024 / 1024:.2f} MB)")


if __name__ == "__main__":
    raise SystemExit(main())
