#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a multi-command Termux CLI that organizes files into folders by several rules (extension, first letter, normalized name, image dimensions), plus a leaf-directory checker and a parent-based renamer, all defaulting to a dry-run plan until a write flag is given.

## Goal
Merges several older one-off scripts into one subcommand tool. Given a root directory, each mutating command builds a plan of moves/renames, prints it, and only performs real file operations when the write flag is passed. Typical use on Android/Termux: tidying download folders and photo collections. Non-mutating subcommands only print information.

## Interface
Constants: IMAGE_EXT is a frozenset of lowercase image extensions (.jpg .jpeg .png .gif .bmp .tiff .tif .webp .ico); UNITS is the tuple B KB MB GB TB. _RGLIB_SKIP_DIRS is the standard prune-set (VCS, caches, venvs, node_modules, build dirs). dh.fsz is used to render byte counts as human-readable sizes for the by-ext stats table.

Functions (module-level, exact signatures):
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: scandir-based recursive matcher; skips symlinks and skip_dirs; fnmatchcase on names; patterns containing a slash delegate to Path.rglob; unreadable dirs silently ignored.
- unique_destination(dest: Path) -> Path: dest if absent, else first free dest.stem_N.dest.suffix with N starting at 1.
- gather(root: Path, recursive: bool) -> list[Path]: recursive uses rglob("*"), else root.iterdir(); keeps only real files whose path parts never include ".git"; result is sorted.
- execute_plan(plan: list[tuple[Path, Path]], apply: bool, cleanup: bool, root: Path) -> int: prints "move: SRC -> DST" (apply) or "plan: SRC -> DST" (dry run) per pair; on apply, creates destination parents and uses shutil.move onto a unique destination; with cleanup it then tries to rmdir every directory under root (deepest first) that is not root itself, printing "removed empty dir: X" on success and ignoring failures; a non-empty dry-run plan prints "Dry run: N move(s) planned. Re-run with --apply."; returns the number of moves actually performed.
- initial_folder(filename: str) -> str: lowercase first character if alphabetic, otherwise "0-9" (also for empty names).
- ext_folder(path: Path) -> str: lowercase suffix without the leading dot, or "no_extension" when there is none.
- normalize_name(path: Path, strip_suffixes: bool) -> str: group key built from stem (strip_suffixes) or full name; removes a trailing underscore-plus-digits run, lowercases, turns whitespace runs into dashes, replaces any character outside ASCII lowercase letters, digits, underscore, dot, dash with a dash, collapses dash runs, strips leading/trailing dash-dot-underscore characters, and yields "ungrouped" if empty.
- cmd_by_ext / cmd_by_initial / cmd_by_name / cmd_by_image_size / cmd_leaf_dirs / cmd_rename_by_parent (each takes argparse.Namespace, returns int 0).
- is_leaf_python_dir(path: Path, max_kb: float | None) -> bool: False on unreadable dirs or any child directory; requires at least one .py file; with max_kb, fails when total file bytes exceed max_kb kilobytes.
- add_common(child: argparse.ArgumentParser, recursive_default: bool) -> None; build_parser() -> argparse.ArgumentParser; main(argv: Sequence[str] | None = None) -> int which dispatches to args.handler.

CLI: top parser "Organize files into folders by rule." with required subparsers (dest command). Shared mover options (by-ext, by-initial): root positional (nargs="?", type=Path, default Path.cwd()); -w/--write store_true "Actually move (default: dry-run plan)"; -r/--recursive store_true with per-command default (False for by-ext, True for by-initial); -c/--cleanup store_true. by-name: root; -g/--glob default "*.lua"; -A/--write. by-image-size: root; -p/--write. leaf-dirs: root; -s/--max-kb (float, default None). rename-by-parent: root; -m/--match default "README.pdf"; -P/--write. Exit code is the handler's int (0 normally).

