#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI tool that bulk-renames HTML files to normalized filenames derived from each file's title tag, with optional tree-sitter parsing, non-Latin transliteration, and an 8-process pool.

## Goal
Given one or more filesystem paths (default: current directory), recursively discover .html/.htm files, extract each file's title, convert the title into a safe lowercase filename, and rename the file in place. Designed for Termux/Android: it never follows symlinks, skips heavy directories (.git, __pycache__, node_modules, venvs, caches, build, dist, IDE dirs), caps file size at 50 MiB, and prints a banner, progress lines, and a final summary to stdout. Output is purely the renames plus console logging via loguru (stderr at INFO, plus a daily rotating file log at DEBUG).

## Interface
Module-level API:
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: recursive file/dir listing built on os.scandir. Matches entry names against pattern with fnmatch syntax; silently returns nothing on OSError; skips symlinked files and directories entirely; skips directory names present in the skip_dirs set (default _RGLIB_SKIP_DIRS). Patterns containing a slash delegate to Path.rglob.
- process_file_task(path: Path) -> ProcessingResult: constructs a fresh processor per call (picklable entry point for multiprocessing) and processes one file.
- main() -> None: paths = argv[1:] or ["."]; runs the app. No argparse.
Dataclasses:
- HtmlFile(path: Path, title: str | None = None, new_name: str | None = None, renamed: bool = False, error: str | None = None)
- ProcessingResult(path: Path, original_name: str, new_name: str | None, title: str | None, success: bool, error: str | None = None, duration: float = 0.0)
Classes (static-method based unless noted):
- LanguageTransliterator: detect_script(text: str) -> str (lru_cache 1024), transliterate(text: str) -> str, transliterate_smart(text: str) -> str.
- TreeSitterParser: __init__, _init_parser, parse(content: bytes) -> parse tree or None; attribute available: bool.
- HtmlTitleExtractor: __init__, extract_title(path: Path) -> str | None, _extract_with_tree_sitter(html_content: str) -> str | None, _query_tree_for_title(tree) -> str | None, _extract_with_regex(html_content: str) -> str | None, _decode_html_entities(text: str) -> str.
- FilenameNormalizer: normalize(title: str, extension: str = ".html") -> str, ensure_unique(filename: Path, existing_files: set[Path]) -> Path; class attrs PUNCTUATION_PATTERN, SPACE_PATTERN, UNDERSCORE_PATTERN, DASH_PATTERN, LEADING_TRAILING_PATTERN, RESERVED_NAMES (con, prn, aux, nul, com1..com9, lpt1..lpt9).
- HtmlFileProcessor: __init__ (owns a title extractor and an existing-names set), process_file(path: Path) -> ProcessingResult.
- FileDiscovery: discover_files(paths: list[str]) -> list[Path], _discover_in_directory(directory: Path) -> list[Path]; class attr SKIP_DIRS.
- HtmlRenamerApp(paths: list[str] | None = None): run() -> None, _print_summary() -> None.
Constants: SUPPORTED_EXTENSIONS = {".html", ".htm"}; WORKERS = 8; CHUNK_SIZE = 8192; MAX_FILE_SIZE = 52428800; MIN_TITLE_LENGTH = 2; MAX_FILENAME_LENGTH = 200; _RGLIB_SKIP_DIRS (the large skip set above); PERSIAN_MAP, ARABIC_MAP, CYRILLIC_MAP, GREEK_MAP, CHINESE_MAP (per-script Latin transliteration tables, letters to ASCII approximations, diacritics to empty); TRANSLITERATION_MAPS = the five maps in that order; availability flags TREE_SITTER_AVAILABLE, UNIDECODE_AVAILABLE, REGEX_AVAILABLE set by guarded imports.
CLI: no flags; positional paths only. Exit code is always 0 (main returns None and the guard raises SystemExit(main())).

