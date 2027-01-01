#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a text-analysis CLI ("textkit") with three subcommands — parallel word-frequency counting across text files, single-file character counting, and unique-character collection over a directory tree — writing JSON through atomic writes and degrading gracefully when nltk is absent.

## Goal
A Termux text kit. words computes word frequencies over many text files using a process pool; chars counts characters of one file (optionally with byte size); collect-chars gathers every unique character found in a directory tree into a sorted output file plus a statistics block. Word counts can also be dumped to JSON with optional metadata.

## Interface
CLI: prog "textkit", description "Unified text-analysis toolkit: word frequency, character counting, and unique-character collection.", RawDescriptionHelpFormatter, epilog examples; required subparsers (dest "command") with set_defaults(func=...) dispatching words -> cmd_words, chars -> cmd_chars, collect-chars -> cmd_collect_chars. main(argv: Sequence[str] | None = None) -> int wraps the handler: 0 on success, 130 on KeyboardInterrupt (prints "Interrupted."), 1 on RuntimeError (prints "Error: {exc}" on stderr).

- words: files nargs="*" type=Path (default: scan the cwd); -n/--top int default 50; -m/--min-count int default 1; -M/--min-length int default 3; -t/--tokenize choices (regex, alnum, nltk) default regex; -s/--stopwords-source choices (none, file, nltk) default none; -S/--stopwords-file type=Path default /sdcard/data/stopwords; -p/--per-file store_true; -f/--format choices (plain, table, one-line, json) default plain; -j/--json type=Path default None; -w/--with-metadata store_true.
- chars: file positional type=Path; -b/--bytes store_true.
- collect-chars: directory positional nargs="?" type=Path default Path(); -o/--output type=Path default chars.txt.

Public functions: rglob(root, pattern="*", skip_dirs=None) -> list[Path]; is_text_file(path: Path) -> bool; iter_text_files(root: Path) -> list[Path]; tokenize(text: str, min_length: int = 3, mode: str = "regex") -> list[str]; load_stopwords(source: str, path: Path | None) -> set[str]; _worker_word_counts(task: tuple[str, int, str, set[str]]) -> tuple[str, Counter, str | None]; _worker_collect_chars(path_str: str) -> set[str]; _resolve_files(raw: Sequence[Path]) -> list[Path]; _write_json(path: Path, counter: Counter, with_metadata: bool) -> None; _emit_aggregate(counter: Counter, args) -> None; cmd_words, cmd_chars, cmd_collect_chars(args: argparse.Namespace) -> int; build_parser() -> argparse.ArgumentParser.

Constants: TEXT_EXTS (suffix set: txt md py js json yaml yml xml html css java cpp c h hpp rs go rb php sh bash sql pl lua ts tsx jsx vue scss less log csv tsv ini cfg conf properties gradle maven cmake makefile dockerfile gitignore editorconfig eslintrc prettierrc); BINARY_EXTS (bin exe dll so o a zip tar gz jpg png gif ico pdf mp3 mp4 mov avi wmv flv mkv webm wav flac); SPECIAL_NAMES (makefile, dockerfile, gemfile, procfile, rakefile, guardfile, capfile, thorfile); token patterns: regex mode matches runs of lowercase ASCII letters, alnum mode runs of ASCII letters and digits.

## Behavior & Invariants
Text detection: a binary extension disqualifies immediately; a TEXT_EXTS suffix or a SPECIAL_NAMES basename qualifies; extensionless dotfiles qualify; other extensionless files qualify when more than 75 percent of the first 8192 bytes are printable (ASCII 32 through 126, tab, newline, or carriage return), while unreadable or empty files do not; otherwise a "text/" MIME guess decides. iter_text_files walks rglob (scandir, fnmatch against basenames, never follows symlinks, prunes .git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle), sorted, skipping directories, any path containing a dh.SKIP_DIRS component, and symlinks.

