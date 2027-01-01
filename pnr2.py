#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement pnr2, an advanced Termux file and directory renamer that batch-renames targets by string or regex replace, templates with numbering, case and unicode transforms, with include/exclude filters, collision strategies (overwrite, backup, interactive, unique alternatives), sort orders, dry-run mode, a JSON rename log, and log-based undo.

## Goal
Runs on Termux/Android. Input: zero or more target paths (default the current directory) plus a set of rename transforms and filters. Every matching file (and, in directories-only or template mode, directory) under each root has its name transformed in place via os rename; nothing outside the target names changes. A JSON log of performed renames can be written with -l and replayed in reverse with -u to restore original names. Exit 0 on success (including "no files matched"); exit 1 for missing or corrupt undo log, user cancellation (KeyboardInterrupt), or any unexpected error.

## Interface
Class PathRenamer, constructor __init__(self, args: argparse.Namespace) -> None; instance state: args, paths (list[Path] built from args.paths, or [Path.cwd()] when empty or absent), log_entries (list of dicts, reserved for rename records). Methods:
- should_skip(self, path: Path, root: Path) -> bool: True when the entry must not be renamed. Rules: symlinks are skipped unless follow_symlinks; when hidden is False any relative path part starting with a dot (other than "." or "..") skips; exclude_dir patterns are matched with pathlib match against every ancestor part; an entry whose name equals the running script's own filename is always skipped; when include patterns exist, a file not matching any is skipped (directories never fail the include test, so traversal still descends); a name matching any exclude pattern is skipped; when ext filters exist and the path is a file, its suffix must match one (both sides normalized by stripping leading dots and lowercasing).
- walk_files(self) -> Generator[Path, None, None]: iterates roots in order; nonexistent roots are silently skipped; a file root is yielded unless should_skip; directory roots are walked with os.walk honoring follow_symlinks. Depth control: when max_depth is set, bases deeper than that level have their dir list cleared and are skipped. Directory pruning: exclude_dir patterns and (when hidden is False) dot-directories are removed in place. Emission order per base: files first (unless dirs_only), then directories when dirs_only is set or a template is configured (template mode renames directories too). Every candidate passes should_skip against its walk root.
- clean_unique_stem(self, stem: str) -> str: returns the stem with any run of trailing underscore-plus-digits groups removed (the suffixes produced by unique_path); public utility.
- transliterate_text(self, text: str) -> str: NFKD-normalizes, drops non-ASCII; if nothing survives (empty or whitespace-only result) returns the original text unchanged, otherwise the ASCII text.
- transform_name(self, name: str, original_path: Path, index: int = 0) -> str: applies the configured transforms to the stem (extension handled separately) in the fixed order given under Behavior, and returns stem plus the original extension when original_path is a file, or bare stem for directories.
- run(self) -> int: orchestrates undo, collection, sorting, collision handling, renames, logging; returns 0.
- perform_undo(self) -> int: replays a rename log in reverse; returns 0 or 1.
Module-level main() -> int: builds the parser, constructs PathRenamer(args), calls run(); KeyboardInterrupt prints "Operation cancelled by user." (after a newline) and returns 1; any other Exception prints "Error: {e}" and returns 1. Entry: if __name__ == "__main__": raise SystemExit(main()).

CLI (argparse.ArgumentParser, description "Advanced File Renamer", prog defaults to the script name):
- positional paths (nargs "*", default ["."]): target paths.
- -r/--remove STRING: remove a string; -s/--replace STR1 STR2 (nargs 2): replace; -E/--regex (store_true): treat patterns as regex; -i/--ignore-case (store_true).
- -I/--include (append), -e/--exclude (append), -x/--exclude-dir (append): glob filters; -X/--ext (nargs "+"): extension filters.
- -f/--files-only and -d/--dirs-only (store_true): select files or directories only.
- -h/--hidden (store_true, default True): include hidden files; -n/--no-hidden (dest hidden, store_false): exclude hidden files.
- -m/--max-depth (int): maximum recursion depth; -F/--follow-symlinks (store_true).
- Collision handling: -o/--overwrite (store_true), -b/--backup (store_true), -N/--interactive (store_true); default is a unique alternative name.
- -l/--log PATH: write rename log JSON; -u/--undo PATH: undo from JSON log.
- Name transforms: -p/--prefix, -S/--suffix (strings); -L/--lower, -U/--upper, -T/--title, -a/--snake, -k/--kebab, -c/--camel, -R/--trim, -C/--collapse-spaces, -P/--spaces-to-underscores, -O/--normalize-unicode, -M/--remove-diacritics, -A/--ascii, --transliterate, -z/--sanitize (all store_true); -g/--max-length (int) truncation; -D/--random and --uuid (store_true) random names.
- Date naming: --date-format STRING; -B/--rename-by-mtime (store_true).
- Template numbering: --start (int, default 1), --step (int, default 1), -G/--padding (int, default 3), --format STRING (custom template format).
- Ordering and mode: --sort choices name, mtime, size, random, natural (default name); -V/--reverse (store_true); -y/--dry-run (store_true); -v/--verbose (store_true); -q/--quiet (store_true).