## Behavior and Invariants
Logging: remove default loguru sink; add a colorized stderr sink at INFO with timestamp, level, name:function:line format; add a file sink named rename_html_by_title_YYYYMMDD.log at DEBUG with 500 MB rotation, 10 days retention, zip compression, backtrace and diagnose enabled.
Script detection: count characters per Unicode block (Arabic 0600-06FF, Cyrillic 0400-04FF, Greek 0370-03FF, CJK 4E00-9FFF, Hangul AC00-D7AF, Hiragana+Katakana combined as japanese, Hebrew, Devanagari). Empty text returns "english"; if no block matches return "english"; otherwise return the majority script when it exceeds half the text length, else "mixed".
Transliteration: if unidecode is importable, transliterate is unidecode(text); otherwise apply every transliteration map sequentially, then NFKD-normalize and drop combining marks. transliterate_smart returns text unchanged when detect_script says "english", else transliterate.
Title extraction: read the whole file as UTF-8 with errors ignored; any read error logs and yields no title. Prefer tree-sitter when its parser is available and initialized: parse UTF-8 bytes, recursively search for a tag_name node containing "title", and take the first "text" sibling decoded and stripped. Fall back to regex: search for title open/close tags case-insensitively across lines, strip any nested markup, decode HTML entities (html.unescape), and accept only titles of at least MIN_TITLE_LENGTH characters. Parser init: obtain the HTML language from tspack.get_language("html"), falling back to constructing a Language from tree_sitter_html.language(); on any failure mark the parser unavailable and log a warning, so regex extraction still works.
Filename normalization: transliterate the title, lowercase, trim; replace every character that is not a word character, whitespace, or hyphen with a space; collapse whitespace runs to one space; convert spaces to underscores; collapse underscore and hyphen runs; strip leading and trailing whitespace, underscores, and hyphens; collapse any remaining runs of mixed hyphens and underscores to a single underscore. If the result equals a reserved Windows name case-insensitively, prefix an underscore. Truncate to MAX_FILENAME_LENGTH minus the extension length, then strip trailing underscores and hyphens; if empty use "page". Append the extension (the source file's own suffix, e.g. ".html"). ensure_unique: if the candidate is not in existing_files return it; else try stem_1, stem_2, ... with the same suffix until free.
Per-file processing: reject missing paths ("File not found: ..."), non-files ("Not a file: ..."), and files over MAX_FILE_SIZE ("File too large: N bytes") as failed results. No valid title yields failure with error "No valid title found in HTML". If the normalized name equals the current name, return success with error "Filename already matches title" (counted as skipped, no rename). Otherwise uniquify the target against the processor's used-name set, rename with Path.rename, record the new name, and return success; rename failures become failed results with "Rename failed: ..." and any unexpected exception is logged and returned as a failed result. Every result carries its wall-clock duration.
Discovery: resolve each input path; missing paths log a warning and are skipped; a single file is accepted directly when its lowercased suffix is supported; directories are scanned concurrently with a ThreadPoolExecutor of 4 workers, each walking with rglob, excluding any path containing a SKIP_DIRS component and any symlink, keeping supported suffixes case-insensitively. Results are deduplicated preserving first occurrence and returned sorted. Workers never share state.
Run flow: print a 70-character banner, the target paths, the discovered file count with thousands separators, and the worker count; then a multiprocessing.Pool of WORKERS processes files via apply_async, collecting each result with a 60-second timeout (retrieval errors are logged and that file is dropped from results); print "Progress: i/N files" every 10 files and on the last one. Summary prints totals: processed, successful, renamed (new_name differs from original_name), skipped (successful minus renamed), failed, total and average duration; up to 10 renamed files sorted by longest duration with old name, new name, and title; then every failed file with its error.

## Constraints
Stdlib only plus these pinned third parties: loguru (required, configured as above), tspack (tree-sitter language bridge used only for get_language("html")), tree_sitter and tree_sitter_html (optional, import-guarded, lazily imported inside parser init), unidecode (optional, import-guarded), regex (optional, import-guarded, tracked only as a flag). Required stdlib modules: dataclasses, datetime, fnmatch, functools, html, os, pathlib, re, sys, typing, unicodedata, concurrent.futures, multiprocessing. Shebang must be #!/data/data/com.termux/files/usr/bin/env python. Do not add a future annotations import; annotations use builtin generics and PEP 604 unions directly, so target Python 3.10+. Keep the os.scandir walk strategy (no pathlib rglob except for slashed patterns), the static-method class design, per-task processor construction for multiprocessing picklability, and dataclass result records. Discovery must remain symlink-averse and case-insensitive on extensions; renames stay within the file's own directory.

## Known Issues
- Uniqueness bookkeeping is broken as historically shipped: used names were stored as strings while ensure_unique compared Path objects, so the membership test never matched and no _N suffixes were generated. The correct behavior (specified above) is that ensure_unique must receive and maintain a set of Path objects so collisions within a worker actually get suffixes.
- Because each pool worker builds its own processor, collision detection cannot span processes; cross-worker duplicates remain possible and are accepted behavior.
- The regex module import is tracked in a flag but never used for matching; only the stdlib re module performs regex work.
- The HtmlFile dataclass is declared but not used by the processing pipeline; keep it as public API for compatibility.
"""

from dataclasses import dataclass
from datetime import datetime
from fnmatch import fnmatchcase
from functools import lru_cache
import html
import os
from pathlib import Path
import re
import sys
from typing import Any, List, Set
import unicodedata

from loguru import logger
import tspack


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
    import tree_sitter  # noqa: F401

    TREE_SITTER_AVAILABLE = True
except ImportError:
    TREE_SITTER_AVAILABLE = False

try:
    from unidecode import unidecode

    UNIDECODE_AVAILABLE = True
except ImportError:
    UNIDECODE_AVAILABLE = False

try:
    import regex

    REGEX_AVAILABLE = True
except ImportError:
    REGEX_AVAILABLE = False
    regex = re

# Constants
SUPPORTED_EXTENSIONS: set[str] = {".html", ".htm"}
WORKERS: int = 8
CHUNK_SIZE: int = 8192
MAX_FILE_SIZE: int = 50 * 1024 * 1024
MIN_TITLE_LENGTH: int = 2
MAX_FILENAME_LENGTH: int = 200

logger.remove()
logger.add(
    sys.stderr,
    format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - <level>{message}</level>",
    level="INFO",
    colorize=True,
)
logger.add(
    "rename_html_by_title_{time:YYYYMMDD}.log",
    rotation="500 MB",
    retention="10 days",
    compression="zip",
    format="{time:YYYY-MM-DD HH:mm:ss} | {level: <8} | {name}:{function}:{line} - {message}",
    level="DEBUG",
    backtrace=True,
    diagnose=True,
)

PERSIAN_MAP: dict[str, str] = {
    "ا": "a",
    "ب": "b",
    "پ": "p",
    "ت": "t",
    "ث": "s",
    "ج": "j",
    "چ": "ch",
    "ح": "h",
    "خ": "kh",
    "د": "d",
    "ذ": "z",
    "ر": "r",
    "ز": "z",
    "ژ": "zh",
    "س": "s",
    "ش": "sh",
    "ص": "s",
    "ض": "z",
    "ط": "t",
    "ظ": "z",
    "ع": "a",
    "غ": "gh",
    "ف": "f",
    "ق": "q",
    "ک": "k",
    "گ": "g",
    "ل": "l",
    "م": "m",
    "ن": "n",
    "و": "o",
    "ه": "h",
    "ی": "i",
    "ء": "",
    "ة": "e",
    "َ": "",
    "ِ": "",
    "ُ": "",
    "ّ": "",
    "ْ": "",
    "ً": "",
    "ٌ": "",
    "ٍ": "",
}

ARABIC_MAP: dict[str, str] = {
    "ا": "a",
    "ب": "b",
    "ت": "t",
    "ث": "th",
    "ج": "j",
    "ح": "h",
    "خ": "kh",
    "د": "d",
    "ذ": "dh",
    "ر": "r",
    "ز": "z",
    "س": "s",
    "ش": "sh",
    "ص": "s",
    "ض": "d",
    "ط": "t",
    "ظ": "z",
    "ع": "a",
    "غ": "gh",
    "ف": "f",
    "ق": "q",
    "ك": "k",
    "ل": "l",
    "م": "m",
    "ن": "n",
    "ه": "h",
    "و": "w",
    "ي": "i",
    "أ": "a",
    "إ": "i",
    "آ": "aa",
    "ؤ": "u",
    "ئ": "i",
    "ة": "a",
}

CYRILLIC_MAP: dict[str, str] = {
    "а": "a",
    "б": "b",
    "в": "v",
    "г": "g",
    "д": "d",
    "е": "e",
    "ё": "yo",
    "ж": "zh",
    "з": "z",
    "и": "i",
    "й": "y",
    "к": "k",
    "л": "l",
    "м": "m",
    "н": "n",
    "о": "o",
    "п": "p",
    "р": "r",
    "с": "s",
    "т": "t",
    "у": "u",
    "ф": "f",
    "х": "h",
    "ц": "ts",
    "ч": "ch",
    "ш": "sh",
    "щ": "sch",
    "ъ": "",
    "ы": "y",
    "ь": "",
    "э": "e",
    "ю": "yu",
    "я": "ya",
    "А": "a",
    "Б": "b",
    "В": "v",
    "Г": "g",
    "Д": "d",
    "Е": "e",
    "Ё": "yo",
    "Ж": "zh",
    "З": "z",
    "И": "i",
    "Й": "y",
    "К": "k",
    "Л": "l",
    "М": "m",
    "Н": "n",
    "О": "o",
    "П": "p",
    "Р": "r",
    "С": "s",
    "Т": "t",
    "У": "u",
    "Ф": "f",
    "Х": "h",
    "Ц": "ts",
    "Ч": "ch",
    "Ш": "sh",
    "Щ": "sch",
    "Ъ": "",
    "Ы": "y",
    "Ь": "",
    "Э": "e",
    "Ю": "yu",
    "Я": "ya",
}

GREEK_MAP: dict[str, str] = {
    "α": "a",
    "β": "b",
    "γ": "g",
    "δ": "d",
    "ε": "e",
    "ζ": "z",
    "η": "h",
    "θ": "th",
    "ι": "i",
    "κ": "k",
    "λ": "l",
    "μ": "m",
    "ν": "n",
    "ξ": "x",
    "ο": "o",
    "π": "p",
    "ρ": "r",
    "σ": "s",
    "τ": "t",
    "υ": "u",
    "φ": "ph",
    "χ": "ch",
    "ψ": "ps",
    "ω": "o",
    "Α": "a",
    "Β": "b",
    "Γ": "g",
    "Δ": "d",
    "Ε": "e",
    "Ζ": "z",
    "Η": "h",
    "Θ": "th",
    "Ι": "i",
    "Κ": "k",
    "Λ": "l",
    "Μ": "m",
    "Ν": "n",
    "Ξ": "x",
    "Ο": "o",
    "Π": "p",
    "Ρ": "r",
    "Σ": "s",
    "Τ": "t",
    "Υ": "u",
    "Φ": "ph",
    "Χ": "ch",
    "Ψ": "ps",
    "Ω": "o",
}

CHINESE_MAP: dict[str, str] = {
    "中": "zhong",
    "国": "guo",
    "人": "ren",
    "大": "da",
    "小": "xiao",
    "文": "wen",
    "字": "zi",
    "日": "ri",
    "月": "yue",
    "年": "nian",
    "天": "tian",
    "地": "di",
    "水": "shui",
    "火": "huo",
    "木": "mu",
}

TRANSLITERATION_MAPS: list[dict[str, str]] = [PERSIAN_MAP, ARABIC_MAP, CYRILLIC_MAP, GREEK_MAP, CHINESE_MAP]


@dataclass
class HtmlFile:
    path: Path
    title: str | None = None
    new_name: str | None = None
    renamed: bool = False
    error: str | None = None


@dataclass
class ProcessingResult:
    path: Path
    original_name: str
    new_name: str | None
    title: str | None
    success: bool
    error: str | None = None
    duration: float = 0.0


class LanguageTransliterator:
    @staticmethod
    @lru_cache(maxsize=1024)
    def detect_script(text: str) -> str:
        if not text:
            return "english"

        persian_count: int = sum(1 for c in text if "\u0600" <= c <= "\u06ff")
        cyrillic_count: int = sum(1 for c in text if "\u0400" <= c <= "\u04ff")
        greek_count: int = sum(1 for c in text if "\u0370" <= c <= "\u03ff")
        chinese_count: int = sum(1 for c in text if "\u4e00" <= c <= "\u9fff")
        hangul_count: int = sum(1 for c in text if "\uac00" <= c <= "\ud7af")
        hiragana_count: int = sum(1 for c in text if "\u3040" <= c <= "\u309f")
        katakana_count: int = sum(1 for c in text if "\u30a0" <= c <= "\u30ff")
        hebrew_count: int = sum(1 for c in text if "\u0590" <= c <= "\u05ff")
        devanagari_count: int = sum(1 for c in text if "\u0900" <= c <= "\u097f")

        total: int = len(text)
        script_counts: dict[str, int] = {
            "persian": persian_count,
            "cyrillic": cyrillic_count,
            "greek": greek_count,
            "chinese": chinese_count,
            "hangul": hangul_count,
            "japanese": hiragana_count + katakana_count,
            "hebrew": hebrew_count,
            "devanagari": devanagari_count,
        }

        if not any(script_counts.values()):
            return "english"

        primary_script: str = max(script_counts, key=script_counts.get)
        primary_count: int = script_counts[primary_script]

        if primary_count / total > 0.5:
            return primary_script
        return "mixed"

    @staticmethod
    def transliterate(text: str) -> str:
        if not text:
            return text

        if UNIDECODE_AVAILABLE:
            return unidecode(text)

        result: str = text
        for char_map in TRANSLITERATION_MAPS:
            for non_english, english in char_map.items():
                result = result.replace(non_english, english)

        result = unicodedata.normalize("NFKD", result)
        result = "".join(c for c in result if unicodedata.category(c) != "Mn")
        return result

    @staticmethod
    def transliterate_smart(text: str) -> str:
        if not text:
            return text

        script: str = LanguageTransliterator.detect_script(text)
        if script == "english":
            return text

        return LanguageTransliterator.transliterate(text)


class HtmlTitleExtractor:
    def __init__(self) -> None:
        self.parser: TreeSitterParser | None = TreeSitterParser() if TREE_SITTER_AVAILABLE else None

    def extract_title(self, path: Path) -> str | None:
        try:
            with open(path, "r", encoding="utf-8", errors="ignore") as f:
                content: str = f.read()
        except Exception as e:
            logger.error(f"Failed to read {path}: {e}")
            return None

        if self.parser and self.parser.available:
            title: str | None = self._extract_with_tree_sitter(content)
            if title:
                return title

        return self._extract_with_regex(content)

    def _extract_with_tree_sitter(self, html_content: str) -> str | None:
        try:
            if self.parser and hasattr(self.parser, "parse"):
                tree = self.parser.parse(html_content.encode("utf-8"))
                if tree:
                    return self._query_tree_for_title(tree)
        except Exception as e:
            logger.debug(f"Tree-sitter extraction failed: {e}")

        return None

    def _query_tree_for_title(self, tree: Any) -> str | None:
        try:

            def traverse(node: Any) -> str | None:
                if hasattr(node, "type") and node.type == "tag_name":
                    if hasattr(node, "text") and b"title" in node.text:
                        parent = node.parent if hasattr(node, "parent") else None
                        if parent:
                            children = parent.children if hasattr(parent, "children") else []
                            for child in children:
                                if hasattr(child, "type") and child.type == "text":
                                    if hasattr(child, "text"):
                                        text = child.text
                                        if isinstance(text, bytes):
                                            return text.decode("utf-8").strip()
                                        return str(text).strip()

                if hasattr(node, "children"):
                    for child in node.children:
                        result = traverse(child)
                        if result:
                            return result

                return None

            return traverse(tree.root_node) if hasattr(tree, "root_node") else None
        except Exception as e:
            logger.debug(f"Tree query failed: {e}")
            return None

    @staticmethod
    def _extract_with_regex(html_content: str) -> str | None:
        patterns: list[str] = [r"<title[^>]*>(.*?)</title>", r"<TITLE[^>]*>(.*?)</TITLE>", r"<Title[^>]*>(.*?)</Title>"]

        for pattern in patterns:
            match = re.search(pattern, html_content, re.IGNORECASE | re.DOTALL)
            if match:
                title: str = match.group(1).strip()
                title = re.sub(r"<[^>]+>", "", title)
                title = HtmlTitleExtractor._decode_html_entities(title)
                if title and len(title) >= MIN_TITLE_LENGTH:
                    return title

        return None

    @staticmethod
    def _decode_html_entities(text: str) -> str:

        return html.unescape(text)


class TreeSitterParser:
    def __init__(self) -> None:
        self.available: bool = TREE_SITTER_AVAILABLE
        self.parser: Any | None = None
        if self.available:
            try:
                self._init_parser()
            except Exception as e:
                logger.warning(f"Tree-sitter init failed: {e}")
                self.available = False

    def _init_parser(self) -> None:
        from tree_sitter import Language, Parser
        import tree_sitter_html

        try:
            try:
                language = tspack.get_language("html")
            except (ImportError, LookupError):
                language = Language(tree_sitter_html.language())

            self.parser = Parser(language)
        except Exception as e:
            logger.debug(f"Could not initialize tree-sitter parser: {e}")
            self.available = False

    def parse(self, content: bytes) -> Any | None:
        if self.parser:
            return self.parser.parse(content)
        return None


class FilenameNormalizer:
    PUNCTUATION_PATTERN: re.Pattern = re.compile(r"[^\w\s-]", re.UNICODE)
    SPACE_PATTERN: re.Pattern = re.compile(r"\s+")
    UNDERSCORE_PATTERN: re.Pattern = re.compile(r"_+")
    DASH_PATTERN: re.Pattern = re.compile(r"-+")
    LEADING_TRAILING_PATTERN: re.Pattern = re.compile(r"^[\s_-]+|[\s_-]+$")
    RESERVED_NAMES: set[str] = {
        "con",
        "prn",
        "aux",
        "nul",
        "com1",
        "com2",
        "com3",
        "com4",
        "com5",
        "com6",
        "com7",
        "com8",
        "com9",
        "lpt1",
        "lpt2",
        "lpt3",
        "lpt4",
        "lpt5",
        "lpt6",
        "lpt7",
        "lpt8",
        "lpt9",
    }

    @staticmethod
    def normalize(title: str, extension: str = ".html") -> str:
        if not title:
            return f"unnamed{extension}"

        text: str = LanguageTransliterator.transliterate_smart(title)
        text = text.lower()
        text = text.strip()
        text = FilenameNormalizer.PUNCTUATION_PATTERN.sub(" ", text)
        text = FilenameNormalizer.SPACE_PATTERN.sub(" ", text)
        text = text.replace(" ", "_")
        text = FilenameNormalizer.UNDERSCORE_PATTERN.sub("_", text)
        text = FilenameNormalizer.DASH_PATTERN.sub("-", text)
        text = FilenameNormalizer.LEADING_TRAILING_PATTERN.sub("", text)
        text = re.sub(r"[-_]{2,}", "_", text)

        if text.lower() in FilenameNormalizer.RESERVED_NAMES:
            text = f"_{text}"

        max_name_length: int = MAX_FILENAME_LENGTH - len(extension)
        if len(text) > max_name_length:
            text = text[:max_name_length].rstrip("_-")

        if not text:
            text = "page"

        return f"{text}{extension}"

    @staticmethod
    def ensure_unique(filename: Path, existing_files: set[Path]) -> Path:
        if filename not in existing_files:
            return filename

        stem: str = filename.stem
        suffix: str = filename.suffix
        counter: int = 1

        while True:
            new_filename: Path = filename.parent / f"{stem}_{counter}{suffix}"
            if new_filename not in existing_files:
                return new_filename
            counter += 1


class HtmlFileProcessor:
    def __init__(self) -> None:
        self.title_extractor: HtmlTitleExtractor = HtmlTitleExtractor()
        self.existing_names: set[str] = set()

    def process_file(self, path: Path) -> ProcessingResult:
        start_time: datetime = datetime.now()
        original_name: str = path.name

        try:
            if not path.exists():
                return ProcessingResult(
                    path=path,
                    original_name=original_name,
                    new_name=None,
                    title=None,
                    success=False,
                    error=f"File not found: {path}",
                    duration=(datetime.now() - start_time).total_seconds(),
                )

            if not path.is_file():
                return ProcessingResult(
                    path=path,
                    original_name=original_name,
                    new_name=None,
                    title=None,
                    success=False,
                    error=f"Not a file: {path}",
                    duration=(datetime.now() - start_time).total_seconds(),
                )

            if path.stat().st_size > MAX_FILE_SIZE:
                return ProcessingResult(
                    path=path,
                    original_name=original_name,
                    new_name=None,
                    title=None,
                    success=False,
                    error=f"File too large: {path.stat().st_size} bytes",
                    duration=(datetime.now() - start_time).total_seconds(),
                )

            title: str | None = self.title_extractor.extract_title(path)
            if not title:
                return ProcessingResult(
                    path=path,
                    original_name=original_name,
                    new_name=None,
                    title=None,
                    success=False,
                    error="No valid title found in HTML",
                    duration=(datetime.now() - start_time).total_seconds(),
                )

            new_name: str = FilenameNormalizer.normalize(title, path.suffix)
            if new_name == original_name:
                return ProcessingResult(
                    path=path,
                    original_name=original_name,
                    new_name=new_name,
                    title=title,
                    success=True,
                    error="Filename already matches title",
                    duration=(datetime.now() - start_time).total_seconds(),
                )

            new_path: Path = path.parent / new_name
            new_path = FilenameNormalizer.ensure_unique(new_path, self.existing_names)

            try:
                path.rename(new_path)
                self.existing_names.add(str(new_path))
                logger.debug(f"Renamed: {original_name} -> {new_path.name}")

                return ProcessingResult(
                    path=new_path,
                    original_name=original_name,
                    new_name=new_path.name,
                    title=title,
                    success=True,
                    duration=(datetime.now() - start_time).total_seconds(),
                )
            except Exception as e:
                return ProcessingResult(
                    path=path,
                    original_name=original_name,
                    new_name=new_name,
                    title=title,
                    success=False,
                    error=f"Rename failed: {e}",
                    duration=(datetime.now() - start_time).total_seconds(),
                )

        except Exception as e:
            logger.error(f"Unexpected error processing {path}: {e}")
            return ProcessingResult(
                path=path,
                original_name=original_name,
                new_name=None,
                title=None,
                success=False,
                error=str(e),
                duration=(datetime.now() - start_time).total_seconds(),
            )


class FileDiscovery:
    SKIP_DIRS: set[str] = {
        ".git",
        ".svn",
        "__pycache__",
        "node_modules",
        ".venv",
        "venv",
        ".env",
        ".egg-info",
        "dist",
        "build",
        ".idea",
        ".vscode",
        ".pytest_cache",
        ".tox",
        ".coverage",
        ".mypy_cache",
        "target",
        "out",
        "bin",
        ".gradle",
        ".next",
        ".cache",
    }

    @staticmethod
    def discover_files(paths: list[str]) -> list[Path]:
        from concurrent.futures import ThreadPoolExecutor

        discovered: list[Path] = []
        seen: set[Path] = set()

        with ThreadPoolExecutor(max_workers=4) as executor:
            futures = []
            for path_str in paths:
                path: Path = Path(path_str).resolve()
                if not path.exists():
                    logger.warning(f"Path not found: {path}")
                    continue

                if path.is_file():
                    if path.suffix.lower() in SUPPORTED_EXTENSIONS:
                        discovered.append(path)
                else:
                    futures.append(executor.submit(FileDiscovery._discover_in_directory, path))

            for future in futures:
                try:
                    discovered.extend(future.result())
                except Exception as e:
                    logger.error(f"Error during file discovery: {e}")

        unique_files: list[Path] = []
        for f in discovered:
            if f not in seen:
                unique_files.append(f)
                seen.add(f)

        return sorted(unique_files)

    @staticmethod
    def _discover_in_directory(directory: Path) -> list[Path]:
        files: list[Path] = []
        try:
            for item in rglob(directory, "*"):
                if any(part in FileDiscovery.SKIP_DIRS for part in item.parts):
                    continue
                if item.is_symlink():
                    continue
                if item.is_file() and item.suffix.lower() in SUPPORTED_EXTENSIONS:
                    files.append(item)
        except Exception as e:
            logger.error(f"Error discovering files in {directory}: {e}")

        return files


def process_file_task(path: Path) -> ProcessingResult:
    processor: HtmlFileProcessor = HtmlFileProcessor()
    return processor.process_file(path)


class HtmlRenamerApp:
    def __init__(self, paths: list[str] | None = None) -> None:
        self.paths: list[str] = paths or ["."]
        self.results: list[ProcessingResult] = []

    def run(self) -> None:
        from multiprocessing import Pool

        print("=" * 70)
        print("HTML File Renamer (by Title Tag)")
        print("=" * 70)
        print(f"Discovering HTML files in: {', '.join(self.paths)}")

        files: list[Path] = FileDiscovery.discover_files(self.paths)
        if not files:
            logger.warning("No HTML files found")
            return

        print(f"Found {len(files):,} HTML files")
        print(f"Processing with {WORKERS} workers...")

        with Pool(WORKERS) as pool:
            async_results = []
            for path in files:
                result = pool.apply_async(process_file_task, (path,))
                async_results.append(result)

            for i, async_result in enumerate(async_results, 1):
                try:
                    result: ProcessingResult = async_result.get(timeout=60)
                    self.results.append(result)
                    if i % 10 == 0 or i == len(async_results):
                        print(f"Progress: {i}/{len(async_results)} files")
                except Exception as e:
                    logger.error(f"Error retrieving result: {e}")

        self._print_summary()

    def _print_summary(self) -> None:
        print("=" * 70)
        print("SUMMARY")
        print("=" * 70)

        successful: int = sum(1 for r in self.results if r.success)
        failed: int = len(self.results) - successful
        renamed: int = sum(1 for r in self.results if r.new_name and r.new_name != r.original_name)
        skipped: int = successful - renamed
        total_duration: float = sum(r.duration for r in self.results)

        print(f"Total files processed: {len(self.results)}")
        print(f"  ✓ Successful: {successful}")
        print(f"    - Renamed: {renamed}")
        print(f"    - Skipped: {skipped}")
        print(f"  ✗ Failed: {failed}")
        print(f"Total processing time: {total_duration:.2f}s")

        if total_duration > 0:
            print(f"Average time per file: {total_duration / len(self.results):.3f}s")

        if renamed > 0:
            print(f"\n✓ Successfully renamed files ({renamed}):")
            for result in sorted(self.results, key=lambda r: r.duration, reverse=True)[:10]:
                if result.new_name and result.new_name != result.original_name:
                    print(f"  '{result.original_name:40}' -> '{result.new_name}'")
                    print(f"    Title: {result.title}")

        if failed > 0:
            print(f"\n✗ Failed files ({failed}):")
            for result in self.results:
                if not result.success:
                    print(f"  {result.original_name}: {result.error}")

        print("=" * 70)


def main() -> None:
    paths: list[str] = sys.argv[1:] if len(sys.argv) > 1 else ["."]
    app: HtmlRenamerApp = HtmlRenamerApp(paths)
    app.run()


if __name__ == "__main__":
    raise SystemExit(main())