## Behavior & Invariants
- Root paths are resolved before planning; a planned move whose destination resolves to the source itself is dropped.
- by-ext: destinations are root/ext/name; after executing, prints a stats table sorted by extension: left-aligned extension in 15 columns, colon, count right-aligned in 4 columns, "file(s)", and fsz(total bytes) right-aligned in 10 columns.
- by-initial: destinations are root/initial/name.
- by-name: scans recursively with the glob pattern against all names via rglob, always excluding this script's own path; files group by normalize_name; no matches prints "No files matching GLOB found."; destinations are root/group/name; no cleanup.
- by-image-size: always recursive, only IMAGE_EXT files; opens each with PIL.Image inside a with-block to read width and height; unreadable images print "warning: skipping PATH: REASON" and are skipped; destinations are root/WxH/name; requires Pillow, imported lazily.
- leaf-dirs: inspects only direct child directories of root (root not resolved); prints a header (with " (max XKB)" suffix when a limit is set), one "  - name" per hit, a blank line, then "Total: N"; otherwise "No matching directories found." Never modifies anything.
- rename-by-parent: always recursive; matches files whose name endswith the match suffix; destination is parent-dir-name plus the file's own suffix in the same directory; skipped when destination equals source or exists; prints "rename: ..." or "plan: ..." and, on a non-empty dry run, "Dry run: N rename(s) planned. Re-run with --apply."; moves via Path.rename.
- Empty-name handling in initial_folder yields the "0-9" bucket; all move commands are idempotent thanks to the self-move filter and unique_destination.

## Constraints
Stdlib: argparse, collections, collections.abc, fnmatch, os, pathlib, re, shutil, sys, typing. Third-party: dh (fsz only, as described); Pillow imported lazily inside the image-size command. from __future__ import annotations required. Shebang: #!/data/data/com.termux/files/usr/bin/env python. Keep the plan-then-execute structure, the scandir walker, and sorted deterministic ordering of plans and stats. Entry point under a __main__ guard returning SystemExit(main()).

