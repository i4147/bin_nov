#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement renametools.py, a Termux file and directory renaming toolkit (prog renamekit) with six subcommands: lowercase, images, clean-names, jscss, suggest-names, and pnr, all preview-first with explicit apply flags and collision-safe renames.

## Goal
Normalize filenames and, in narrow cases, file contents under user-supplied paths (default: current directory): lowercasing names or extensions, appending image dimensions to image filenames, stripping junk tags and common affixes from media filenames, removing query strings from js/css names and references, suggesting better names for Python scripts from their docstrings, and generic remove/replace/numbered-template renaming. Every destructive action is guarded by a dry-run flag or an apply flag, and no rename may overwrite an existing file. Exit codes: 0 success (including dry runs and "nothing found" in most subcommands), 1 when a subcommand failed partially (images with failures) or found no candidates (clean-names, suggest-names), 130 on interrupt, 1 for unexpected exceptions.

## Interface
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: scandir walk, never follows symlinks, skips heavy dirs (default _RGLIB_SKIP_DIRS), fnmatchcase matching, slash patterns delegate to Path.rglob.
- iter_paths(paths: Sequence[Path], *, recursive: bool = True, include_dirs: bool = False, suffixes: Optional[set[str]] = None) -> Iterator[Path]: expands file roots directly and directory roots via rglob or one-level glob, deduplicates, skips symlinks, filters files by lowercased suffix set when given, includes directories only when include_dirs, returns a sorted iterator.
- unique_path(target: Path) -> Path: returns target when free, otherwise target stem suffixed with underscore and an increasing integer before the extension.
- safe_rename(src: Path, dst: Path, *, dry_run: bool, verbose: bool = True) -> bool: resolves collisions via unique_path, prints "[DRY RUN] src -> dst" and returns True in dry-run mode, performs Path.rename, prints a check-mark success line when verbose, prints a cross-mark failure to stderr and returns False on OSError.
- NameSuggestion dataclass: path: Path, current_name: str, has_meaning: bool = False, suggestion: Optional[str] = None, error: Optional[str] = None, renamed: bool = False.
- SourceAnalyzer(path: Path): reads utf-8 with errors ignored (read failure raises RuntimeError "Failed to read PATH: ...") and parses the AST (syntax failure leaves tree None); methods module_docstring() (ast.get_docstring of the module), argparse_epilog() (regex over the raw source for an epilog assignment whose value is a quoted string, capturing the quoted content), main_docstring() (docstring of the first function named main), purpose() (module docstring, else epilog, else main docstring), is_meaningful_name() (stem length at least 3, not one of main/run/test/script/app, not a one-or-two character lowercase alphanumeric stem), suggest_name() (lowercase alphabetic words from the purpose; words longer than 3 characters excluding the stopwords this/that/from/with/for/the/and/or/are/is joined up to 3 by underscores, else the first 2 words joined, else None).
- cmd_lowercase, cmd_images, cmd_clean_names, cmd_jscss, cmd_suggest_names, cmd_pnr (argparse.Namespace -> int); _add_paths(parser) adds the shared positional paths (nargs "*", type Path, default [Path.cwd()]); build_parser() -> argparse.ArgumentParser; main(argv: Optional[Sequence[str]] = None) -> int.
- Constants: IMAGE_SUFFIXES (.jpg, .jpeg, .png, .bmp, .tiff, .gif, .webp); DIM_IN_NAME (a digits-x-digits pattern); DEFAULT_JUNK_PATTERNS (case-insensitive word-boundary matches for Outcast, an S followed by two digits, 720p, 1080p, BluRay, x264, plus the literal -REWARD_HI); DEFAULT_MEDIA_SUFFIXES (.srt, .mkv, .mp4, .avi); query-stripping regexes for extensions with trailing query-or-fragment, question-mark key-value tokens, and js/css references inside text; _MEANINGLESS_STEMS and _STOP_WORDS as above; SKIP_PARTS (.git).