## Behavior & Invariants
transform_name applies transforms to the stem in exactly this order, each only when its option is set: remove; replace; template; prefix; suffix; lower; upper; title; snake; kebab; camel; trim; collapse_spaces; spaces_to_underscores; normalize_unicode (NFC); remove_diacritics (NFD then strip combining-mark characters); ascii; transliterate; sanitize; random; uuid; rename_by_mtime; max_length truncation; finally an empty or whitespace-only stem becomes "file".
- remove and replace each support three modes: with --regex the pattern is a regular expression (with re.IGNORECASE when --ignore-case); with --ignore-case alone the literal pattern is escaped and matched case-insensitively; otherwise a plain substring replace.
- template mode: number = start + index * step (index is the sort position), zero-padded to padding digits (default 3); stem becomes template + padded number, or, when --format is given, that format string filled with the fields template, number, number_str, original (previous stem), ext.
- snake collapses runs of whitespace and hyphens to underscores and lowercases; kebab collapses whitespace and underscores to hyphens and lowercases; camel splits on whitespace, hyphens, and underscores, lowercases the first word and capitalizes the rest.
- sanitize replaces each of the characters less-than, greater-than, colon, double quote, slash, backslash, pipe, question mark, and asterisk with an underscore.
- random stems are 8 lowercase alphanumerics (random.choices); uuid stems are str(uuid.uuid4()); rename_by_mtime stems are the file's mtime formatted with --date-format or the default year-month-day_hour-minute-second pattern. max_length truncates the stem from the right.
run:
- If --undo is set, only perform_undo runs.
- Collect candidates via walk_files; if none, print "No files matched criteria." (unless quiet) and return 0. Sort: mtime by st_mtime; size by st_size (directories count 0); random shuffles; natural splits digit runs so they compare numerically with other chunks lowercased; default sorts by lowercased name. All honor --reverse except random.
- For each item in order: compute the new name; skip when unchanged (no count, no log). On target collision: --overwrite renames straight through; --backup renames the existing target to stem + ".bak" + original suffix in the same directory (made unique via dh.unique_path if that backup exists; the backup rename is skipped in dry-run); --interactive prompts "Target {path} exists. Overwrite? [y/N]: " and continues without renaming unless the answer is exactly "y"; with none of these the target becomes dh.unique_path(new_path), a non-existing sibling path.
- Dry run prints "[DRY RUN] {old} -> {new name}" (unless quiet) and counts, but never renames or logs. Real renames print "{old} -> {new name}" (unless quiet), append {"old": path string, "new": path string} to the operation list, and count; OSError prints "Error renaming {old}: {e}" (unless quiet) and the loop continues.
- After the loop, when at least one real rename happened and --log is set, the operation list is dumped as JSON (indent 2, utf-8, truncating any previous log content); a write failure prints "Failed to write log: {e}" (unless quiet). Finally print a blank line then "Operation completed. {count} items processed." (unless quiet) and return 0.
perform_undo:
- Missing log file prints "Undo log file not found: {path}" and returns 1; unreadable or invalid JSON prints "Failed to read undo log: {e}" and returns 1.
- Replays operations in reverse order: when the "new" path exists it is renamed back to "old", printing "Restored: {new} -> {old name}" (unless quiet) per success and "Failed to restore {new}: {e}" on OSError (not gated by quiet). Always finishes with "Undo completed. Restored {n} items." and returns 0.
Output discipline: every informational print above is suppressed by --quiet except the undo failure/completion lines, which always print.