## Known Issues
- UNITS is defined but unused in this module (fsz handles units internally).
- The image-size command contains a try/pass/except ImportError that cannot fire because the PIL import sits outside it; the correct behavior is to wrap the PIL import itself so a missing Pillow prints "Error: needs Pillow (pip install Pillow)." to stderr and returns 1.
- The dry-run hint strings mention "--apply", but the actual write flags are -w/--write (or -A/-p/-P per subcommand); keep the printed text verbatim.
"""

from __future__ import annotations
import argparse
from collections import defaultdict
from collections.abc import Sequence
from fnmatch import fnmatchcase
import os
from pathlib import Path
import re
import shutil
import sys
from typing import TYPE_CHECKING

from dh import fsz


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


IMAGE_EXT: frozenset[str] = frozenset({".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tiff", ".tif", ".webp", ".ico"})
UNITS: tuple[str, ...] = ("B", "KB", "MB", "GB", "TB")


def unique_destination(dest: Path) -> Path:
    """Return *dest* or ``name_N.suffix`` when it already exists."""

    if not dest.exists():
        return dest
    counter: int = 1
    while True:
        candidate: Path = dest.parent / f"{dest.stem}_{counter}{dest.suffix}"
        if not candidate.exists():
            return candidate
        counter += 1


def gather(root: Path, recursive: bool) -> list[Path]:
    """Collect files under *root* (``.git`` always skipped)."""
    candidates = rglob(root, "*") if recursive else root.iterdir()
    return sorted(p for p in candidates if p.is_file() and ".git" not in p.parts)


def execute_plan(plan: list[tuple[Path, Path]], apply: bool, cleanup: bool, root: Path) -> int:
    """Print/apply (src -> dst) moves; return how many were planned."""

    moved: int = 0
    for src, dst in plan:
        real_dst: Path = unique_destination(dst) if apply else dst
        print(f"{'move' if apply else 'plan'}: {src} -> {real_dst}")
        if apply:
            real_dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(real_dst))
            moved += 1
    if apply and cleanup:
        for folder in sorted(rglob(root, "*"), key=lambda p: len(p.parts), reverse=True):
            if folder.is_dir() and folder != root:
                try:
                    folder.rmdir()
                    print(f"removed empty dir: {folder}")
                except OSError:
                    pass
    if not apply and plan:
        print(f"Dry run: {len(plan)} move(s) planned. Re-run with --apply.")
    return moved


def initial_folder(filename: str) -> str:
    """First-letter folder name (``0-9`` for digits/symbols)."""
    first: str = filename[0].lower() if filename else ""
    return first if first.isalpha() else "0-9"


def ext_folder(path: Path) -> str:
    """Extension folder name without the dot."""
    return path.suffix.lower().lstrip(".") or "no_extension"


def cmd_by_ext(args: argparse.Namespace) -> int:
    """Move files into ``<ext>/`` folders (with per-extension stats)."""

    root: Path = args.root.resolve()
    files: list[Path] = gather(root, args.recursive)
    stats: dict[str, tuple[int, int]] = defaultdict(lambda: (0, 0))
    plan: list[tuple[Path, Path]] = []
    for path in files:
        folder: str = ext_folder(path)
        count, total = stats[folder]
        stats[folder] = (count + 1, total + path.stat().st_size)
        dest: Path = root / folder / path.name
        if dest.resolve() != path.resolve():
            plan.append((path, dest))
    execute_plan(plan, args.write, args.cleanup, root)
    for ext in sorted(stats):
        count, total = stats[ext]
        print(f"{ext:<15} : {count:4} file(s)  {fsz(total):>10}")
    return 0


def cmd_by_initial(args: argparse.Namespace) -> int:
    """Move files into first-letter folders (a/, b/, ..., 0-9/)."""

    root: Path = args.root.resolve()
    plan: list[tuple[Path, Path]] = []
    for path in gather(root, args.recursive):
        dest: Path = root / initial_folder(path.name) / path.name
        if dest.resolve() != path.resolve():
            plan.append((path, dest))
    execute_plan(plan, args.write, args.cleanup, root)
    return 0


def normalize_name(path: Path, strip_suffixes: bool) -> str:
    """Group key: lowercase stem, no trailing ``_123``, dashes for junk."""

    name: str = path.stem if strip_suffixes else path.name
    name = re.sub(r"_\d+$", "", name).strip().lower()
    name = re.sub(r"[^a-z0-9_.-]+", "-", re.sub(r"\s+", "-", name))
    return re.sub(r"-+", "-", name).strip("-._") or "ungrouped"


def cmd_by_name(args: argparse.Namespace) -> int:
    """Group files into folders named by their normalized filename."""

    root: Path = args.root.resolve()
    self_path: Path = Path(__file__).resolve()
    files: list[Path] = [p for p in rglob(root, args.glob) if p.is_file() and p.resolve() != self_path]
    groups: dict[str, list[Path]] = defaultdict(list)
    for path in files:
        groups[normalize_name(path, True)].append(path)
    if not groups:
        print(f"No files matching {args.glob} found.")
        return 0
    plan: list[tuple[Path, Path]] = [
        (src, root / group / src.name)
        for group, paths in sorted(groups.items())
        for src in sorted(paths)
        if (root / group / src.name).resolve() != src.resolve()
    ]
    execute_plan(plan, args.write, False, root)
    return 0


def cmd_by_image_size(args: argparse.Namespace) -> int:
    """Group images into ``<W>x<H>/`` folders (needs Pillow)."""

    from PIL import Image

    try:
        pass
    except ImportError:
        print("Error: needs Pillow (pip install Pillow).", file=sys.stderr)
        return 1
    root: Path = args.root.resolve()
    plan: list[tuple[Path, Path]] = []
    for path in gather(root, True):
        if path.suffix.lower() not in IMAGE_EXT:
            continue
        try:
            with Image.open(path) as img:
                width, height = img.size
        except Exception as exc:
            print(f"warning: skipping {path}: {exc}")
            continue
        dest: Path = root / f"{width}x{height}" / path.name
        if dest.resolve() != path.resolve():
            plan.append((path, dest))
    execute_plan(plan, args.write, False, root)
    return 0


def is_leaf_python_dir(path: Path, max_kb: float | None) -> bool:
    """True for dirs with .py files, no subdirs, optionally small enough."""

    try:
        children: list[Path] = list(path.iterdir())
    except OSError:
        return False
    if any(child.is_dir() for child in children):
        return False
    py_files: list[Path] = [c for c in children if c.is_file() and c.suffix == ".py"]
    if not py_files:
        return False
    if max_kb is not None:
        total: int = sum(c.stat().st_size for c in children if c.is_file())
        if total / 1024 > max_kb:
            return False
    return True


def cmd_leaf_dirs(args: argparse.Namespace) -> int:
    """List top-level dirs without subdirs that contain .py files."""

    root: Path = args.root
    dirs: list[Path] = sorted(p for p in root.iterdir() if p.is_dir())
    hits: list[str] = [p.name for p in dirs if is_leaf_python_dir(p, args.max_kb)]
    if hits:
        note: str = f" (max {args.max_kb}KB)" if args.max_kb else ""
        print(f"Directories without subdirs containing .py files{note}:")
        for name in hits:
            print(f"  - {name}")
        print(f"\nTotal: {len(hits)}")
    else:
        print("No matching directories found.")
    return 0


def cmd_rename_by_parent(args: argparse.Namespace) -> int:
    """Rename matching files to ``<parent-dir-name><suffix>``."""

    root: Path = args.root.resolve()
    renamed: int = 0
    for path in gather(root, True):
        if not path.name.endswith(args.match):
            continue
        dest: Path = path.parent / f"{path.parent.name}{path.suffix}"
        if dest == path or dest.exists():
            continue
        print(f"{'rename' if args.write else 'plan'}: {path} -> {dest}")
        if args.write:
            path.rename(dest)
        renamed += 1
    if not args.write and renamed:
        print(f"Dry run: {renamed} rename(s) planned. Re-run with --apply.")
    return 0


def add_common(child: argparse.ArgumentParser, recursive_default: bool) -> None:
    """Shared --apply/--recursive/--cleanup options for movers."""

    child.add_argument("root", nargs="?", type=Path, default=Path.cwd())
    child.add_argument("-w", "--write", action="store_true", help="Actually move (default: dry-run plan)")
    child.add_argument(
        "-r",
        "--recursive",
        action="store_true",
        default=recursive_default,
        help=f"Collect recursively (default: {recursive_default})",
    )
    child.add_argument("-c", "--cleanup", action="store_true", help="Remove emptied dirs after moving")


def build_parser() -> argparse.ArgumentParser:
    """Create the command-line parser."""

    parser = argparse.ArgumentParser(description="Organize files into folders by rule.")
    sub = parser.add_subparsers(dest="command", required=True)
    be = sub.add_parser("by-ext", help="Group into <ext>/ folders")
    add_common(be, recursive_default=False)
    be.set_defaults(handler=cmd_by_ext)
    bi = sub.add_parser("by-initial", help="Group into first-letter folders")
    add_common(bi, recursive_default=True)
    bi.set_defaults(handler=cmd_by_initial)
    bn = sub.add_parser("by-name", help="Group by normalized filename")
    bn.add_argument("root", nargs="?", type=Path, default=Path.cwd())
    bn.add_argument("-g", "--glob", default="*.lua", help="File pattern (original: *.lua)")
    bn.add_argument("-A", "--write", action="store_true")
    bn.set_defaults(handler=cmd_by_name)
    bs = sub.add_parser("by-image-size", help="Group images into <W>x<H>/ folders")
    bs.add_argument("root", nargs="?", type=Path, default=Path.cwd())
    bs.add_argument("-p", "--write", action="store_true")
    bs.set_defaults(handler=cmd_by_image_size)
    ld = sub.add_parser("leaf-dirs", help="Leaf dirs containing .py files (nosubdir)")
    ld.add_argument("root", nargs="?", type=Path, default=Path.cwd())
    ld.add_argument("-s", "--max-kb", type=float, default=None, help="Max dir size in KB")
    ld.set_defaults(handler=cmd_leaf_dirs)
    rp = sub.add_parser("rename-by-parent", help="README.pdf -> <parent>.pdf")
    rp.add_argument("root", nargs="?", type=Path, default=Path.cwd())
    rp.add_argument("-m", "--match", default="README.pdf", help="Filename suffix to match")
    rp.add_argument("-P", "--write", action="store_true")
    rp.set_defaults(handler=cmd_rename_by_parent)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point."""

    args: argparse.Namespace = build_parser().parse_args(argv)
    return int(args.handler(args))


if __name__ == "__main__":
    raise SystemExit(main())