Tokenization lowercases first. regex mode keeps runs of lowercase letters; alnum mode runs of ASCII alphanumerics; nltk mode requires nltk (RuntimeError "nltk is not installed; use --tokenize regex|alnum instead"), quietly downloads the punkt tokenizer when missing, and keeps alphanumeric word_tokenize tokens. All modes drop tokens shorter than min_length. Stopwords: "none" gives an empty set; "nltk" gives the English stopword corpus (a stderr warning and an empty set when nltk is missing; a quiet download when the corpus is missing); "file" reads one lowercased word per non-empty line that does not start with a hash comment (a missing file warns and yields an empty set).

Words command: with no arguments the cwd is scanned; directories are scanned recursively; missing paths print "Warning: {item} not found; skipping."; no files at all prints "No input files found." on stderr and returns 1. Per-file counting runs in a multiprocessing.Pool of dh.MAX_WORKERS processes when MAX_WORKERS > 1 and there is more than one file (imap, order preserved), otherwise sequentially; workers read UTF-8 with errors ignored and return an OSError message as the third tuple element, printed as "Warning: could not read {path}: {err}". Aggregate mode merges the Counters, optionally writes the -j JSON, then emits: most_common ordering, a minimum-count filter (counts >= --min-count when > 1), truncated to --top; formats — plain "{word:<15} {count}" lines; a table with Rank/Word/Count/Frequency-percent columns and totals between 40-dash rules; one-line space-joined words; a JSON object with indent 2. Per-file mode prints top-N per file (plain/one-line: space-joined words; table: "{path}:" plus ranked "  {rank:<4} {word:<20} {count}" lines; json: one single-line object {path: {word: count}}); see Known Issues for -j in this mode.

JSON writing: items sorted by descending count then word; with metadata the payload is {"metadata": {total_words, unique_words, timestamp (ISO now)}, "word_counts": {...}}, otherwise the bare mapping; written via dh.atomic_write with UTF-8 and reported "Results saved to {path}".

Chars command: a missing file prints "Error: File '{path}' not found." and returns 1; symlinks and non-text files return 0 silently; prints "Number of characters in '{path}': {n}" where n is the decoded length (UTF-8 errors ignored); with -b also prints "char : {n}" and "size : {byte size}".

Collect-chars: resolves the directory and prints "Scanning directory: {root}"; with no text files prints "No text files found!" and returns 0; otherwise prints "Found {n:,} text files", "Processing files with {MAX_WORKERS} workers...", and counts characters via a Pool of MAX_WORKERS workers (or sequentially) reading each file in 8192-character chunks, printing "  Processed: {n:,} files | Unique chars so far: {m:,}" every 100 files and check-marked totals at the end. The output file contains one character per line ordered as: control characters other than tab, newline, and carriage return first (by codepoint), then ASCII 32 through 126 (space included, by codepoint), then everything else (tab, newline, CR, non-ASCII) by codepoint. Encodings in the file: newline, carriage return, and tab are written as the two-character U+005C-escaped letters n, r, and t respectively; space is written as the word SPACE; other control characters as U+005C, the letter x, and two hex digits; everything else raw. A statistics block prints total, ASCII, control, whitespace, digit, letter, and unicode (non-ASCII) counts.

nltk is optional: a module-level try/except ImportError sets _HAS_NLTK, and every nltk feature must guard on it.

## Known Issues
In per-file mode (-p) a -j/--json path was written as an empty JSON object even though the flag promises results. Fixed behavior: the JSON file must contain the computed per-file counts (a path-to-word-to-count mapping).

