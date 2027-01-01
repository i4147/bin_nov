#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a three-command file finder that lists or deletes files by name criteria, reports per-extension counts and sizes, and sniffs out extension-less Python scripts.

## Goal
Provide find (list, or delete, entries matching a name substring, prefix, or glob), ext-stats (count and total size per extension, or for one extension), and scripts (locate Python scripts that lack the .py extension). Runs on Termux against a root directory that defaults to the current one; sizes are rendered through the dh helper fsz.

## Interface
- from dh import fsz: fsz(byte_count: int) -> str, human-readable size string. The module also declares UNITS = ("B", "KB", "MB", "GB", "TB", "PB") but does not use it.
- walk(root: Path, recursive: bool, follow_symlinks: bool) -> Iterator[Path]
- name_matches(path: Path, name: str | None, prefix: str | None, glob: str | None) -> bool
- display(path: Path, root: Path, show_size: bool) -> str
- cmd_find(args: argparse.Namespace) -> int; cmd_ext_stats(args: argparse.Namespace) -> int; looks_like_python_script(path: Path) -> bool; cmd_scripts(args: argparse.Namespace) -> int
- build_parser() -> argparse.ArgumentParser; main(argv: Sequence[str] | None = None) -> int.
- CLI (description "Find files by name/prefix/extension/script."; subcommands required):
  - find: positional root (nargs "?", Path, default cwd); -n/--name (substring required in the filename); -p/--prefix (filename must start with this); -g/--glob (fnmatch pattern, e.g. *.bak); -r/--recursive (store_true, default off); -f/--files-only (store_true); -S/--size (store_true, show file sizes); -s/--follow-symlinks (store_true, include symlinks); -k/--skip-symlinks (store_true, default True, help suppressed); -d/--delete (store_true, delete matching FILES, dangerous); -D/--dry-run (store_true, with --delete only report).
  - ext-stats: positional root (nargs "?", Path, default cwd); positional extension (nargs "?", optional, "Only this extension (e.g. py)").
  - scripts: positional root (nargs "?", Path, default cwd); -r/--recursive (store_true, default True).

## Behavior & Invariants
- walk: recursive mode uses a stack of directories with sorted iterdir per directory, silently skipping directories that raise OSError; entries named .git are never yielded or descended; symlinks are yielded but not descended unless follow_symlinks is set (then symlinked directories are traversed). Non-recursive mode yields the sorted immediate children only.
- cmd_find: with none of --name/--prefix/--glob, print "Error: give at least one of --name, --prefix, --glob." to stderr and return 2. Entries are filtered in order: symlinks are dropped unless --follow-symlinks was given (skip_symlinks defaults True); --files-only keeps regular files only; all provided criteria must match (substring in filename, startswith prefix, fnmatch on filename). Matches are sorted and printed via display: two spaces, a dash, the path relative to root when inside it (absolute otherwise), then parenthesized extras joined with commas (the resolved target after an arrow for symlinks, and the fsz size for files when -S). A "# {n} match(es) under {root}" footer goes to stderr. --delete removes regular files only: with --dry-run print "would delete: {path}", otherwise unlink and print "deleted: {path}". Return 0.
- cmd_ext_stats: always recursive, never follows symlinks; the extension key is the lowercased suffix or ".no_ext"; a per-file stat failure skips the size only. With an extension argument, normalize it to a lowercased dot-prefixed suffix and print "Total number of {ext} files: {n}" and "Total size of {ext} files: {fsz}". Otherwise print "extensions found:" and one " {ext:<width}  {count:>6} files  {size:>10}" row per extension in most-common-first order (width is the longest extension); no files -> "No files found.".
- looks_like_python_script: reads the first 2048 characters (utf-8, errors ignored); OSError -> False; a shebang first line counts when it contains "python" case-insensitively; otherwise the text must contain any of the tokens "if __name__ ==", "def ", "import ", "from ".
- cmd_scripts: walks recursively (default on) without following symlinks, keeps regular files without a suffix that pass the sniff, and prints them sorted as paths relative to root under the header "Python scripts without extension (relative paths):", or "No Python scripts without extension found.".
- main parses argv (default sys.argv) and returns the handler's int as exit status.

## Constraints
- Shebang: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations required.
- Stdlib: argparse, collections (Counter), collections.abc (Iterator, Sequence), fnmatch, pathlib, sys, typing.
- Third-party: dh, using only fsz as described.