## Constraints

- Stdlib: argparse, datetime (fromtimestamp, strftime), json, os, pathlib.Path, random (choices, shuffle), re, typing (TYPE_CHECKING, Any, Generator), unicodedata, uuid.
- Third-party as used: dh.unique_path(path) returning a sibling path that does not exist (appends underscore-number suffixes as needed).
- Keep the class-based design (PathRenamer holding the parsed Namespace), os.walk-based traversal with in-place dir pruning, and pathlib Path.match for glob filters. Renames must happen per-item inside the same loop that logs them, so undo order is exact.

## Known Issues
- -h/--hidden uses store_true with default True, so the flag can never change anything: hidden entries are always included unless -n/--no-hidden is passed. Intended behavior: hidden included by default with -n as the effective switch (keep the flag accepted for compatibility, but it is a no-op).
- -v/--verbose is parsed but never consulted; intended behavior is extra per-item output; currently a dead flag.
- With --template set, directories are renamed as well as files (template mode intentionally covers both), which matters when combining -f with a template: -f suppresses the directory branch.
- --random sort ignores --reverse (shuffling is orderless by nature).
"""

from __future__ import annotations
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import random
import re
from typing import TYPE_CHECKING, Any, Generator
import unicodedata
import uuid

from dh import unique_path


class PathRenamer:
    def __init__(self, args: argparse.Namespace) -> None:

        self.args = args
        self.paths = [Path(p) for p in args.paths] if hasattr(args, "paths") and args.paths else [Path.cwd()]
        self.log_entries: list[dict] = []

    def should_skip(self, path: Path, root: Path) -> bool:

        if not self.args.follow_symlinks and path.is_symlink():
            return True
        try:
            rel = path.relative_to(root)
        except ValueError:
            rel = path
        parts = rel.parts
        if not self.args.hidden and any(p.startswith(".") and p not in {".", ".."} for p in parts):
            return True
        if self.args.exclude_dir:
            for part in parts[:-1]:
                if any(Path(part).match(ed) for ed in self.args.exclude_dir):
                    return True
        name = path.name
        if name == Path(__file__).name:
            return True
        if self.args.include:
            matched_inc = any(Path(name).match(inc) for inc in self.args.include)
            if not matched_inc and path.is_file():
                return True
        if self.args.exclude and any(Path(name).match(exc) for exc in self.args.exclude):
            return True
        if self.args.ext and path.is_file():
            exts = [e.lstrip(".").lower() for e in self.args.ext]
            if path.suffix.lstrip(".").lower() not in exts:
                return True
        return False

    def walk_files(self) -> Generator[Path, None, None]:

        max_depth = self.args.max_depth if hasattr(self.args, "max_depth") and self.args.max_depth is not None else None
        for root_path in self.paths:
            if not root_path.exists():
                continue
            if root_path.is_file():
                if not self.should_skip(root_path, root_path.parent):
                    yield root_path
                continue
            for base, dirs, files in os.walk(root_path, followlinks=self.args.follow_symlinks):
                base_p = Path(base)
                try:
                    rel_depth = len(base_p.relative_to(root_path).parts)
                except ValueError:
                    rel_depth = 0
                if max_depth is not None and rel_depth > max_depth:
                    dirs.clear()
                    continue
                if self.args.exclude_dir:
                    dirs[:] = [d for d in dirs if not any(Path(d).match(ed) for ed in self.args.exclude_dir)]
                if not self.args.hidden:
                    dirs[:] = [d for d in dirs if not d.startswith(".")]
                if not self.args.dirs_only:
                    for f in files:
                        f_path = base_p / f
                        if not self.should_skip(f_path, root_path):
                            yield f_path
                if self.args.dirs_only or (hasattr(self.args, "template") and self.args.template):
                    for d in dirs:
                        d_path = base_p / d
                        if not self.should_skip(d_path, root_path):
                            yield d_path

    def clean_unique_stem(self, stem: str) -> str:

        return re.sub(r"(_\d+)+$", "", stem)

    def transliterate_text(self, text: str) -> str:

        norm = unicodedata.normalize("NFKD", text)
        ascii_text = norm.encode("ascii", "ignore").decode("ascii")
        if not ascii_text.strip():
            return text
        return ascii_text

    def transform_name(self, name: str, original_path: Path, index: int = 0) -> str:

        stem, ext = Path(name).stem, Path(name).suffix
        if self.args.remove:
            if self.args.regex:
                flags = re.IGNORECASE if self.args.ignore_case else 0
                stem = re.sub(self.args.remove, "", stem, flags=flags)
            elif self.args.ignore_case:
                pattern = re.compile(re.escape(self.args.remove), re.IGNORECASE)
                stem = pattern.sub("", stem)
            else:
                stem = stem.replace(self.args.remove, "")
        if self.args.replace:
            s1, s2 = self.args.replace
            if self.args.regex:
                flags = re.IGNORECASE if self.args.ignore_case else 0
                stem = re.sub(s1, s2, stem, flags=flags)
            elif self.args.ignore_case:
                pattern = re.compile(re.escape(s1), re.IGNORECASE)
                stem = pattern.sub(s2, stem)
            else:
                stem = stem.replace(s1, s2)
        if hasattr(self.args, "template") and self.args.template:
            start = self.args.start if hasattr(self.args, "start") else 1
            step = self.args.step if hasattr(self.args, "step") else 1
            num = start + (index * step)
            padding = self.args.padding if hasattr(self.args, "padding") and self.args.padding else 3
            num_str = str(num).zfill(padding)
            if hasattr(self.args, "format") and self.args.format:
                fmt = self.args.format
                stem = fmt.format(template=self.args.template, number=num, number_str=num_str, original=stem, ext=ext)
            else:
                stem = f"{self.args.template}{num_str}"
        if hasattr(self.args, "prefix") and self.args.prefix:
            stem = f"{self.args.prefix}{stem}"
        if hasattr(self.args, "suffix") and self.args.suffix:
            stem = f"{stem}{self.args.suffix}"
        if hasattr(self.args, "lower") and self.args.lower:
            stem = stem.lower()
        if hasattr(self.args, "upper") and self.args.upper:
            stem = stem.upper()
        if hasattr(self.args, "title") and self.args.title:
            stem = stem.title()
        if hasattr(self.args, "snake") and self.args.snake:
            stem = re.sub(r"[\s\-]+", "_", stem).lower()
        if hasattr(self.args, "kebab") and self.args.kebab:
            stem = re.sub(r"[\s_]+", "-", stem).lower()
        if hasattr(self.args, "camel") and self.args.camel:
            words = re.split(r"[\s\-_]+", stem)
            stem = words[0].lower() + "".join(w.capitalize() for w in words[1:])
        if hasattr(self.args, "trim") and self.args.trim:
            stem = stem.strip()
        if hasattr(self.args, "collapse_spaces") and self.args.collapse_spaces:
            stem = re.sub(r"\s+", " ", stem)
        if hasattr(self.args, "spaces_to_underscores") and self.args.spaces_to_underscores:
            stem = stem.replace(" ", "_")
        if hasattr(self.args, "normalize_unicode") and self.args.normalize_unicode:
            stem = unicodedata.normalize("NFC", stem)
        if hasattr(self.args, "remove_diacritics") and self.args.remove_diacritics:
            stem = "".join(c for c in unicodedata.normalize("NFD", stem) if unicodedata.category(c) != "Mn")
        if hasattr(self.args, "ascii") and self.args.ascii:
            stem = self.transliterate_text(stem)
        if hasattr(self.args, "transliterate") and self.args.transliterate:
            stem = self.transliterate_text(stem)
        if hasattr(self.args, "sanitize") and self.args.sanitize:
            stem = re.sub(r'[<>:"/\\|?*]', "_", stem)
        if hasattr(self.args, "random") and self.args.random:
            stem = "".join(random.choices("abcdefghijklmnopqrstuvwxyz0123456789", k=8))
        if hasattr(self.args, "uuid") and self.args.uuid:
            stem = str(uuid.uuid4())
        if hasattr(self.args, "rename_by_mtime") and self.args.rename_by_mtime and original_path.exists():
            mtime = original_path.stat().st_mtime
            dt = datetime.fromtimestamp(mtime)
            fmt = (
                self.args.date_format
                if hasattr(self.args, "date_format") and self.args.date_format
                else "%Y-%m-%d_%H-%M-%S"
            )
            stem = dt.strftime(fmt)
        if hasattr(self.args, "max_length") and self.args.max_length and len(stem) > self.args.max_length:
            stem = stem[: self.args.max_length]
        if not stem.strip():
            stem = "file"
        return f"{stem}{ext if original_path.is_file() else ''}"

    def run(self) -> int:

        if hasattr(self.args, "undo") and self.args.undo:
            return self.perform_undo()
        files = list(self.walk_files())
        if not files:
            if not self.args.quiet:
                print("No files matched criteria.")
            return 0
        sort_by = getattr(self.args, "sort", "name")
        reverse = getattr(self.args, "reverse", False)
        if sort_by == "mtime":
            files.sort(key=lambda p: p.stat().st_mtime, reverse=reverse)
        elif sort_by == "size":
            files.sort(key=lambda p: p.stat().st_size if p.is_file() else 0, reverse=reverse)
        elif sort_by == "random":
            random.shuffle(files)
        elif sort_by == "natural":

            def natural_key(path: Path) -> list[Any]:

                return [int(text) if text.isdigit() else text.lower() for text in re.split(r"(\d+)", path.name)]

            files.sort(key=natural_key, reverse=reverse)
        else:
            files.sort(key=lambda p: p.name.lower(), reverse=reverse)
        renamed_count = 0
        success_ops = []
        for idx, path in enumerate(files):
            new_name = self.transform_name(path.name, path, idx)
            if new_name == path.name:
                continue
            new_path = path.parent / new_name
            if new_path.exists():
                if getattr(self.args, "overwrite", False):
                    pass
                elif getattr(self.args, "backup", False):
                    backup_path = path.parent / f"{new_path.stem}.bak{new_path.suffix}"
                    if backup_path.exists():
                        backup_path = unique_path(backup_path)
                    if not self.args.dry_run:
                        new_path.rename(backup_path)
                elif getattr(self.args, "interactive", False):
                    resp = input(f"Target {new_path} exists. Overwrite? [y/N]: ").strip().lower()
                    if resp != "y":
                        continue
                else:
                    new_path = unique_path(new_path)
            if self.args.dry_run:
                if not self.args.quiet:
                    print(f"[DRY RUN] {path} -> {new_path.name}")
                renamed_count += 1
            else:
                try:
                    path.rename(new_path)
                    if not self.args.quiet:
                        print(f"{path} -> {new_path.name}")
                    success_ops.append({"old": str(path), "new": str(new_path)})
                    renamed_count += 1
                except OSError as e:
                    if not self.args.quiet:
                        print(f"Error renaming {path}: {e}")
        if success_ops and hasattr(self.args, "log") and self.args.log:
            try:
                with open(self.args.log, "w", encoding="utf-8") as f:
                    json.dump(success_ops, f, indent=2)
            except Exception as e:
                if not self.args.quiet:
                    print(f"Failed to write log: {e}")
        if not self.args.quiet:
            print(f"\nOperation completed. {renamed_count} items processed.")
        return 0

    def perform_undo(self) -> int:

        undo_file = self.args.undo
        if not Path(undo_file).exists():
            print(f"Undo log file not found: {undo_file}")
            return 1
        try:
            with open(undo_file, "r", encoding="utf-8") as f:
                ops = json.load(f)
        except Exception as e:
            print(f"Failed to read undo log: {e}")
            return 1
        restored_count = 0
        for op in reversed(ops):
            old_p = Path(op["old"])
            new_p = Path(op["new"])
            if new_p.exists():
                try:
                    new_p.rename(old_p)
                    if not self.args.quiet:
                        print(f"Restored: {new_p} -> {old_p.name}")
                    restored_count += 1
                except OSError as e:
                    print(f"Failed to restore {new_p}: {e}")
        print(f"Undo completed. Restored {restored_count} items.")
        return 0


def main() -> int:

    parser = argparse.ArgumentParser(description="Advanced File Renamer")
    parser.add_argument("paths", nargs="*", default=["."], help="Target paths")
    parser.add_argument("-r", "--remove", metavar="STRING", help="Remove string")
    parser.add_argument("-s", "--replace", nargs=2, metavar=("STR1", "STR2"), help="Replace STR1 with STR2")
    parser.add_argument("-t", "--template", metavar="NAME", help="Rename using template")
    parser.add_argument("-E", "--regex", action="store_true", help="Treat patterns as regex")
    parser.add_argument("-i", "--ignore-case", action="store_true", help="Case-insensitive matching")
    parser.add_argument("-I", "--include", action="append", help="Include glob pattern")
    parser.add_argument("-e", "--exclude", action="append", help="Exclude glob pattern")
    parser.add_argument("-x", "--exclude-dir", action="append", help="Exclude directory pattern")
    parser.add_argument("-X", "--ext", nargs="+", help="File extension filters")
    parser.add_argument("-f", "--files-only", action="store_true", help="Process files only")
    parser.add_argument("-d", "--dirs-only", action="store_true", help="Process directories only")
    parser.add_argument("-h", "--hidden", action="store_true", default=True, help="Include hidden files")
    parser.add_argument("-n", "--no-hidden", dest="hidden", action="store_false", help="Exclude hidden files")
    parser.add_argument("-m", "--max-depth", type=int, help="Maximum recursion depth")
    parser.add_argument("-F", "--follow-symlinks", action="store_true", help="Follow symlinks")
    parser.add_argument("-o", "--overwrite", action="store_true", help="Overwrite existing files")
    parser.add_argument("-b", "--backup", action="store_true", help="Backup existing files")
    parser.add_argument("-N", "--interactive", action="store_true", help="Interactive overwrite confirmation")
    parser.add_argument("-l", "--log", help="Log renames to JSON file")
    parser.add_argument("-u", "--undo", help="Undo renames from JSON log")
    parser.add_argument("-p", "--prefix", help="Add prefix")
    parser.add_argument("-S", "--suffix", help="Add suffix")
    parser.add_argument("-L", "--lower", action="store_true", help="Convert to lowercase")
    parser.add_argument("-U", "--upper", action="store_true", help="Convert to uppercase")
    parser.add_argument("-T", "--title", action="store_true", help="Convert to title case")
    parser.add_argument("-a", "--snake", action="store_true", help="Convert to snake case")
    parser.add_argument("-k", "--kebab", action="store_true", help="Convert to kebab case")
    parser.add_argument("-c", "--camel", action="store_true", help="Convert to camel case")
    parser.add_argument("-R", "--trim", action="store_true", help="Trim whitespace")
    parser.add_argument("-C", "--collapse-spaces", action="store_true", help="Collapse multiple spaces")
    parser.add_argument("-P", "--spaces-to-underscores", action="store_true", help="Convert spaces to underscores")
    parser.add_argument("-O", "--normalize-unicode", action="store_true", help="Normalize unicode")
    parser.add_argument("-M", "--remove-diacritics", action="store_true", help="Remove diacritics")
    parser.add_argument("-A", "--ascii", action="store_true", help="Convert to ASCII")
    parser.add_argument("--transliterate", action="store_true", help="Transliterate non-English names")
    parser.add_argument("-z", "--sanitize", action="store_true", help="Sanitize illegal characters")
    parser.add_argument("-g", "--max-length", type=int, help="Truncate long names")
    parser.add_argument("-D", "--random", action="store_true", help="Rename to random string")
    parser.add_argument("--uuid", action="store_true", help="Rename to UUID")
    parser.add_argument("--date-format", help="Date format string")
    parser.add_argument("-B", "--rename-by-mtime", action="store_true", help="Rename by modification time")
    parser.add_argument("--start", type=int, default=1, help="Start number for template")
    parser.add_argument("--step", type=int, default=1, help="Step for template")
    parser.add_argument("-G", "--padding", type=int, default=3, help="Number padding")
    parser.add_argument("--format", help="Custom format string")
    parser.add_argument(
        "--sort", choices=["name", "mtime", "size", "random", "natural"], default="name", help="Sort order"
    )
    parser.add_argument("-V", "--reverse", action="store_true", help="Reverse sort order")
    parser.add_argument("-y", "--dry-run", action="store_true", help="Dry run mode")
    parser.add_argument("-v", "--verbose", action="store_true", help="Verbose output")
    parser.add_argument("-q", "--quiet", action="store_true", help="Quiet output")
    args = parser.parse_args()
    renamer = PathRenamer(args)
    try:
        return renamer.run()
    except KeyboardInterrupt:
        print("\nOperation cancelled by user.")
        return 1
    except Exception as e:
        print(f"Error: {e}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