## CLI contract
prog "renamekit"; top-level -v/--verbose enables debug logging. Subparsers dest "command" required. lowercase: shared paths, --target {name, ext, content} default name, -r/--recursive (store_true with default True, so recursive is on by default), --no-recursive (store_false), --dry-run, --workers int default 8 (accepted, unused). images: shared paths, --root (Path, default ".") which is what is actually scanned, --separator default "_", --dry-run, --workers int default 8. clean-names: shared paths, -r/--recursive, --write (apply; default is dry-run), --pattern append default list(DEFAULT_JUNK_PATTERNS), --workers suppressed. jscss: shared paths, --query-style {any, param} default any, --also-html, --dry-run, --workers suppressed. suggest-names: shared paths, -w/--write (apply), --workers default 8. pnr: --root (Path, default cwd), a required mutually exclusive group -r/--remove STR, -s/--replace taking two values A B, -t/--template NAME, plus --dry-run, --recursive, --workers suppressed.

## Behavior & Invariants
- lowercase by name: collects files and directories (include_dirs) sorted deepest-first so children rename before parents; already-lowercase names are skipped (noted when verbose); collisions get unique_path suffixes. By ext: files only, skipping extensionless files and already-lowercase extensions, using with_suffix. By content: operates only on the exact paths given (never a walk); non-files warn to stderr; reads utf-8, lowercases the whole text, and writes back in place unless unchanged; dry-run prints "[DRY RUN] Would lowercase content: path". Every variant ends with "Renamed/Would rename N item(s)." and returns 0.
- images: scans --root recursively for IMAGE_SUFFIXES files; none prints "[WARN] No images found." and returns 0; prints "[SCAN] Found N image file(s) under ROOT". Each file is processed in a ProcessPoolExecutor (max_workers = --workers): files whose stem already contains a dimensions pattern are skipped ("Already has dimensions in name"); dimensions come from cv2.imread (width, height from the image shape); unreadable images fail with "Failed to read image"; the new name is stem + separator + WxH + suffix; an existing target fails with "Target filename already exists: name"; dry-run reports "[DRY RUN] old -> new"; success renames and reports "old -> new (WxH)". Results print check marks, "⊘ SKIP name: reason" for dimension-skips, and "✗ FAIL name: reason" to stderr for failures; a 40-dash separator precedes "[SUMMARY] Renamed: X | Skipped: Y | Failed: Z | Total: N"; return 0 only when no failures.
- clean-names: gathers media-suffix files; none prints "No matching files found." and returns 1. Computes the common prefix and common suffix of all filenames, reduces each name to its middle part, strips the junk patterns (case-insensitive, collapsed dot runs, trimmed of dots and spaces), and builds the new name as the stem's first dot-separated segment, a dot, the cleaned middle, and the original suffix; collapse repeated dots; unchanged names are skipped. Prints "OLD: x   ->   NEW: y" per change; with --write the header is "Preview & APPLY:" and renames happen (existing targets print "  SKIPPED (exists)"), otherwise the header announces the preview and the footer says "Dry-run only. Use --apply to rename."; with --write the footer counts "Renamed up to N file(s).". Always returns 0.
- jscss: for each walked file with a .js or .css suffix, strip the query per --query-style: "any" removes everything from a question mark or hash that follows the extension at the end of the name; "param" removes question-mark key-value tokens anywhere in the name; collisions go through unique_path; renames honor --dry-run. With --also-html, files with .html/.htm/.js suffixes have their text rewritten so every js/css reference keeps only its path portion (query and fragment dropped); changed files print "✓ Updated HTML: path" or the dry-run equivalent. Ends with "Processed N filename(s)." and returns 0.
- suggest-names: collects .py files; none prints "No Python files found." and returns 1. Analysis runs in a ProcessPoolExecutor over workers; each file either has a meaningful name or receives a suggestion (read/parse failures become per-file errors). With -w/--write, files without meaningful names and with a suggestion are renamed to suggestion.py beside the original (self-renames skipped; existing targets become errors "Target already exists: name"; OSError becomes "Rename failed: ..."). Prints a 78-char bordered summary (Mode APPLY or DRY RUN, Total files, Meaningful, Unnamed, Errors, Renamed), then an UNNAMED FILES section listing each file relative to the current directory with its current stem, suggestion or "(none)", and its error or a renamed confirmation, then a FILES WITH ERRORS section. Returns 0.
- pnr: prints "DRY RUN MODE — no changes will be made." before working in dry-run. Remove: for each entry under --root (top level, recursing into directories when --recursive) that is not a symlink and has no .git path part, delete every occurrence of STR from the name; a result that would be blank warns instead of renaming; existing targets get unique_path. Replace: same walk substituting A with B (blank results warn). Template: only regular files (excluding the running script's own name), numbered prefix + zero-padded sequence (width 1 to 4 digits by count) + original suffix, applied in sorted order, recursing into subdirectories when --recursive. Permission errors on a directory print "Permission denied: path" to stderr and stop that branch. Ends with "Operation complete. N item(s) affected." and returns 0.
- main configures loguru (stderr sink, level DEBUG with -v else INFO, format "LEVEL: message"), dispatches via a command-name map, converts KeyboardInterrupt to "Operation cancelled by user." on stderr with exit 130, and logs unexpected exceptions with a traceback and returns 1.

## Constraints
Stdlib: argparse, ast, dataclasses, fnmatch, os, pathlib, re, shutil, sys, typing; concurrent.futures imported lazily inside images and suggest-names. Third parties as used: loguru required (logging in main); opencv-python (cv2) required for the images subcommand, imported lazily inside the dimension reader. Style musts: shebang exactly #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations; module docstring documents the subcommands and the original-script mapping; main guard raising SystemExit with main's value. Unicode symbols in output (check mark, cross mark, skip circle, warning, page, cross emoji) are part of the output contract. Safety invariant: renames never overwrite; every subcommand has an explicit preview/apply gate.

## Known Issues
- The cv2 availability guard is dead code: the import precedes the try/except, so a missing opencv-python raises ImportError instead of the intended RuntimeError message "opencv-python (cv2) is required for the 'images' subcommand."; the corrected behavior must test the import and raise or report that message cleanly.
- clean-names' --pattern help claims it overrides the defaults, but because it is an append argument with a non-empty default, user patterns are added to the defaults; keep that additive behavior or change the default to empty so the documented override holds.
- The images subcommand accepts the shared positional paths argument but ignores it, scanning only --root; keep the documented --root behavior and note the positional is accepted for interface uniformity.
- The module docstring mentions tqdm progress bars for images, but no tqdm usage exists in the code; progress output is the plain per-file lines described above and tqdm need not be implemented.
"""

from __future__ import annotations
import argparse
import ast
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
import os
from pathlib import Path
import re
import shutil
import sys
from typing import Iterable, Iterator, Optional, Sequence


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


def iter_paths(
    paths: Sequence[Path], *, recursive: bool = True, include_dirs: bool = False, suffixes: Optional[set[str]] = None
) -> Iterator[Path]:
    seen: set[Path] = set()
    out: list[Path] = []
    for root in paths:
        root = Path(root)
        if root.is_file():
            candidates = [root]
        elif root.is_dir():
            candidates = list(rglob(root, "*") if recursive else root.glob("*"))
        else:
            continue
        for p in candidates:
            if p in seen:
                continue
            if p.is_symlink():
                continue
            if p.is_file():
                if suffixes is not None and p.suffix.lower() not in suffixes:
                    continue
            elif p.is_dir():
                if not include_dirs:
                    continue
            else:
                continue
            seen.add(p)
            out.append(p)
    return iter(sorted(out))


def unique_path(target: Path) -> Path:
    if not target.exists():
        return target
    stem, suffix = target.stem, target.suffix
    parent = target.parent
    i = 1
    while True:
        candidate = parent / f"{stem}_{i}{suffix}"
        if not candidate.exists():
            return candidate
        i += 1


def safe_rename(src: Path, dst: Path, *, dry_run: bool, verbose: bool = True) -> bool:
    if dst.exists() and dst != src:
        dst = unique_path(dst)
    if dry_run:
        if verbose:
            print(f"[DRY RUN] {src} -> {dst}")
        return True
    try:
        src.rename(dst)
    except OSError as e:
        print(f"✗ Failed to rename {src}: {e}", file=sys.stderr)
        return False
    if verbose:
        print(f"✓ {src.name} -> {dst.name}")
    return True


def _common_prefix(strings: Sequence[str]) -> str:
    if not strings:
        return ""
    return os.path.commonprefix(list(strings))


def _common_suffix(strings: Sequence[str]) -> str:
    return _common_prefix([s[::-1] for s in strings])[::-1]


def _lowercase_name(paths: Sequence[Path], *, recursive: bool, dry_run: bool, verbose: bool) -> int:
    items = list(iter_paths(paths, recursive=recursive, include_dirs=True))
    items.sort(key=lambda p: len(p.parts), reverse=True)
    count = 0
    for p in items:
        lower = p.name.lower()
        if lower == p.name:
            if verbose:
                print(f"Skipping {p.name}: already lowercase.")
            continue
        target = p.with_name(lower)
        if target.exists() and target != p:
            target = unique_path(target)
        if safe_rename(p, target, dry_run=dry_run, verbose=verbose):
            count += 1
    return count


def _lowercase_ext(paths: Sequence[Path], *, recursive: bool, dry_run: bool, verbose: bool) -> int:
    count = 0
    for p in iter_paths(paths, recursive=recursive):
        ext = p.suffix[1:]
        if not ext or ext == ext.lower():
            continue
        new_suffix = "." + ext.lower()
        target = p.with_suffix(new_suffix)
        if safe_rename(p, target, dry_run=dry_run, verbose=verbose):
            count += 1
    return count


def _lowercase_content(paths: Sequence[Path], *, dry_run: bool, verbose: bool) -> int:
    count = 0
    for p in paths:
        p = Path(p)
        if not p.is_file():
            print(f"⚠️  {p} is not a file; skipping.", file=sys.stderr)
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except OSError as e:
            print(f"✗ {p}: {e}", file=sys.stderr)
            continue
        lowered = text.lower()
        if lowered == text:
            if verbose:
                print(f"Skipping {p}: already lowercase.")
            continue
        if dry_run:
            print(f"[DRY RUN] Would lowercase content: {p}")
        else:
            p.write_text(lowered, encoding="utf-8")
            if verbose:
                print(f"✓ Lowercased content: {p}")
        count += 1
    return count


def cmd_lowercase(args: argparse.Namespace) -> int:
    if args.target == "content":
        n = _lowercase_content(args.paths, dry_run=args.dry_run, verbose=True)
    elif args.target == "ext":
        n = _lowercase_ext(args.paths, recursive=args.recursive, dry_run=args.dry_run, verbose=True)
    else:  # name
        n = _lowercase_name(args.paths, recursive=args.recursive, dry_run=args.dry_run, verbose=args.verbose)
    verb = "Would rename" if args.dry_run else "Renamed"
    print(f"\n{verb} {n} item(s).")
    return 0


IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp", ".tiff", ".gif", ".webp"}
DIM_IN_NAME = re.compile(r"\d+[xX]\d+")


def _image_dimensions(path: Path) -> Optional[tuple[int, int]]:
    import cv2

    try:
        pass
    except ImportError:
        raise RuntimeError("opencv-python (cv2) is required for the 'images' subcommand.")
    img = cv2.imread(str(path))
    if img is None:
        return None
    h, w = img.shape[:2]
    return w, h


def _rename_image(args: tuple[Path, str, bool]) -> tuple[Path, bool, str]:
    path, separator, dry_run = args
    if DIM_IN_NAME.search(path.stem):
        return (path, False, "Already has dimensions in name")
    try:
        dims = _image_dimensions(path)
    except RuntimeError as e:
        return (path, False, str(e))
    if dims is None:
        return (path, False, "Failed to read image")
    w, h = dims
    new_name = f"{path.stem}{separator}{w}x{h}{path.suffix}"
    target = path.with_name(new_name)
    if target.exists() and target != path:
        return (path, False, f"Target filename already exists: {new_name}")
    if dry_run:
        return (path, True, f"[DRY RUN] {path.name} -> {new_name}")
    try:
        path.rename(target)
    except OSError as e:
        return (path, False, f"Rename failed: {e}")
    return (target, True, f"{path.name} -> {new_name} ({w}x{h})")


def cmd_images(args: argparse.Namespace) -> int:
    from concurrent.futures import ProcessPoolExecutor

    root = args.root.resolve()
    files = list(iter_paths([root], recursive=True, suffixes=IMAGE_SUFFIXES))
    if not files:
        print("[WARN] No images found.")
        return 0
    print(f"[SCAN] Found {len(files)} image file(s) under {root}")
    tasks = [(f, args.separator, args.dry_run) for f in files]

    renamed = skipped = failed = 0
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for path, ok, msg in pool.map(_rename_image, tasks):
            if ok:
                renamed += 1
                print(f"✓ {msg}")
            elif "Already has dimensions" in msg:
                skipped += 1
                print(f"⊘ SKIP {path.name}: {msg}")
            else:
                failed += 1
                print(f"✗ FAIL {path.name}: {msg}", file=sys.stderr)

    print("-" * 40)
    print(f"[SUMMARY] Renamed: {renamed} | Skipped: {skipped} | Failed: {failed} | Total: {len(files)}")
    return 0 if failed == 0 else 1


DEFAULT_JUNK_PATTERNS = (
    r"\bOutcast\b",
    r"\bS\d{2}\b",
    r"\b720p\b",
    r"\b1080p\b",
    r"\bBluRay\b",
    r"\bx264\b",
    "-REWARD_HI",
)
DEFAULT_MEDIA_SUFFIXES = {".srt", ".mkv", ".mp4", ".avi"}


def _strip_junk(name: str, patterns: Sequence[re.Pattern[str]]) -> str:
    for pat in patterns:
        name = pat.sub("", name)
    return re.sub(r"\.+", ".", name).strip(". ")


def cmd_clean_names(args: argparse.Namespace) -> int:
    patterns = [re.compile(p, re.IGNORECASE) for p in args.pattern]
    files = list(iter_paths(args.paths, recursive=args.recursive, suffixes=DEFAULT_MEDIA_SUFFIXES))
    if not files:
        print("No matching files found.")
        return 1

    names = [f.name for f in files]
    prefix = _common_prefix(names)
    suffix = _common_suffix(names)

    if args.write:
        print("Preview & APPLY:")
    else:
        print("Preview (dry-run; use --apply to rename):")

    changed = 0
    for f in files:
        original = f.name
        middle = original[len(prefix) : len(original) - len(suffix)] if suffix else original[len(prefix) :]
        middle = _strip_junk(middle, patterns)
        new_name = f"{f.stem.split('.')[0]}.{middle}{f.suffix}"
        new_name = re.sub(r"\.+", ".", new_name)
        if new_name == original:
            continue
        print(f"OLD: {original}   ->   NEW: {new_name}")
        changed += 1
        if args.write:
            target = f.with_name(new_name)
            if target.exists():
                print(f"  SKIPPED (exists): {new_name}")
                continue
            safe_rename(f, target, dry_run=False, verbose=False)

    if not args.write:
        print("\nDry-run only. Use --apply to rename.")
    else:
        print(f"\nRenamed up to {changed} file(s).")
    return 0


_QUERY_ANY_RE = re.compile(r"(\.(?:js|css))([?#].*)?$", re.IGNORECASE)
_QUERY_PARAM_RE = re.compile(r"\?[a-zA-Z0-9_-]+=[^\"'\s>]+", re.IGNORECASE)
_JS_CSS_REF_RE = re.compile(r"\b([^\s<>\"']*?\.(?:js|css))([?#][^\s<>\"']*)?\b", re.IGNORECASE)


def _strip_query(name: str, style: str) -> str:
    if style == "param":
        return _QUERY_PARAM_RE.sub("", name)
    return _QUERY_ANY_RE.sub(r"\1", name)


def _strip_query_in_html(text: str) -> str:
    return _JS_CSS_REF_RE.sub(lambda m: m.group(1), text)


def cmd_jscss(args: argparse.Namespace) -> int:
    renamed = 0
    for path in iter_paths(args.paths, recursive=True):
        if path.suffix.lower() in {".js", ".css"}:
            new_name = _strip_query(path.name, args.query_style)
            if new_name != path.name:
                target = path.with_name(new_name)
                if target.exists():
                    target = unique_path(target)
                if safe_rename(path, target, dry_run=args.dry_run):
                    renamed += 1

        if args.also_html and path.suffix.lower() in {".html", ".htm", ".js"}:
            try:
                text = path.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            new_text = _strip_query_in_html(text)
            if new_text == text:
                continue
            if args.dry_run:
                print(f"[DRY RUN] Would update HTML: {path}")
            else:
                path.write_text(new_text, encoding="utf-8")
                print(f"✓ Updated HTML: {path}")

    print(f"\nProcessed {renamed} filename(s).")
    return 0


_MEANINGLESS_STEMS = {"main", "run", "test", "script", "app"}
_STOP_WORDS = {"this", "that", "from", "with", "for", "the", "and", "or", "are", "is"}
_EPILOG_RE = re.compile(r"epilog\s*=\s*[\\'\"]([^\\'\"]+)[\\'\"]", re.IGNORECASE)


@dataclass
class NameSuggestion:
    path: Path
    current_name: str
    has_meaning: bool = False
    suggestion: Optional[str] = None
    error: Optional[str] = None
    renamed: bool = False


class SourceAnalyzer:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.tree: Optional[ast.Module] = None
        self.content = ""
        try:
            self.content = path.read_text(encoding="utf-8", errors="ignore")
            self.tree = ast.parse(self.content)
        except SyntaxError:
            self.tree = None
        except OSError as e:
            raise RuntimeError(f"Failed to read {path}: {e}") from e

    def module_docstring(self) -> Optional[str]:
        return ast.get_docstring(self.tree) if self.tree else None

    def argparse_epilog(self) -> Optional[str]:
        m = _EPILOG_RE.search(self.content)
        return m.group(1) if m else None

    def main_docstring(self) -> Optional[str]:
        if not self.tree:
            return None
        for node in ast.walk(self.tree):
            if isinstance(node, ast.FunctionDef) and node.name == "main":
                return ast.get_docstring(node)
        return None

    def purpose(self) -> Optional[str]:
        return self.module_docstring() or self.argparse_epilog() or self.main_docstring()

    def is_meaningful_name(self) -> bool:
        stem = self.path.stem
        if len(stem) < 3 or stem in _MEANINGLESS_STEMS:
            return False
        return not re.match(r"^[a-z0-9]{1,2}$", stem)

    def suggest_name(self) -> Optional[str]:
        purpose = self.purpose()
        if not purpose:
            return None
        words = re.findall(r"\b[a-z][a-z0-9]*\b", purpose.lower())
        if not words:
            return None
        filtered = [w for w in words if len(w) > 3 and w not in _STOP_WORDS]
        if filtered:
            return "_".join(filtered[:3])
        return "_".join(words[:2]) if len(words) >= 2 else None


def _analyze(path: Path) -> NameSuggestion:
    s = NameSuggestion(path=path, current_name=path.stem)
    try:
        analyzer = SourceAnalyzer(path)
        s.has_meaning = analyzer.is_meaningful_name()
        if not s.has_meaning:
            s.suggestion = analyzer.suggest_name()
    except RuntimeError as e:
        s.error = str(e)
    return s


def cmd_suggest_names(args: argparse.Namespace) -> int:
    from concurrent.futures import ProcessPoolExecutor

    py_files = list(iter_paths(args.paths, recursive=True, suffixes={".py"}))
    if not py_files:
        print("No Python files found.")
        return 1

    cwd = Path.cwd()
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        results = list(pool.map(_analyze, py_files))

    if args.write:
        for s in results:
            if s.has_meaning or not s.suggestion:
                continue
            target = s.path.parent / f"{s.suggestion}.py"
            if target == s.path:
                continue
            if target.exists():
                s.error = f"Target already exists: {target.name}"
                continue
            try:
                s.path.rename(target)
                s.renamed = True
            except OSError as e:
                s.error = f"Rename failed: {e}"

    meaningful = sum(1 for s in results if s.has_meaning)
    unnamed = sum(1 for s in results if not s.has_meaning)
    errors = sum(1 for s in results if s.error)
    renames = sum(1 for s in results if s.renamed)

    print("=" * 78)
    print(f"  Mode: {'APPLY' if args.write else 'DRY RUN'}")
    print(f"  Total files: {len(results)} | Meaningful: {meaningful} | Unnamed: {unnamed}")
    print(f"  Errors: {errors} | Renamed: {renames}")
    print("=" * 78)

    if unnamed:
        print("\nUNNAMED FILES:")
        for s in results:
            if s.has_meaning:
                continue
            try:
                rel = s.path.relative_to(cwd)
            except ValueError:
                rel = s.path
            print(f"  📄 {rel}")
            print(f"     Current: {s.current_name}")
            print(f"     Suggest: {s.suggestion or '(none)'}")
            if s.error:
                print(f"     Error:   {s.error}")
            elif s.renamed:
                print(f"     ✓ Renamed to: {s.suggestion}")

    if errors:
        print("\nFILES WITH ERRORS:")
        for s in results:
            if s.error:
                print(f"  ❌ {s.path}: {s.error}")
    return 0


SKIP_PARTS = {".git"}


def _is_skippable(p: Path) -> bool:
    if p.is_symlink():
        return True
    return any(part in SKIP_PARTS for part in p.parts)


def _pnr_remove(root: Path, needle: str, *, dry_run: bool, recursive: bool) -> int:
    count = 0
    try:
        entries = list(root.iterdir())
    except PermissionError:
        print(f"Permission denied: {root}", file=sys.stderr)
        return 0
    for entry in entries:
        if _is_skippable(entry):
            continue
        if needle in entry.name:
            new_name = entry.name.replace(needle, "")
            if not new_name.strip():
                print(f"Warning: removing '{needle}' makes '{entry.name}' empty")
            else:
                target = root / new_name
                if target.exists():
                    target = unique_path(target)
                if safe_rename(entry, target, dry_run=dry_run):
                    count += 1
        if recursive and entry.is_dir():
            count += _pnr_remove(entry, needle, dry_run=dry_run, recursive=True)
    return count


def _pnr_replace(root: Path, old: str, new: str, *, dry_run: bool, recursive: bool) -> int:
    count = 0
    try:
        entries = list(root.iterdir())
    except PermissionError:
        print(f"Permission denied: {root}", file=sys.stderr)
        return 0
    for entry in entries:
        if _is_skippable(entry):
            continue
        if old in entry.name:
            new_name = entry.name.replace(old, new)
            if not new_name.strip():
                print(f"Warning: replacement makes '{entry.name}' empty")
            else:
                target = root / new_name
                if target.exists():
                    target = unique_path(target)
                if safe_rename(entry, target, dry_run=dry_run):
                    count += 1
        if recursive and entry.is_dir():
            count += _pnr_replace(entry, old, new, dry_run=dry_run, recursive=True)
    return count


def _pnr_template(root: Path, prefix: str, *, dry_run: bool, recursive: bool) -> int:
    count = 0
    try:
        files = [p for p in root.iterdir() if p.is_file() and not _is_skippable(p) and p.name != Path(__file__).name]
    except PermissionError:
        print(f"Permission denied: {root}", file=sys.stderr)
        return 0

    if files:
        n = len(files)
        width = 1 if n < 10 else 2 if n < 100 else 3 if n < 1000 else 4
        for i, f in enumerate(sorted(files), 1):
            new_name = f"{prefix}{str(i).zfill(width)}{f.suffix}"
            if new_name == f.name:
                continue
            target = root / new_name
            if target.exists():
                target = unique_path(target)
            if safe_rename(f, target, dry_run=dry_run):
                count += 1

    if recursive:
        try:
            subdirs = [d for d in root.iterdir() if d.is_dir() and not _is_skippable(d)]
        except PermissionError:
            return count
        for d in subdirs:
            count += _pnr_template(d, prefix, dry_run=dry_run, recursive=True)
    return count


def cmd_pnr(args: argparse.Namespace) -> int:
    root = args.root.resolve()
    if args.dry_run:
        print("DRY RUN MODE — no changes will be made.\n")
    if args.remove is not None:
        n = _pnr_remove(root, args.remove, dry_run=args.dry_run, recursive=args.recursive)
    elif args.replace is not None:
        old, new = args.replace
        n = _pnr_replace(root, old, new, dry_run=args.dry_run, recursive=args.recursive)
    else:  # template
        n = _pnr_template(root, args.template, dry_run=args.dry_run, recursive=args.recursive)
    print(f"\nOperation complete. {n} item(s) affected.")
    return 0


def _add_paths(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "paths", nargs="*", type=Path, default=[Path.cwd()], help="Files or directories (default: current directory)."
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="renamekit",
        description=("Unified renamer / normalizer: lowercase, images, clean-names, jscss, suggest-names, pnr."),
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="Enable debug logging.")
    sub = parser.add_subparsers(dest="command", required=True)

    lc = sub.add_parser("lowercase", help="Lowercase names, extensions, or file content.")
    _add_paths(lc)
    lc.add_argument(
        "--target", choices=["name", "ext", "content"], default="name", help="What to lowercase (default: name)."
    )
    lc.add_argument(
        "-r", "--recursive", action="store_true", default=True, help="Recurse into subdirectories (default)."
    )
    lc.add_argument("--no-recursive", dest="recursive", action="store_false", help="Only operate on top-level entries.")
    lc.add_argument("--dry-run", action="store_true", help="Preview only.")
    lc.add_argument("--workers", type=int, default=8, help="Accepted for uniformity; unused by this subcommand.")

    im = sub.add_parser("images", help="Rename image files to include WxH dimensions.")
    _add_paths(im)
    im.add_argument("--root", type=Path, default=Path("."), help="Root directory to scan (default: current).")
    im.add_argument("--separator", default="_", help="Separator between name and dimensions (default: _).")
    im.add_argument("--dry-run", action="store_true", help="Preview only.")
    im.add_argument("--workers", type=int, default=8, help="Worker processes (default: 8).")

    cn = sub.add_parser("clean-names", help="Strip common prefix/suffix and junk patterns from media files.")
    _add_paths(cn)
    cn.add_argument("-r", "--recursive", action="store_true", help="Recurse into subdirectories.")
    cn.add_argument("--write", action="store_true", help="Actually rename (default: dry-run).")
    cn.add_argument(
        "--pattern",
        action="append",
        default=list(DEFAULT_JUNK_PATTERNS),
        help="Regex of junk to strip (repeatable; overrides defaults).",
    )
    cn.add_argument("--workers", type=int, default=8, help=argparse.SUPPRESS)

    js = sub.add_parser("jscss", help="Normalize .js/.css filenames and optionally HTML content.")
    _add_paths(js)
    js.add_argument(
        "--query-style",
        choices=["any", "param"],
        default="any",
        help=("'any' strips everything after ? or # (default); 'param' strips only ?key=value patterns."),
    )
    js.add_argument("--also-html", action="store_true", help="Also rewrite .html/.js content.")
    js.add_argument("--dry-run", action="store_true", help="Preview only.")
    js.add_argument("--workers", type=int, default=8, help=argparse.SUPPRESS)

    sn = sub.add_parser("suggest-names", help="Suggest meaningful names for .py files from their docstrings.")
    _add_paths(sn)
    sn.add_argument("-w", "--write", action="store_true", help="Rename files in place.")
    sn.add_argument("--workers", type=int, default=8, help="Worker processes (default: 8).")

    pnr = sub.add_parser("pnr", help="Remove / replace / template-number names.")
    group = pnr.add_mutually_exclusive_group(required=True)
    group.add_argument("-r", "--remove", metavar="STR", help="Remove STR from names.")
    group.add_argument("-s", "--replace", nargs=2, metavar=("A", "B"), help="Replace A with B in names.")
    group.add_argument("-t", "--template", metavar="NAME", help="Rename files to NAME + sequential number.")
    pnr.add_argument("--dry-run", action="store_true", help="Preview only.")
    pnr.add_argument("--recursive", action="store_true", help="Recurse into subdirectories.")
    pnr.add_argument("--root", type=Path, default=Path.cwd(), help="Directory to operate on (default: cwd).")
    pnr.add_argument("--workers", type=int, default=8, help=argparse.SUPPRESS)

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    from loguru import logger

    parser = build_parser()
    args = parser.parse_args(argv)
    logger.remove()
    logger.add(sys.stderr, level="DEBUG" if getattr(args, "verbose", False) else "INFO", format="{level}: {message}")
    dispatch = {
        "lowercase": cmd_lowercase,
        "images": cmd_images,
        "clean-names": cmd_clean_names,
        "jscss": cmd_jscss,
        "suggest-names": cmd_suggest_names,
        "pnr": cmd_pnr,
    }
    try:
        return dispatch[args.command](args)
    except KeyboardInterrupt:
        print("\nOperation cancelled by user.", file=sys.stderr)
        return 130
    except Exception as e:  # noqa: BLE001
        logger.exception("Unexpected error: {}", e)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