## Known Issues
The -k/--skip-symlinks flag is store_true over a True default, so it cannot disable skipping; symlinked entries appear only when --follow-symlinks is given. Keep this behavior.
"""

from __future__ import annotations
import argparse
from collections import Counter
from collections.abc import Iterator, Sequence
import fnmatch
from pathlib import Path
import sys
from typing import TYPE_CHECKING

from dh import fsz


UNITS: tuple[str, ...] = ("B", "KB", "MB", "GB", "TB", "PB")


def walk(root: Path, recursive: bool, follow_symlinks: bool) -> Iterator[Path]:
    """Yield entries under *root*, skipping ``.git`` and (optionally) symlinks."""

    if recursive:
        stack: list[Path] = [root]
        while stack:
            current: Path = stack.pop()
            try:
                entries: list[Path] = sorted(current.iterdir())
            except OSError:
                continue
            for entry in entries:
                if entry.name == ".git":
                    continue
                if entry.is_symlink() and not follow_symlinks:
                    yield entry
                    continue
                if entry.is_dir():
                    stack.append(entry)
                yield entry
    else:
        try:
            yield from sorted(root.iterdir())
        except OSError:
            return


def name_matches(path: Path, name: str | None, prefix: str | None, glob: str | None) -> bool:
    """True when the filename satisfies all given criteria."""

    if name is not None and name not in path.name:
        return False
    if prefix is not None and not path.name.startswith(prefix):
        return False
    return not (glob is not None and not fnmatch.fnmatch(path.name, glob))


def display(path: Path, root: Path, show_size: bool) -> str:
    """Format one result line (symlink target / size included on request)."""

    label: str = str(path.relative_to(root)) if root in path.parents or path.parent == root else str(path)
    extras: list[str] = []
    if path.is_symlink():
        extras.append(f"-> {path.resolve()}")
    if show_size and path.is_file():
        extras.append(fsz(path.stat().st_size))
    return f"  - {label}" + (f"  ({', '.join(extras)})" if extras else "")


def cmd_find(args: argparse.Namespace) -> int:
    """List (or delete) entries matching name/prefix/glob criteria."""

    if not (args.name or args.prefix or args.glob):
        print("Error: give at least one of --name, --prefix, --glob.", file=sys.stderr)
        return 2
    root: Path = args.root
    found: list[Path] = []
    for path in walk(root, args.recursive, args.follow_symlinks):
        if path.is_symlink() and not args.follow_symlinks and args.skip_symlinks:
            continue
        if args.files_only and not path.is_file():
            continue
        if name_matches(path, args.name, args.prefix, args.glob):
            found.append(path)
    for path in sorted(found):
        print(display(path, root, args.size))
    print(f"# {len(found)} match(es) under {root}", file=sys.stderr)
    if args.delete:
        for path in found:
            if not path.is_file():
                continue
            if args.dry_run:
                print(f"would delete: {path}")
            else:
                path.unlink()
                print(f"deleted: {path}")
    return 0


def cmd_ext_stats(args: argparse.Namespace) -> int:
    """Count files (and total size) per extension, or for one extension."""

    root: Path = args.root
    counts: Counter[str] = Counter()
    sizes: Counter[str] = Counter()
    for path in walk(root, True, False):
        if not path.is_file():
            continue
        ext: str = path.suffix.lower() or ".no_ext"
        counts[ext] += 1
        try:
            sizes[ext] += path.stat().st_size
        except OSError:
            continue
    if args.extension:
        ext = ("." + args.extension.lstrip(".")).lower()
        print(f"Total number of {ext} files: {counts.get(ext, 0)}")
        print(f"Total size of {ext} files: {fsz(sizes.get(ext, 0))}")
        return 0
    if not counts:
        print("No files found.")
        return 0
    width: int = max(len(ext) for ext in counts)
    print("extensions found:")
    for ext, count in counts.most_common():
        print(f" {ext:<{width}}  {count:>6} files  {fsz(sizes[ext]):>10}")
    return 0


def looks_like_python_script(path: Path) -> bool:
    """Sniff an extension-less file for a python shebang or python code."""
    try:
        head: str = path.read_text(encoding="utf-8", errors="ignore")[:2048]
    except OSError:
        return False
    first: str = head.splitlines()[0] if head else ""
    if first.startswith("#!"):
        return "python" in first.lower()
    return any(token in head for token in ("if __name__ ==", "def ", "import ", "from "))


def cmd_scripts(args: argparse.Namespace) -> int:
    """Find Python scripts that lack the ``.py`` extension."""

    root: Path = args.root
    found: list[Path] = [
        path
        for path in walk(root, args.recursive, False)
        if path.is_file() and not path.suffix and looks_like_python_script(path)
    ]
    if found:
        print("Python scripts without extension (relative paths):")
        for path in sorted(found):
            print(path.relative_to(root) if root in path.parents else path)
    else:
        print("No Python scripts without extension found.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Create the command-line parser."""

    parser = argparse.ArgumentParser(description="Find files by name/prefix/extension/script.")
    sub = parser.add_subparsers(dest="command", required=True)
    fi = sub.add_parser("find", help="List entries matching name criteria")
    fi.add_argument("root", nargs="?", type=Path, default=Path.cwd())
    fi.add_argument("-n", "--name", default=None, help="Substring required in the filename")
    fi.add_argument("-p", "--prefix", default=None, help="Filename must start with this")
    fi.add_argument("-g", "--glob", default=None, help="fnmatch pattern, e.g. '*.bak'")
    fi.add_argument("-r", "--recursive", action="store_true", help="Recurse (default: top level)")
    fi.add_argument("-f", "--files-only", action="store_true")
    fi.add_argument("-S", "--size", action="store_true", help="Show file sizes")
    fi.add_argument("-s", "--follow-symlinks", action="store_true", help="Include symlinks (lkk -s)")
    fi.add_argument("-k", "--skip-symlinks", action="store_true", default=True, help=argparse.SUPPRESS)
    fi.add_argument("-d", "--delete", action="store_true", help="Delete matching FILES (dangerous)")
    fi.add_argument("-D", "--dry-run", action="store_true", help="With --delete, only report")
    fi.set_defaults(handler=cmd_find)
    es = sub.add_parser("ext-stats", help="File counts/sizes per extension")
    es.add_argument("root", nargs="?", type=Path, default=Path.cwd())
    es.add_argument("extension", nargs="?", default=None, help="Only this extension (e.g. py)")
    es.set_defaults(handler=cmd_ext_stats)
    sc = sub.add_parser("scripts", help="Find extension-less Python scripts")
    sc.add_argument("root", nargs="?", type=Path, default=Path.cwd())
    sc.add_argument("-r", "--recursive", action="store_true", default=True)
    sc.set_defaults(handler=cmd_scripts)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point."""

    args: argparse.Namespace = build_parser().parse_args(argv)
    return int(args.handler(args))


if __name__ == "__main__":
    raise SystemExit(main())