## Constraints
Required stdlib: argparse, collections, datetime, fnmatch, json, mimetypes, os, pathlib, re, sys, typing, multiprocessing. Third-party exactly: dh (MAX_WORKERS int pool size; SKIP_DIRS dir-basename collection; atomic_write(path, data, encoding=None) temp-plus-rename write) and nltk (optional, guarded, auto-downloads punkt and stopwords quietly). Keep the Pool-based counting pipeline with picklable task tuples, streaming character collection, the rglob skip table, and Counter-based aggregation. Shebang "#!/data/data/com.termux/files/usr/bin/env python"; "from __future__ import annotations"; full type hints.
"""

from __future__ import annotations
import argparse
from collections import Counter
from datetime import datetime
from fnmatch import fnmatchcase
import json
import mimetypes
import os
from pathlib import Path
import re
import sys
from typing import TYPE_CHECKING, Any, Sequence

from dh import MAX_WORKERS, SKIP_DIRS, atomic_write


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


try:
    import nltk
    from nltk.corpus import stopwords as _nltk_stopwords
    from nltk.tokenize import word_tokenize as _nltk_word_tokenize

    _HAS_NLTK = True
except ImportError:
    _HAS_NLTK = False
TEXT_EXTS: set[str] = {
    ".txt",
    ".md",
    ".py",
    ".js",
    ".json",
    ".yaml",
    ".yml",
    ".xml",
    ".html",
    ".css",
    ".java",
    ".cpp",
    ".c",
    ".h",
    ".hpp",
    ".rs",
    ".go",
    ".rb",
    ".php",
    ".sh",
    ".bash",
    ".sql",
    ".pl",
    ".lua",
    ".ts",
    ".tsx",
    ".jsx",
    ".vue",
    ".scss",
    ".less",
    ".log",
    ".csv",
    ".tsv",
    ".ini",
    ".cfg",
    ".conf",
    ".properties",
    ".gradle",
    ".maven",
    ".cmake",
    ".makefile",
    ".dockerfile",
    ".gitignore",
    ".editorconfig",
    ".eslintrc",
    ".prettierrc",
}
BINARY_EXTS: set[str] = {
    ".bin",
    ".exe",
    ".dll",
    ".so",
    ".o",
    ".a",
    ".zip",
    ".tar",
    ".gz",
    ".jpg",
    ".png",
    ".gif",
    ".ico",
    ".pdf",
    ".mp3",
    ".mp4",
    ".mov",
    ".avi",
    ".wmv",
    ".flv",
    ".mkv",
    ".webm",
    ".wav",
    ".flac",
}
SPECIAL_NAMES: set[str] = {
    "makefile",
    "dockerfile",
    "gemfile",
    "procfile",
    "rakefile",
    "guardfile",
    "capfile",
    "thorfile",
}


def is_text_file(path: Path) -> bool:

    suffix = path.suffix.lower()
    if suffix in BINARY_EXTS:
        return False
    if suffix in TEXT_EXTS:
        return True
    name = path.name.lower()
    if name in SPECIAL_NAMES:
        return True
    if suffix == "":
        if name.startswith("."):
            return True
        try:
            with path.open("rb") as fh:
                chunk = fh.read(8192)
        except OSError:
            return False
        if not chunk:
            return False
        printable = sum(1 for b in chunk if 32 <= b < 127 or b in (9, 10, 13))
        return printable / len(chunk) > 0.75
    mime, _ = mimetypes.guess_type(str(path))
    if mime:
        return mime.startswith("text/")
    return False


def iter_text_files(root: Path) -> list[Path]:

    out: list[Path] = []
    for entry in sorted(rglob(root, "*")):
        if entry.is_dir():
            continue
        if any(part in SKIP_DIRS for part in entry.parts):
            continue
        if entry.is_symlink():
            continue
        if is_text_file(entry):
            out.append(entry)
    return out


_WORD_RE = re.compile(r"[a-z]+")
_ALNUM_RE = re.compile(r"[a-zA-Z0-9]+")


def tokenize(text: str, min_length: int = 3, mode: str = "regex") -> list[str]:
    text = text.lower()
    if mode == "nltk":
        if not _HAS_NLTK:
            msg = "nltk is not installed; use --tokenize regex|alnum instead"
            raise RuntimeError(msg)
        try:
            nltk.data.find("tokenizers/punkt")
        except LookupError:
            nltk.download("punkt", quiet=True)
        tokens = [t for t in _nltk_word_tokenize(text) if t.isalnum()]
        return [t for t in tokens if len(t) >= min_length]
    if mode == "alnum":
        return [t for t in _ALNUM_RE.findall(text) if len(t) >= min_length]
    return [t for t in _WORD_RE.findall(text) if len(t) >= min_length]


def load_stopwords(source: str, path: Path | None) -> set[str]:

    if source == "none":
        return set()
    if source == "nltk":
        if not _HAS_NLTK:
            print("Warning: nltk not installed; no stopwords will be used.", file=sys.stderr)
            return set()
        try:
            nltk.data.find("corpora/stopwords")
        except LookupError:
            nltk.download("stopwords", quiet=True)
        return set(_nltk_stopwords.words("english"))
    if path is None or not path.exists():
        print(f"Warning: stopwords file {path!r} not found; none loaded.", file=sys.stderr)
        return set()
    words: set[str] = set()
    with path.open(errors="ignore") as fh:
        for line in fh:
            w = line.strip().lower()
            if w and not w.startswith("#"):
                words.add(w)
    return words


def _worker_word_counts(task: tuple[str, int, str, set[str]]) -> tuple[str, Counter, str | None]:

    path_str, min_length, mode, stopwords = task
    try:
        text = Path(path_str).read_text(encoding="utf-8", errors="ignore")
    except OSError as exc:
        return path_str, Counter(), str(exc)
    tokens = tokenize(text, min_length, mode)
    if stopwords:
        tokens = [t for t in tokens if t not in stopwords]
    return path_str, Counter(tokens), None


def _worker_collect_chars(path_str: str) -> set[str]:
    try:
        with open(path_str, "r", encoding="utf-8", errors="ignore") as fh:
            chars: set[str] = set()
            while True:
                chunk = fh.read(8192)
                if not chunk:
                    break
                chars.update(chunk)
            return chars
    except OSError:
        return set()


def _resolve_files(raw: Sequence[Path]) -> list[Path]:

    if not raw:
        return iter_text_files(Path.cwd())
    out: list[Path] = []
    for item in raw:
        if item.is_dir():
            out.extend(iter_text_files(item))
        elif item.is_file():
            out.append(item)
        else:
            print(f"Warning: {item} not found; skipping.", file=sys.stderr)
    return out


def _write_json(path: Path, counter: Counter, with_metadata: bool) -> None:

    sorted_items = dict(sorted(counter.items(), key=lambda kv: (-kv[1], kv[0])))
    if with_metadata:
        payload: dict[str, Any] = {
            "metadata": {
                "total_words": sum(counter.values()),
                "unique_words": len(counter),
                "timestamp": datetime.now().isoformat(),
            },
            "word_counts": sorted_items,
        }
    else:
        payload = sorted_items
    atomic_write(path, json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Results saved to {path}")


def _emit_aggregate(counter: Counter, args: argparse.Namespace) -> None:

    total_tokens = sum(counter.values())
    items = counter.most_common()
    if args.min_count > 1:
        items = [(w, c) for w, c in items if c >= args.min_count]
    items = items[: args.top]
    if args.format == "table":
        print(f"\nTop {len(items)} most frequent words:")
        print("-" * 40)
        print(f"{'Rank':<6} {'Word':<25} {'Count':<8} {'Frequency %'}")
        print("-" * 40)
        for rank, (word, count) in enumerate(items, 1):
            pct = (count / total_tokens * 100) if total_tokens else 0.0
            print(f"{rank:<6} {word:<25} {count:<8} {pct:.2f}%")
        print("-" * 40)
        print(f"Total unique words: {len(counter)}")
        print(f"Total words: {total_tokens}")
    elif args.format == "one-line":
        print(" ".join(w for w, _ in items))
    elif args.format == "json":
        print(json.dumps(dict(items), indent=2, ensure_ascii=False))
    else:
        for word, count in items:
            print(f"{word:<15} {count}")


def cmd_words(args: argparse.Namespace) -> int:

    from multiprocessing import Pool

    files = _resolve_files(args.files)
    if not files:
        print("No input files found.", file=sys.stderr)
        return 1
    stopwords = load_stopwords(args.stopwords_source, args.stopwords_file)
    tasks = [(str(p), args.min_length, args.tokenize, stopwords) for p in files]
    results: list[tuple[str, Counter, str | None]] = []
    if MAX_WORKERS > 1 and len(tasks) > 1:
        with Pool(processes=MAX_WORKERS) as pool:
            results = list(pool.imap(_worker_word_counts, tasks))
    else:
        for t in tasks:
            results.append(_worker_word_counts(t))
    for path_str, _, err in results:
        if err:
            print(f"Warning: could not read {path_str}: {err}", file=sys.stderr)
    if args.per_file:
        for path_str, counter, err in results:
            if err:
                continue
            top = counter.most_common(args.top)
            if args.format in {"one-line", "plain"}:
                print(" ".join(w for w, _ in top))
            elif args.format == "table":
                print(f"{path_str}:")
                for rank, (w, c) in enumerate(top, 1):
                    print(f"  {rank:<4} {w:<20} {c}")
            elif args.format == "json":
                print(json.dumps({path_str: dict(top)}, ensure_ascii=False))
        if args.json:
            _write_json(args.json, Counter(), with_metadata=False)
        return 0
    total: Counter = Counter()
    for _, counter, _ in results:
        total.update(counter)
    if args.json:
        _write_json(args.json, total, with_metadata=args.with_metadata)
    _emit_aggregate(total, args)
    return 0


def cmd_chars(args: argparse.Namespace) -> int:

    path: Path = args.file
    if not path.exists():
        print(f"Error: File '{path}' not found.", file=sys.stderr)
        return 1
    if path.is_symlink() or not is_text_file(path):
        return 0
    text = path.read_text(encoding="utf-8", errors="ignore")
    n_chars = len(text)
    print(f"Number of characters in '{path}': {n_chars}")
    if args.bytes:
        print(f"char : {n_chars}\nsize : {path.stat().st_size}")
    return 0


def cmd_collect_chars(args: argparse.Namespace) -> int:

    from multiprocessing import Pool

    root: Path = args.directory.resolve()
    out_path: Path = args.output
    print(f"Scanning directory: {root}")
    files = iter_text_files(root)
    if not files:
        print("No text files found!")
        return 0
    print(f"Found {len(files):,} text files")
    print(f"\nProcessing files with {MAX_WORKERS} workers...")
    unique_chars: set[str] = set()
    processed = 0
    if MAX_WORKERS > 1 and len(files) > 1:
        with Pool(processes=MAX_WORKERS) as pool:
            for chars in pool.imap(_worker_collect_chars, [str(f) for f in files]):
                unique_chars.update(chars)
                processed += 1
                if processed % 100 == 0:
                    print(f"  Processed: {processed:,} files | Unique chars so far: {len(unique_chars):,}")
    else:
        for f in files:
            unique_chars.update(_worker_collect_chars(str(f)))
            processed += 1
    print(f"\n\u2713 Processed: {processed:,} files")
    print(f"\u2713 Unique characters found: {len(unique_chars):,}")

    def sort_key(ch: str) -> tuple[int, int]:
        code = ord(ch)
        if code < 32 and code not in (9, 10, 13):
            return (0, code)
        if 32 <= code <= 126:
            return (1, code)
        if code == 32:
            return (2, code)
        return (3, code)

    ordered = sorted(unique_chars, key=sort_key)
    print(f"Saving unique characters to {out_path}...")
    with out_path.open("w", encoding="utf-8") as fh:
        for ch in ordered:
            if ch == "\n":
                fh.write("\\n\n")
            elif ch == "\r":
                fh.write("\\r\n")
            elif ch == "\t":
                fh.write("\\t\n")
            elif ch == " ":
                fh.write("SPACE\n")
            elif ord(ch) < 32:
                fh.write(f"\\x{ord(ch):02x}\n")
            else:
                fh.write(f"{ch}\n")
    print(f"\u2713 Saved to {out_path.resolve()}")
    ascii_count = sum(1 for c in unique_chars if ord(c) < 128)
    ctrl_count = sum(1 for c in unique_chars if ord(c) < 32)
    ws_count = sum(1 for c in unique_chars if c.isspace())
    digit_count = sum(1 for c in unique_chars if c.isdigit())
    alpha_count = sum(1 for c in unique_chars if c.isalpha())
    uni_count = len(unique_chars) - ascii_count
    print("\n\U0001f4ca Statistics:")
    print(f"  Total unique characters: {len(unique_chars)}")
    print(f"  ASCII characters: {ascii_count}")
    print(f"  Control characters: {ctrl_count}")
    print(f"  Whitespace characters: {ws_count}")
    print(f"  Digits: {digit_count}")
    print(f"  Letters: {alpha_count}")
    print(f"  Unicode characters: {uni_count}")
    return 0


def build_parser() -> argparse.ArgumentParser:

    parser = argparse.ArgumentParser(
        prog="textkit",
        description=(
            "Unified text-analysis toolkit: word frequency, character counting, and unique-character collection."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  textkit.py words notes.txt --top 20\n"
            "  textkit.py words --per-file --top 30 .\n"
            "  textkit.py words --json counts.json --with-metadata .\n"
            "  textkit.py chars notes.txt --bytes\n"
            "  textkit.py collect-chars ./src -o chars.txt\n"
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True)
    p_words = sub.add_parser(
        "words",
        help="Word-frequency analysis (aggregate or per-file).",
        description=(
            "Count word frequencies. With no positional arguments the current directory is scanned for text files."
        ),
    )
    p_words.add_argument("files", nargs="*", type=Path, help="Files or directories to analyze (default: cwd scan).")
    p_words.add_argument("-n", "--top", type=int, default=50, help="Max words to display (default: 50).")
    p_words.add_argument(
        "-m", "--min-count", type=int, default=1, help="Drop words seen fewer than this many times (default: 1)."
    )
    p_words.add_argument("-M", "--min-length", type=int, default=3, help="Drop tokens shorter than this (default: 3).")
    p_words.add_argument(
        "-t",
        "--tokenize",
        choices=["regex", "alnum", "nltk"],
        default="regex",
        help="Tokenization strategy (default: regex).",
    )
    p_words.add_argument(
        "-s",
        "--stopwords-source",
        choices=["none", "file", "nltk"],
        default="none",
        help="Where to load stopwords from (default: none).",
    )
    p_words.add_argument(
        "-S",
        "--stopwords-file",
        type=Path,
        default=Path("/sdcard/data/stopwords"),
        help="Path used when --stopwords-source=file.",
    )
    p_words.add_argument("-p", "--per-file", action="store_true", help="Print top-N per file instead of aggregating.")
    p_words.add_argument(
        "-f",
        "--format",
        choices=["plain", "table", "one-line", "json"],
        default="plain",
        help="Output format for aggregate mode (default: plain).",
    )
    p_words.add_argument("-j", "--json", type=Path, default=None, help="Also write results to this JSON file.")
    p_words.add_argument("-w", "--with-metadata", action="store_true", help="Wrap JSON output with a metadata block.")
    p_words.set_defaults(func=cmd_words)
    p_chars = sub.add_parser(
        "chars",
        help="Character count of a single file.",
        description="Count characters (and optionally bytes) of a file.",
    )
    p_chars.add_argument("file", type=Path, help="Input file.")
    p_chars.add_argument(
        "-b", "--bytes", action="store_true", help="Also print the file size in bytes (charcount.py behavior)."
    )
    p_chars.set_defaults(func=cmd_chars)
    p_cc = sub.add_parser(
        "collect-chars",
        help="Collect unique characters across a directory tree.",
        description="Scan text files and write their unique characters to a file.",
    )
    p_cc.add_argument(
        "directory", nargs="?", type=Path, default=Path(), help="Directory to scan (default: current directory)."
    )
    p_cc.add_argument("-o", "--output", type=Path, default=Path("chars.txt"), help="Output file (default: chars.txt).")
    p_cc.set_defaults(func=cmd_collect_chars)
    return parser


def main(argv: Sequence[str] | None = None) -> int:

    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except KeyboardInterrupt:
        print("\nInterrupted.", file=sys.stderr)
        return 130
    except RuntimeError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
