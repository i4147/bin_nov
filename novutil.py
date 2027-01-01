#!/data/data/com.termux/files/usr/bin/env python
"""novutil — the shared toolbox for the bin_nov scripts.

One stdlib-only file replacing the former out-of-tree local modules (dh,
fastwalk, tspack, ...) for everything these scripts actually use.  Names and
call shapes are kept compatible, so switching a script is a one-line import
change with no behavioural surprises.  Heavy stdlib modules (subprocess,
hashlib, json, tempfile, multiprocessing, tree_sitter, ...) are imported
lazily inside the functions that need them, keeping `import novutil` fast —
which matters on linux where a thousand small CLI tools start this way.

Layout
------
    tables        SKIP_DIRS, STDLIB, *_EXT, MIME2EXT, PKG_MAPPING, SHEBANG_MAP
    walker        Walker / get_files / get_dirs / get_pyfiles / ... (os.scandir)
    atomic I/O    atomic_write and friends (safe on /sdcard FUSE too)
    binary sniff  is_binary / is_binary_string / is_text_file
    formatting    fsz / gsz / format_time / unique_path / clean_fname
    subprocess    runcmd / rrs
    colors        cprint / cstr / colored / rainbow (plain ANSI, no deps)
    parallel      mpf / Outcome / values / failures (fork-based, linux-tuned)
    tree-sitter   get_parser / get_language (lazy bridge to PyPI packages)
"""

from __future__ import annotations
import builtins
import contextlib
import fnmatch
import functools
import keyword
import os
from pathlib import Path
import re
import stat as _stat
import string
import sys
import time


__version__ = "1.0.0"

# ---------------------------------------------------------------------------
# constants and tables
# ---------------------------------------------------------------------------
MAX_WORKERS: int = 4  # conservative default pool size for phones
CHUNK_SIZE: int = 32768  # sniff/read block size
THRESHOLD: int = 2_097_152  # 2 MiB: "large file" cutoff
PROTOCOLS: set[str] = {"http", "https"}
DEFAULT_ALPHABET: str = string.ascii_letters + string.digits
SDCARD: str = "/sdcard"
EMULATED: str = "/storage/emulated/0"

BOLD: str = "\x1b[1m"
DIM: str = "\x1b[2m"
RED: str = "\x1b[31m"
GREEN: str = "\x1b[32m"
YELLOW: str = "\x1b[33m"
BLUE: str = "\x1b[34m"
CYAN: str = "\x1b[36m"
RESET: str = "\x1b[0m"

#: directories never worth descending into
SKIP_DIRS: frozenset[str] = frozenset({
    ".cache",
    ".git",
    ".hg",
    ".idea",
    ".mypy_cache",
    ".nox",
    ".pytest_cache",
    ".ropeproject",
    ".ruff_cache",
    ".svn",
    ".tox",
    ".vscode",
    "__pycache__",
})

#: the stdlib, always in sync with the running interpreter
STDLIB: frozenset[str] = frozenset(sys.stdlib_module_names)

#: python keywords, soft keywords, builtins and the two convention names
PY_KEYWORDS: frozenset[str] = frozenset([*keyword.kwlist, *keyword.softkwlist, *dir(builtins), "self", "cls"])

#: triple-quote delimiters (kept for the older scripts that imported these)
DOC_TH1: str = '"""'  # editor: """
DOC_TH2: str = "'''"  # editor: '''

#: known-binary filename suffixes (content sniff is the final arbiter anyway)
BINARY_EXT: frozenset[str] = frozenset([
    ".7z",
    ".a",
    ".apk",
    ".arj",
    ".bin",
    ".bz2",
    ".cab",
    ".class",
    ".cmo",
    ".cmx",
    ".core",
    ".crate",
    ".dat",
    ".deb",
    ".dmg",
    ".dll",
    ".doc",
    ".docx",
    ".dylib",
    ".eot",
    ".elf",
    ".exe",
    ".flac",
    ".flv",
    ".gif",
    ".gz",
    ".gzip",
    ".iso",
    ".jar",
    ".jpeg",
    ".jpg",
    ".ko",
    ".lha",
    ".lz",
    ".lz4",
    ".lzma",
    ".lzo",
    ".m4a",
    ".m4v",
    ".mid",
    ".midi",
    ".mkv",
    ".mo",
    ".mov",
    ".mp3",
    ".mp4",
    ".mpeg",
    ".mpg",
    ".msi",
    ".o",
    ".odp",
    ".ods",
    ".odt",
    ".ogg",
    ".ogv",
    ".opus",
    ".pdf",
    ".ppt",
    ".pptx",
    ".psd",
    ".pyc",
    ".pyd",
    ".pyo",
    ".pyz",
    ".rar",
    ".rm",
    ".rpm",
    ".so",
    ".tar",
    ".tgz",
    ".tbz",
    ".tbz2",
    ".ttf",
    ".txz",
    ".voc",
    ".wasm",
    ".wav",
    ".webm",
    ".webp",
    ".wma",
    ".wmv",
    ".woff",
    ".woff2",
    ".xar",
    ".xz",
    ".z",
    ".zip",
    ".zst",
    ".zstd",
])
BIN_EXT: frozenset[str] = BINARY_EXT  # legacy alias

#: suffixes that are plain text for sure
TEXT_EXT: frozenset[str] = frozenset([
    ".cfg",
    ".conf",
    ".config",
    ".csv",
    ".editorconfig",
    ".gitattributes",
    ".gitignore",
    ".gitmodules",
    ".htm",
    ".html",
    ".in",
    ".ini",
    ".js",
    ".json",
    ".jsonc",
    ".log",
    ".lock",
    ".markdown",
    ".md",
    ".mjs",
    ".properties",
    ".py",
    ".pyi",
    ".rst",
    ".scss",
    ".sh",
    ".tex",
    ".text",
    ".toml",
    ".ts",
    ".tsv",
    ".txt",
    ".vim",
    ".xml",
    ".yaml",
    ".yml",
])
TXT_EXT: frozenset[str] = TEXT_EXT  # legacy alias

IMAGE_EXT: frozenset[str] = frozenset([
    ".ai",
    ".avif",
    ".bmp",
    ".cdr",
    ".eps",
    ".exr",
    ".gif",
    ".heic",
    ".heif",
    ".ico",
    ".jp2",
    ".jpeg",
    ".jpg",
    ".jxl",
    ".pcx",
    ".pic",
    ".png",
    ".psb",
    ".psd",
    ".raw",
    ".rle",
    ".svg",
    ".tga",
    ".tif",
    ".tiff",
    ".webp",
    ".wmf",
    ".xbm",
    ".xcf",
    ".xpm",
])
FONT_EXT: frozenset[str] = frozenset([".eot", ".otf", ".ttf", ".woff", ".woff2"])

#: extensions of source code the "code" tools recognise
CODE_EXT: frozenset[str] = frozenset([
    ".c",
    ".cc",
    ".clj",
    ".conf",
    ".cpp",
    ".cs",
    ".css",
    ".cxx",
    ".dart",
    ".el",
    ".ex",
    ".exs",
    ".fish",
    ".go",
    ".gradle",
    ".groovy",
    ".h",
    ".hpp",
    ".hs",
    ".html",
    ".hx",
    ".java",
    ".js",
    ".json",
    ".json5",
    ".jsx",
    ".kt",
    ".kts",
    ".less",
    ".lua",
    ".m",
    ".m4",
    ".mm",
    ".nim",
    ".php",
    ".pl",
    ".properties",
    ".ps1",
    ".py",
    ".pyi",
    ".pyw",
    ".r",
    ".rb",
    ".rs",
    ".rst",
    ".sass",
    ".sbt",
    ".scala",
    ".scm",
    ".scss",
    ".sed",
    ".sh",
    ".sql",
    ".swift",
    ".tcl",
    ".toml",
    ".ts",
    ".tsx",
    ".twig",
    ".v",
    ".vim",
    ".vue",
    ".xml",
    ".yaml",
    ".yml",
    ".zig",
])

#: dotfiles/typenames that are plain text despite having no suffix
TEXT_FILENAMES: frozenset[str] = frozenset({
    ".bashrc",
    ".editorconfig",
    ".env",
    ".flake8",
    ".gitattributes",
    ".gitconfig",
    ".gitignore",
    ".gitmodules",
    ".npmrc",
    ".prettierrc",
    ".zshrc",
    "changelog",
    "cmakelists.txt",
    "contributors",
    "copying",
    "dockerfile",
    "gemfile",
    "license",
    "makefile",
    "notice",
    "pipfile",
    "rakefile",
    "readme",
    "todo",
})

#: common mime -> extension(s); anything else falls back to content sniffing
MIME2EXT: dict[str, list[str]] = {
    "application/gzip": [".gz"],
    "application/json": [".json"],
    "application/msword": [".doc"],
    "application/pdf": [".pdf"],
    "application/vnd.android.package-archive": [".apk"],
    "application/vnd.debian.binary-package": [".deb"],
    "application/vnd.ms-excel": [".xls"],
    "application/vnd.ms-powerpoint": [".ppt"],
    "application/x-7z-compressed": [".7z"],
    "application/x-bzip2": [".bz2"],
    "application/x-executable": [""],
    "application/x-elf": [""],
    "application/x-httpd-php": [".php"],
    "application/x-lz4": [".lz4"],
    "application/x-mpegurl": [".m3u8"],
    "application/x-pem-file": [".pem"],
    "application/x-perl": [".pl"],
    "application/x-rar-compressed": [".rar"],
    "application/x-rpm": [".rpm"],
    "application/x-sh": [".sh"],
    "application/x-shar": [".sh"],
    "application/x-tar": [".tar"],
    "application/x-tex": [".tex"],
    "application/x-xz": [".xz"],
    "application/x-zstd": [".zst"],
    "application/xml": [".xml"],
    "application/zip": [".zip"],
    "audio/aac": [".aac"],
    "audio/flac": [".flac"],
    "audio/midi": [".mid"],
    "audio/mpeg": [".mp3"],
    "audio/ogg": [".oga"],
    "audio/opus": [".opus"],
    "audio/wav": [".wav"],
    "audio/x-m4a": [".m4a"],
    "font/otf": [".otf"],
    "font/ttf": [".ttf"],
    "font/woff": [".woff"],
    "font/woff2": [".woff2"],
    "image/apng": [".png"],
    "image/avif": [".avif"],
    "image/bmp": [".bmp"],
    "image/gif": [".gif"],
    "image/heic": [".heic"],
    "image/jpeg": [".jpg"],
    "image/png": [".png"],
    "image/svg+xml": [".svg"],
    "image/tiff": [".tif"],
    "image/webp": [".webp"],
    "image/x-icon": [".ico"],
    "text/css": [".css"],
    "text/csv": [".csv"],
    "text/html": [".html"],
    "text/javascript": [".js"],
    "text/markdown": [".md"],
    "text/plain": [".txt"],
    "text/x-c": [".c"],
    "text/x-c++src": [".cpp"],
    "text/x-changelog": ["changelog"],
    "text/x-makefile": ["makefile"],
    "text/x-python": [".py"],
    "text/x-shellscript": [".sh"],
    "video/mp4": [".mp4"],
    "video/mpeg": [".mpeg"],
    "video/ogg": [".ogv"],
    "video/quicktime": [".mov"],
    "video/webm": [".webm"],
    "video/x-m4v": [".m4v"],
    "video/x-matroska": [".mkv"],
    "video/x-msvideo": [".avi"],
}

#: import name -> pip distribution name for the popular mismatches
PKG_MAPPING: dict[str, str] = {
    "bs4": "beautifulsoup4",
    "cattr": "cattrs",
    "cv2": "opencv-python",
    "Crypto": "pycryptodome",
    "Cryptodome": "pycryptodomex",
    "dateutil": "python-dateutil",
    "dotenv": "python-dotenv",
    "git": "GitPython",
    "googletrans": "googletrans==4.0.0-rc1",
    "gitlab": "python-gitlab",
    "PIL": "pillow",
    "pkg_resources": "setuptools",
    "psycopg2": "psycopg2-binary",
    "Qt": "PyQt5",
    "sklearn": "scikit-learn",
    "skimage": "scikit-image",
    "win32api": "pywin32",
    "wx": "wxPython",
    "yaml": "pyyaml",
}

#: shebang interpreter -> the extension such a script normally carries
SHEBANG_MAP: dict[str, str] = {
    "python": ".py",
    "python2": ".py",
    "python3": ".py",
    "bash": ".sh",
    "sh": ".sh",
    "zsh": ".sh",
    "fish": ".sh",
    "dash": ".sh",
    "ksh": ".sh",
    "tcsh": ".sh",
    "csh": ".sh",
    "perl": ".pl",
    "perl5": ".pl",
    "ruby": ".rb",
    "lua": ".lua",
    "tcl": ".tcl",
    "expect": ".exp",
    "awk": ".awk",
    "gawk": ".awk",
    "nawk": ".awk",
    "sed": ".sed",
    "make": ".mk",
    "gmake": ".mk",
    "node": ".js",
    "nodejs": ".js",
    "deno": ".js",
    "php": ".php",
    "php-cgi": ".php",
    "racket": ".rkt",
    "guile": ".scm",
    "clisp": ".lisp",
    "sbcl": ".lisp",
    "ccl": ".lisp",
    "octave": ".m",
    "Rscript": ".R",
    "R": ".R",
    "swipl": ".pl",
    "yap": ".pl",
    "prolog": ".pl",
    "ghc": ".hs",
    "runghc": ".hs",
    "erlc": ".erl",
    "escript": ".erl",
    "elixir": ".exs",
    "mix": ".exs",
    "scala": ".scala",
    "kotlin": ".kt",
    "dart": ".dart",
    "swift": ".swift",
    "crystal": ".cr",
    "nim": ".nim",
    "zig": ".zig",
    "v": ".v",
    "go": ".go",
    "rustc": ".rs",
    "cargo": ".rs",
    "julia": ".jl",
    "coffee": ".coffee",
    "csharp": ".cs",
    "dotnet": ".cs",
    "fsharp": ".fsx",
    "groovy": ".groovy",
    "gradle": ".gradle",
    "haxe": ".hx",
    "neko": ".neko",
    "valac": ".vala",
    "genie": ".gs",
    "meson": ".build",
    "ninja": ".ninja",
    "cmake": ".cmake",
    "qmake": ".pro",
    "scons": ".sconstruct",
    "waf": ".wscript",
    "autoconf": ".ac",
    "automake": ".am",
    "m4": ".m4",
    "bison": ".y",
    "yacc": ".y",
    "flex": ".l",
    "lex": ".l",
    "ant": ".xml",
    "mvn": ".xml",
    "sbt": ".sbt",
    "lein": ".clj",
    "boot": ".clj",
    "clojure": ".clj",
    "lisp": ".lisp",
    "scheme": ".scm",
    "chicken": ".scm",
    "csi": ".scm",
    "csc": ".scm",
    "bigloo": ".scm",
    "stklos": ".scm",
    "gosh": ".scm",
    "kawa": ".scm",
    "sisc": ".scm",
    "mit-scheme": ".scm",
    "tinyscheme": ".scm",
}


# ---------------------------------------------------------------------------
# name / path helpers
# ---------------------------------------------------------------------------
_NORMALIZE_RE = re.compile(r"[^0-9a-zA-Z]+")
_COUNTER_RE = re.compile(r"[_-]?\(\d+\)|[_-]?copy(?:[_ -]?\d+)?$", re.IGNORECASE)
_FILENAME_TABLE = dict.fromkeys(':*?"|<>%\x00')


def split_name(name: str) -> tuple[str, str]:
    """Split at the FIRST dot ("file.tar.gz" -> "file", ".tar.gz")."""
    i = name.find(".", 1)
    return (name, "") if i < 0 else (name[:i], name[i:])


def suffix(name: str) -> str:
    """The LAST dotted suffix of a *name* ("a.tar.gz" -> ".gz", ".dot" -> "")."""
    i = name.rfind(".")
    return name[i:] if 0 < i < len(name) - 1 else ""


def normalize_name(name: str) -> str:
    return _NORMALIZE_RE.sub("-", name).lower()


def normalize_filename(path) -> str:
    return str(path).translate(_FILENAME_TABLE)


def normalize_path(path) -> Path:
    """Resolve, and rewrite linux' emulated sdcard path to the /sdcard mount."""
    try:
        s = str(path)
        if EMULATED in s:
            return Path(s.replace(EMULATED, SDCARD))
        return Path(path).resolve()
    except (OSError, ValueError):
        return Path(path)


def clean_fname(path) -> Path:
    """Drop "(1)"/"- copy" counters from a filename, keeping its suffix."""
    path = Path(path)
    stem, suffix_ = split_name(path.name)
    return path.with_name((_COUNTER_RE.sub("", stem) or stem) + suffix_)


def unique_path(path) -> Path:
    """Return *path*, or the first free ``stem_N`` sibling if it exists."""
    path = Path(path)
    if not path.exists():
        return path
    stem, suffix_ = split_name(path.name)
    for counter in range(1, 10_000):
        candidate = path.parent / f"{stem}_{counter}{suffix_}"
        if not candidate.exists():
            return candidate
    return path


def is_within(child, parent) -> bool:
    try:
        return Path(child).resolve().is_relative_to(Path(parent).resolve())
    except (OSError, ValueError):
        return False


def is_git_repo(path) -> bool:
    try:
        target = Path(path).expanduser().resolve()
        return target.is_dir() and (target / ".git").is_dir()
    except OSError:
        return False


def is_valid_url(url) -> bool:
    from urllib.parse import urlsplit

    if not url:
        return False
    try:
        parsed = urlsplit(url)
    except ValueError:
        return False
    if parsed.scheme not in PROTOCOLS or not parsed.netloc:
        return False
    return not (len(parsed.netloc) < 5 or (parsed.netloc.startswith("www.") and len(parsed.netloc) < 8))


# ---------------------------------------------------------------------------
# filesystem walker — one os.scandir engine for every script
# ---------------------------------------------------------------------------
def _is_python_script(path: Path) -> bool:
    if path.suffix == ".py":
        return True
    if path.suffix:
        return False
    try:
        with path.open("rb") as fh:
            first = fh.readline(128).lower()
    except OSError:
        return False
    return first.startswith(b"#!") and b"python" in first


class Walker:
    """Iterative scandir walker: skips hidden entries, symlinks and SKIP_DIRS.

    Parameters
    ----------
    path:      file or directory (a lone file is yielded if it matches).
    ext:       suffixes to keep, e.g. [".py"] or ["py"]; matched against the
               LAST dotted suffix of each name (case-insensitively with
               lower=True).
    ends:      tuple of raw name suffixes, checked instead of ext.
    pyfiles:   keep only python sources (.py or python-shebang).
    nobinary:  drop files whose extension or content looks binary.
    only_dirs: yield directories instead of files (root included).
    recursive: False = only the direct children of *path*.
    hidden:    also yield dot-entries (skipped by default).
    lower:     compare suffixes case-insensitively.
    skip_dirs: directory names to prune (default SKIP_DIRS).
    """

    __slots__ = (
        "check_binary",
        "ends",
        "ext_set",
        "hidden",
        "lower",
        "only_dirs",
        "pyfiles",
        "recursive",
        "root",
        "skipped",
    )

    def __init__(
        self,
        path,
        *,
        ext=None,
        ends=None,
        nobinary=False,
        pyfiles=False,
        skip_dirs=None,
        only_dirs=False,
        recursive=True,
        hidden=False,
        lower=False,
    ):
        self.root = Path(path)
        self.skipped = SKIP_DIRS if skip_dirs is None else frozenset(skip_dirs)
        self.only_dirs = only_dirs
        self.recursive = recursive
        self.hidden = hidden
        self.lower = lower
        self.ends = tuple(ends) if ends is not None else None
        self.pyfiles = pyfiles
        self.ext_set = None
        if ext is not None:
            self.ext_set = {s.lstrip(".").lower() if lower else s.lstrip(".") for s in ext}
        self.check_binary = is_binary if nobinary else None

    def walk(self):
        root = self.root
        try:
            mode = root.lstat().st_mode
        except OSError:
            return
        if _stat.S_ISLNK(mode):
            return
        is_dir = _stat.S_ISDIR(mode)
        if not is_dir and not _stat.S_ISREG(mode):
            return

        only_dirs, recursive, hidden = self.only_dirs, self.recursive, self.hidden
        skipped, ext_set, ends = self.skipped, self.ext_set, self.ends
        lower, pyfiles, check_binary = self.lower, self.pyfiles, self.check_binary

        def matches(p: Path) -> bool:
            if ext_set is not None:
                s = suffix(p.name)
                if lower:
                    s = s.lower()
                if s.lstrip(".") not in ext_set:
                    return False
            elif ends is not None and not p.name.endswith(ends):
                return False
            if pyfiles and not _is_python_script(p):
                return False
            if check_binary is not None and check_binary(p):
                return False
            return True

        if not is_dir:
            if not only_dirs and matches(root):
                yield root
            return
        if only_dirs:
            yield root

        pending = [root]
        while pending:
            current = pending.pop()
            try:
                scandir = os.scandir(current)
            except OSError:
                continue
            with scandir as entries:
                for entry in entries:
                    name = entry.name
                    if not hidden and name.startswith("."):
                        continue
                    try:
                        if entry.is_symlink():
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            if name in skipped:
                                continue
                            candidate = Path(entry.path)
                            if only_dirs:
                                yield candidate
                            if recursive:
                                pending.append(candidate)
                        elif not only_dirs and entry.is_file(follow_symlinks=False):
                            candidate = Path(entry.path)
                            if matches(candidate):
                                yield candidate
                    except OSError:
                        continue

    def list(self) -> list[Path]:
        return list(self.walk())

    def __iter__(self):
        return self.walk()


def get_files(path, **kwargs) -> list[Path]:
    """Collect matching files under *path* (see Walker for the filters)."""
    return Walker(path, **kwargs).list()


def get_filez(path, **kwargs):
    """Lazy variant of get_files: returns the generator itself."""
    return Walker(path, **kwargs).walk()


def get_dirs(path, **kwargs) -> list[Path]:
    kwargs["only_dirs"] = True
    return Walker(path, **kwargs).list()


def get_pyfiles(path, **kwargs) -> list[Path]:
    kwargs["pyfiles"] = True
    return Walker(path, **kwargs).list()


def get_nobinary(path, **kwargs) -> list[Path]:
    kwargs["nobinary"] = True
    return Walker(path, **kwargs).list()


#: fastwalk.walk_files keeps working under its old name
walk_files = get_files


def should_skip(path) -> bool:
    """True for symlinks and anything living under a SKIP_DIRS directory."""
    path = Path(path)
    try:
        return path.is_symlink() or not SKIP_DIRS.isdisjoint(path.parts)
    except OSError:
        return False


#: the wider prune set used by rglob(): build dirs, venvs, caches, ...
WALK_SKIP_DIRS: frozenset[str] = frozenset({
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
})
_RGLIB_SKIP_DIRS = WALK_SKIP_DIRS  # name kept for the scripts that had it inline


def rglob(root, pattern="*", skip_dirs=None):
    """Path.rglob replacement built on os.scandir.

    Recursively matches *pattern* (fnmatch syntax) below *root*, skipping
    symlinks and the heavy WALK_SKIP_DIRS trees; never follows symlinks.
    Returns a list of Paths.  Slashed patterns delegate to Path.rglob.
    """
    if skip_dirs is None:
        skip_dirs = WALK_SKIP_DIRS
    root = Path(root)
    if "/" in pattern:
        return root.rglob(pattern)  # rare; equivalent semantics
    out: list[Path] = []

    def _walk(base) -> None:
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
            if fnmatch.fnmatchcase(entry.name, pattern):
                out.append(Path(entry.path))

    _walk(str(root))
    return out


# ---------------------------------------------------------------------------
# atomic writes — safe on /sdcard FUSE mounts too
# ---------------------------------------------------------------------------
_RAW_TYPES = (bytes, bytearray, memoryview)


def _json_default(obj):
    if isinstance(obj, (set, frozenset)):
        return list(obj)
    if isinstance(obj, os.PathLike):
        return os.fspath(obj)
    if hasattr(obj, "isoformat"):
        return obj.isoformat()
    raise TypeError(f"Cannot serialize {type(obj).__name__}")


def _serialize(data, *, fmt, encoding, errors, newline, indent, sort_keys, ensure_ascii, trailing_newline) -> bytes:
    if fmt == "json":
        import json

        text = json.dumps(data, indent=indent, sort_keys=sort_keys, ensure_ascii=ensure_ascii, default=_json_default)
        return (text + "\n" if trailing_newline else text).encode(encoding, errors)
    if fmt == "text":
        if not isinstance(data, str):
            raise TypeError(f"format='text' requires str, got {type(data).__name__}")
        if trailing_newline and data and not data.endswith(("\n", "\r")):
            data += "\n"
        if newline:
            data = data.replace("\r\n", "\n").replace("\r", "\n").replace("\n", newline)
        return data.encode(encoding, errors)
    if fmt == "bytes":
        if not isinstance(data, _RAW_TYPES):
            raise TypeError(f"format='bytes' requires bytes-like, got {type(data).__name__}")
        return bytes(data)
    if fmt == "pickle":
        import pickle

        return pickle.dumps(data)
    if fmt == "csv":
        import csv
        import io

        buf = io.StringIO(newline="")
        csv.writer(buf).writerows(data)
        return buf.getvalue().encode(encoding, errors)
    if fmt == "yaml":
        import yaml

        return yaml.safe_dump(data, sort_keys=sort_keys, allow_unicode=not ensure_ascii).encode(encoding, errors)
    if fmt == "toml":
        import tomli_w

        return tomli_w.dumps(data).encode(encoding, errors)
    raise ValueError(f"Unknown format: {fmt!r}")


def atomic_write(
    path,
    data,
    encoding="utf-8",
    *,
    format=None,
    serializer=None,
    errors="strict",
    newline=None,
    indent=2,
    sort_keys=False,
    ensure_ascii=False,
    trailing_newline=True,
    mode=None,
    preserve_mode=True,
    new_file_mode=0o644,
    mkdir=True,
    fsync=True,
    skip_unchanged=False,
    fallback=True,
    follow_symlinks=True,
    raise_on_error=False,
    logger=None,
) -> bool | None:
    """Write *data* so that no torn file is ever left behind.

    Data auto-detection: bytes-like -> raw file; str -> text as given (a
    trailing newline is only added for explicit format='text'); anything
    else -> pretty JSON.  The payload goes to a temp file next to the
    target and is moved in with os.replace(); on FUSE mounts (linux
    /sdcard) where that fails, a plain write is used unless fallback=False.
    Returns True, None (skipped unchanged), or False on failure.
    """
    import tempfile

    if serializer is not None:
        payload = serializer(data)
        if not isinstance(payload, _RAW_TYPES):
            raise TypeError(f"serializer must return bytes-like, got {type(payload).__name__}")
        payload = bytes(payload)
    elif format is not None:
        payload = _serialize(
            data,
            fmt=format,
            encoding=encoding,
            errors=errors,
            newline=newline,
            indent=indent,
            sort_keys=sort_keys,
            ensure_ascii=ensure_ascii,
            trailing_newline=trailing_newline,
        )
    elif isinstance(data, _RAW_TYPES):
        payload = bytes(data)
    elif isinstance(data, str):
        payload = _serialize(
            data,
            fmt="text",
            encoding=encoding,
            errors=errors,
            newline=newline,
            indent=indent,
            sort_keys=sort_keys,
            ensure_ascii=ensure_ascii,
            trailing_newline=False,
        )
    else:
        payload = _serialize(
            data,
            fmt="json",
            encoding=encoding,
            errors=errors,
            newline=newline,
            indent=indent,
            sort_keys=sort_keys,
            ensure_ascii=ensure_ascii,
            trailing_newline=trailing_newline,
        )

    target = Path(os.path.realpath(path)) if follow_symlinks else Path(path)
    if skip_unchanged:
        with contextlib.suppress(OSError):
            if target.read_bytes() == payload:
                return None

    if mode is not None:
        write_mode = mode
    elif preserve_mode:
        try:
            write_mode = _stat.S_IMODE(target.stat().st_mode)
        except OSError:
            write_mode = new_file_mode
    else:
        write_mode = new_file_mode

    def _fchmod(fd: int, m: int) -> None:
        with contextlib.suppress(OSError):  # /sdcard rejects chmod
            os.fchmod(fd, m)

    def _fsync(fd: int) -> None:
        if fsync:
            with contextlib.suppress(OSError):  # EINVAL on FUSE mounts
                os.fsync(fd)

    def _write_plain() -> None:
        if mkdir:
            target.parent.mkdir(parents=True, exist_ok=True)
        with open(target, "wb") as fh:
            fh.write(payload)
            fh.flush()
            _fchmod(fh.fileno(), write_mode)
            _fsync(fh.fileno())

    try:
        if mkdir:
            target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.", suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(payload)
                fh.flush()
                _fchmod(fh.fileno(), write_mode)
                _fsync(fh.fileno())
            os.replace(tmp, target)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(tmp)
            raise
    except OSError as exc:
        if not fallback:
            return _atomic_fail(exc, raise_on_error)
        try:
            _write_plain()
        except OSError as exc2:
            return _atomic_fail(exc2, raise_on_error)
    return True


def _atomic_fail(exc: OSError, raise_on_error: bool):
    if raise_on_error:
        raise exc
    return False


def atomic_write_text(path, text, **kw) -> bool | None:
    kw.setdefault("format", "text")
    return atomic_write(path, text, **kw)


def atomic_write_bytes(path, data, **kw) -> bool | None:
    kw.setdefault("format", "bytes")
    return atomic_write(path, data, **kw)


def atomic_write_json(path, obj, **kw) -> bool | None:
    kw.setdefault("format", "json")
    return atomic_write(path, obj, **kw)


def atomic_write_yaml(path, obj, **kw) -> bool | None:
    kw.setdefault("format", "yaml")
    return atomic_write(path, obj, **kw)


def atomic_write_toml(path, obj, **kw) -> bool | None:
    kw.setdefault("format", "toml")
    return atomic_write(path, obj, **kw)


def atomic_write_pickle(path, obj, **kw) -> bool | None:
    kw.setdefault("format", "pickle")
    return atomic_write(path, obj, **kw)


def atomic_write_csv(path, rows, **kw) -> bool | None:
    kw.setdefault("format", "csv")
    return atomic_write(path, rows, **kw)


def write_text_file(path, data, overwrite=False) -> bool:
    if not isinstance(data, str):
        return False
    path = Path(path)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if not overwrite and path.exists():
            return False
        path.write_text(data, encoding="utf-8")
        return True
    except (OSError, ValueError):
        return False


def append_text(path, content, encoding="utf-8") -> bool:
    path = Path(path)
    try:
        if path.is_symlink() or path.is_dir():
            return False
        if not path.exists():
            path.write_text(content, encoding=encoding)
            return True
        with path.open("a", encoding=encoding) as fh:
            fh.write("\n" + content)
        return True
    except (OSError, ValueError):
        return False


def iter_lines(path, keep_ends=True):
    bom = b"\xef\xbb\xbf"
    with Path(path).open("rb") as fh:
        for i, raw in enumerate(fh):
            if i == 0 and raw.startswith(bom):
                raw = raw[len(bom) :]
            if not keep_ends:
                raw = raw.removesuffix(b"\r\n").removesuffix(b"\n")
            yield raw.decode("utf-8", errors="replace")


def read_lines(path, ke=True) -> list[str]:
    try:
        return list(iter_lines(path, ke))
    except OSError:
        return []


def remove_blank_lines(text: str) -> str:
    """Collapse runs of blank lines to a single separator line."""
    out: list[str] = []
    prev_blank = False
    for line in text.splitlines(keepends=True):
        blank = not line.strip()
        if blank and prev_blank:
            continue
        out.append(line)
        prev_blank = blank
    return "".join(out)


def reverse_dict(d: dict) -> dict:
    values = list(d.values())
    if len(set(values)) == len(values):
        return {v: k for k, v in d.items()}
    out: dict = {}
    for k, v in d.items():
        out.setdefault(v, []).append(k)
    return out


# ---------------------------------------------------------------------------
# binary vs text detection
# ---------------------------------------------------------------------------
_TEXT_CONTROLS = frozenset(b"\t\n\r\f\v\b\x1b")
_SUSPICIOUS = (frozenset(range(0x20)) - _TEXT_CONTROLS) | {0x7F}
_BINARY_SIGS = (
    b"\x7fELF",
    b"MZ",
    b"\xca\xfe\xba\xbe",
    b"\x89PNG",
    b"GIF8",
    b"\xff\xd8\xff",
    b"PK\x03\x04",
    b"Rar!",
    b"\x1f\x8b",
    b"BZh",
    b"\xfd7zXZ",
    b"\x28\xb5\x2f\xfd",
    b"%PDF",
    b"\x00\x61\x73\x6d",
    b"OggS",
    b"RIFF",
    b"\x1aE\xdf\xa3",
)
_WIDE_BOMS = (b"\xff\xfe\x00\x00", b"\x00\x00\xfe\xff", b"\xff\xfe", b"\xfe\xff")


def is_binary_string(chunk: bytes, threshold: float = 0.10) -> bool:
    """Heuristic: known signature, a NUL byte, or >10% control bytes."""
    if not chunk:
        return False
    if chunk.startswith(_WIDE_BOMS):
        return False
    if any(chunk.startswith(sig) for sig in _BINARY_SIGS):
        return True
    if b"\x00" in chunk:
        return True
    suspicious = sum(1 for b in chunk if b in _SUSPICIOUS)
    return suspicious / len(chunk) > threshold


def has_binary_extension(path) -> bool:
    if isinstance(path, bytes):
        path = os.fsdecode(path)
    return Path(path).suffix.lower() in BINARY_EXT


def get_starting_chunk(path, length=CHUNK_SIZE) -> bytes:
    with open(path, "rb") as fh:
        return fh.read(length)


@functools.lru_cache(maxsize=1024)
def _is_binary_cached(key: tuple, check_extensions: bool) -> bool:
    path = key[0]
    if check_extensions and has_binary_extension(path):
        return True
    try:
        chunk = get_starting_chunk(path)
    except OSError:
        return False
    return is_binary_string(chunk)


def is_binary(path, *, check_extensions=True) -> bool:
    """True when the extension or the first bytes look binary (cached)."""
    try:
        st = os.stat(path)
        key = (os.fspath(path), st.st_mtime_ns, st.st_size)
    except OSError:
        key = (os.fspath(path), None, None)
    return _is_binary_cached(key, check_extensions)


def is_text_file(path) -> bool:
    """Strict text check: raises FileNotFoundError / ValueError for odd input."""
    path = Path(path)
    try:
        st = path.stat()
    except FileNotFoundError:
        raise
    except OSError as e:
        raise RuntimeError(f"Error checking file {path}: {e}") from e
    if not _stat.S_ISREG(st.st_mode):
        raise ValueError(f"Path is not a file: {path}")
    s = path.suffix.lower()
    if s in BINARY_EXT:
        return False
    if s in TEXT_EXT or path.name.lower() in TEXT_FILENAMES:
        return True
    try:
        chunk = get_starting_chunk(path)
    except OSError as e:
        raise RuntimeError(f"Error checking file {path}: {e}") from e
    return not is_binary_string(chunk)


def is_python_file(path) -> bool:
    path = Path(path)
    try:
        st = path.stat()
    except OSError:
        return False
    if not _stat.S_ISREG(st.st_mode) or st.st_size == 0:
        return False
    if path.suffix:
        return path.suffix == ".py" and is_text_file(path)
    try:
        data = path.read_bytes()
    except OSError:
        return False
    if data.startswith(b"#!") and b"python" in data[:100]:
        return True
    try:
        import ast

        ast.parse(data.decode("utf-8"))
        return True
    except Exception:
        return False


def is_image(path) -> bool:
    try:
        return Path(path).suffix.lower() in IMAGE_EXT and Path(path).is_file()
    except (OSError, ValueError):
        return False


# ---------------------------------------------------------------------------
# formatting helpers
# ---------------------------------------------------------------------------
def fsz(n, rounded: bool = False) -> str:
    """1234 -> "1.21 KB" (rounded: "1 K"); 0 -> "0 B"; bytes have no unit."""
    if n is None:
        raise ValueError("n must be a float or int")
    sign = "-" if n < 0 else ""
    value = int(abs(n))
    if value == 0:
        return "0 B"
    units = ("B", "KB", "MB", "GB", "TB")
    i = min((value.bit_length() - 1) // 10, len(units) - 1)
    if i == 0:
        return f"{value}" if rounded else f"{sign} {value}"
    if rounded:
        return f"{round(value / (1 << (10 * i)))} {units[i][0]}"
    return f"{sign} {value / (1 << (10 * i)):.2f} {units[i]}"


def gsz(path) -> int:
    """File size, or the total size of a directory tree (symlinks ignored)."""
    try:
        st = os.lstat(path)
    except OSError:
        return 0
    if _stat.S_ISREG(st.st_mode):
        return st.st_size
    if not _stat.S_ISDIR(st.st_mode) or _stat.S_ISLNK(st.st_mode):
        return 0
    total = 0
    stack = [path]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    try:
                        if entry.is_symlink():
                            continue
                        if entry.is_file(follow_symlinks=False):
                            total += entry.stat(follow_symlinks=False).st_size
                        elif entry.is_dir(follow_symlinks=False):
                            stack.append(entry.path)
                    except OSError:
                        continue
        except OSError:
            continue
    return total


def format_time(t: float) -> str:
    if t <= 0:
        return "0s"
    if t < 1:
        ms = t * 1000
        return f"{ms * 1000:.0f}\N{MICRO SIGN}s" if ms < 1 else f"{ms:.2f}ms"
    if t < 60:
        return f"{t:.0f}s"
    if t < 3600:
        m, s = divmod(int(t), 60)
        return f"{m}m, {s}s" if s else f"{m}m"
    if t < 86400:
        h, rem = divmod(int(t), 3600)
        m, s = divmod(rem, 60)
        parts = [f"{h}h"] + ([f"{m}m"] if m else []) + ([f"{s}s"] if s else [])
        return ", ".join(parts)
    if t < 2_592_000:
        d, rem = divmod(int(t), 86400)
        h, rem = divmod(rem, 3600)
        m = rem // 60
        parts = [f"{d}d"] + ([f"{h}h"] if h else []) + ([f"{m}m"] if m else [])
        return ", ".join(parts)
    return f"{t / 2_592_000:.2f} months"


_AGE_UNITS = (("d", 86400), ("h", 3600), ("m", 60), ("sec", 1))


def get_file_age(path, str_mode: bool = False):
    """Seconds since birth/mtime, or a human string with str_mode=True."""
    try:
        st = Path(path).stat()
    except OSError:
        return "0 sec" if str_mode else 0.0
    if not _stat.S_ISREG(st.st_mode):
        return "0 sec" if str_mode else -1.0
    age = time.time() - (getattr(st, "st_birthtime", None) or st.st_mtime)
    if not str_mode:
        return age
    remaining = int(age)
    parts = []
    for name, unit in _AGE_UNITS:
        value, remaining = divmod(remaining, unit)
        if value:
            parts.append(f"{value} {name}")
    return ", ".join(parts) if parts else "0 sec"


def get_sha256(path, chunk_size=CHUNK_SIZE) -> str:
    import hashlib

    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(chunk_size), b""):
            h.update(chunk)
    return h.hexdigest()


def get_random_filename(length=10, ext="", *, prefix="", suffix="", alphabet=DEFAULT_ALPHABET, directory=None):
    import random

    ext = ext.lstrip(".")
    for _ in range(100):
        core = "".join(random.choice(alphabet) for _ in range(length))
        name = f"{prefix}{core}{suffix}" + (f".{ext}" if ext else "")
        if directory is None or not (Path(directory) / name).exists():
            return Path(directory or "") / name
    raise RuntimeError("no unique name found after 100 attempts")


def contains_asian(text: str) -> bool:
    return bool(re.search(r"[\u2e80-\u9fff\uf900-\ufaff\u3040-\u30ff\uac00-\ud7af]", text))


def _normalize_dist_name(name: str) -> str:
    return _NORMALIZE_RE.sub("-", name).lower()


@functools.cache
def get_installed_packages() -> dict[str, str]:
    from importlib import metadata

    packages: dict[str, str] = {}
    for dist in metadata.distributions():
        try:
            name = dist.metadata["Name"]
            version = dist.metadata["Version"]
        except Exception:
            continue
        if name and version:
            packages[_normalize_dist_name(name)] = version
    return dict(sorted(packages.items()))


@functools.cache
def get_installed_pkgs() -> list[str]:
    from importlib import metadata

    names = set()
    for dist in metadata.distributions():
        try:
            name = dist.metadata["Name"]
        except Exception:
            continue
        if name:
            names.add(_normalize_dist_name(name))
    return sorted(names)


# ---------------------------------------------------------------------------
# subprocess helpers
# ---------------------------------------------------------------------------
_ANSI_RE = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)|[@-Z\\-_])")
_CTRL_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def clean_terminal_transcript(text: str) -> str:
    """Strip ANSI codes, carriage-return redraws and control bytes."""
    text = _ANSI_RE.sub("", text).replace("\r\n", "\n")
    text = "\n".join(line.rsplit("\r", 1)[-1] for line in text.split("\n"))
    text = _CTRL_RE.sub("", text)
    text = "\n".join(line.rstrip() for line in text.split("\n"))
    return re.sub(r"\n{3,}", "\n\n", text).strip() + "\n"


def runcmd(cmd, show_output=True, timeout=None, stdin=None, cwd=None, env=None):
    """Run *cmd* (an argument sequence) -> (returncode, stdout, stderr).

    127 = command not found, 126 = not executable, 124 = timed out.
    Output is cleaned of ANSI noise and, when show_output, echoed live.
    """
    import subprocess

    if isinstance(cmd, (str, bytes)):
        raise TypeError("cmd must be an argument sequence, not a string")
    if not cmd:
        raise ValueError("cmd must be a non-empty sequence of strings")

    def decode(data) -> str:
        return clean_terminal_transcript(data.decode("utf-8", "replace")) if data else ""

    run_kwargs = {"stdout": subprocess.PIPE, "stderr": subprocess.PIPE, "timeout": timeout, "check": False, "cwd": cwd}
    if env is not None:
        run_kwargs["env"] = {**os.environ, **env}
    if stdin is None:
        run_kwargs["stdin"] = subprocess.DEVNULL
    else:
        run_kwargs["input"] = stdin.encode("utf-8") if isinstance(stdin, str) else stdin
    try:
        result = subprocess.run(list(cmd), **run_kwargs)
    except FileNotFoundError:
        return (127, "", f"Command not found: {cmd[0]!r}")
    except PermissionError:
        return (126, "", f"Permission denied: {cmd[0]!r}")
    except subprocess.TimeoutExpired as exc:
        stdout, stderr = decode(exc.stdout), decode(exc.stderr)
        stderr = clean_terminal_transcript(
            f"{stderr.rstrip()}\nCommand timed out after {timeout}s: {' '.join(cmd)}".lstrip()
        )
        if show_output and stdout:
            sys.stdout.write(stdout)
            sys.stdout.flush()
        if show_output and stderr:
            sys.stderr.write(stderr)
            sys.stderr.flush()
        return (124, stdout, stderr)
    except OSError as exc:
        return (1, "", f"OS error running {cmd[0]!r}: {exc}")
    stdout, stderr = decode(result.stdout), decode(result.stderr)
    if show_output:
        if stdout:
            sys.stdout.write(stdout)
            sys.stdout.flush()
        if stderr:
            sys.stderr.write(stderr)
            sys.stderr.flush()
    return (result.returncode, stdout, stderr)


def rrs(path, before: float, after: float) -> None:
    """Print a before/after size comparison line."""
    saved = before - after
    if not saved:
        msg = f"{GREEN}NO CHANGE{RESET}"
    else:
        ratio = (saved / before * 100) if before else 0.0
        sign = "+" if saved > 0 else "-"
        msg = (
            f"{GREEN}{before}->{after} = {sign} {BLUE}{fsz(saved)} {RESET} {DIM}|{RESET} {CYAN}{ratio:.1f}{DIM}%{RESET}"
        )
    print(f"{BLUE}{Path(path).name} {RESET} {DIM}|{RESET} {msg}\n")


# ---------------------------------------------------------------------------
# ANSI colors (no third-party dependency)
# ---------------------------------------------------------------------------
_COLOR_NAMES = {
    "black": 0,
    "red": 1,
    "green": 2,
    "yellow": 3,
    "blue": 4,
    "magenta": 5,
    "cyan": 6,
    "white": 7,
    "grey": 8,
    "gray": 8,
    "bright_black": 8,
    "bright_red": 9,
    "bright_green": 10,
    "bright_yellow": 11,
    "bright_blue": 12,
    "bright_magenta": 13,
    "bright_cyan": 14,
    "bright_white": 15,
}
_HEX_RE = re.compile(r"^#([0-9a-f]{3}|[0-9a-f]{6})$")


def _sgr(color, bg: bool) -> str:
    """Translate one colour spec to SGR parameters ("" = not a colour)."""
    prefix = "4" if bg else "3"
    if isinstance(color, bool) or color is None:
        return ""
    if isinstance(color, int):
        return f"{prefix}8;5;{max(0, min(255, color))}"
    if isinstance(color, (tuple, list)) and len(color) == 3:
        return f"{prefix}8;2;{int(color[0])};{int(color[1])};{int(color[2])}"
    if isinstance(color, str):
        name = color.strip().lower().replace(" ", "_")
        if name in _COLOR_NAMES:
            n = _COLOR_NAMES[name]
            if n < 8:
                return f"{30 + n}" if not bg else f"{40 + n}"
            if n < 16:
                return f"{90 + n - 8}" if not bg else f"{100 + n - 8}"
            return f"{prefix}8;5;{n}"
        m = _HEX_RE.match(color.strip())
        if m:
            h = m.group(1)
            rgb = [int(h[i : i + 2], 16) for i in (0, 2, 4)] if len(h) == 6 else [int(c * 2, 16) for c in h]
            return f"{prefix}8;2;{rgb[0]};{rgb[1]};{rgb[2]}"
        if name.isdigit():
            return f"{prefix}8;5;{int(name)}"
    return ""


def colored(
    text,
    *,
    color=None,
    bg=None,
    bold=False,
    dim=False,
    italic=False,
    underline=False,
    blink=False,
    reverse=False,
    strike=False,
    no_color=None,
) -> str:
    if not isinstance(text, str):
        text = str(text)
    if no_color is None:
        no_color = "NO_COLOR" in os.environ
    params = []
    if bold:
        params.append("1")
    if dim:
        params.append("2")
    if italic:
        params.append("3")
    if underline:
        params.append("4")
    if blink:
        params.append("5")
    if reverse:
        params.append("7")
    if strike:
        params.append("9")
    fg = _sgr(color, False)
    if fg:
        params.append(fg)
    bgc = _sgr(bg, True)
    if bgc:
        params.append(bgc)
    if no_color or not params or not text:
        return text
    return f"\x1b[{';'.join(params)}m{text}\x1b[0m"


def cprint(
    *args,
    color=None,
    bg=None,
    bold=False,
    dim=False,
    italic=False,
    underline=False,
    blink=False,
    reverse=False,
    strike=False,
    sep=" ",
    end="\n",
    file=None,
    flush=False,
    console=None,
    force_terminal=None,
) -> None:
    """Print with ANSI styling.

    Supports the modern call ``cprint("hi", color="green", bold=True)`` and
    the legacy positional style ``cprint("hi", "green")`` — a trailing
    positional string naming a colour is treated as the colour.
    """
    if (
        color is None
        and len(args) >= 2
        and isinstance(args[-1], str)
        and args[-1].strip().lower().replace(" ", "_") in _COLOR_NAMES
    ):
        args, color = args[:-1], args[-1]
    text = colored(
        sep.join(str(a) for a in args),
        color=color,
        bg=bg,
        bold=bold,
        dim=dim,
        italic=italic,
        underline=underline,
        blink=blink,
        reverse=reverse,
        strike=strike,
    )
    print(text, end=end, file=file, flush=flush)


def cstr(
    *args,
    color=None,
    bg=None,
    bold=False,
    dim=False,
    italic=False,
    underline=False,
    blink=False,
    reverse=False,
    strike=False,
    sep=" ",
) -> str:
    return colored(
        sep.join(str(a) for a in args),
        color=color,
        bg=bg,
        bold=bold,
        dim=dim,
        italic=italic,
        underline=underline,
        blink=blink,
        reverse=reverse,
        strike=strike,
    )


def rainbow(text: str) -> str:
    """Paint each character in a cycling 6-colour rainbow."""
    if not text or "NO_COLOR" in os.environ:
        return text
    hues = ("196", "208", "226", "46", "33", "201")
    return "".join(f"\x1b[38;5;{hues[i % 6]}m{ch}" for i, ch in enumerate(text)) + RESET


# ---------------------------------------------------------------------------
# parallel map — mpf()
# ---------------------------------------------------------------------------
class Outcome:
    """One item's result: value on success, error + traceback on failure."""

    __slots__ = ("error", "index", "item", "traceback", "value")

    def __init__(self, index, item, value=None, error=None, traceback=None):
        self.index = index
        self.item = item
        self.value = value
        self.error = error
        self.traceback = traceback

    @property
    def ok(self) -> bool:
        return self.error is None

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        state = "ok" if self.error is None else f"error={self.error!r}"
        return f"Outcome(index={self.index}, item={self.item!r}, {state})"


def values(outcomes) -> list:
    """The successful results, in input order."""
    return [o.value for o in outcomes if o.error is None]


def failures(outcomes) -> list:
    """The failed Outcomes, in input order."""
    return [o for o in outcomes if o.error is not None]


def _mp_run(func, index, item) -> Outcome:
    try:
        return Outcome(index, item, value=func(item))
    except Exception as exc:
        import traceback

        return Outcome(index, item, error=f"{type(exc).__name__}: {exc}", traceback=traceback.format_exc())


def _mp_chunk(func, packed) -> list:
    return [_mp_run(func, i, item) for i, item in packed]


def _mp_fork_context():
    import multiprocessing as mp

    if os.name == "posix" and "fork" in mp.get_all_start_methods():
        return mp.get_context("fork")  # 3.14 defaults to forkserver; fork is
    # the only context that shares in-memory indexes cheaply.
    return mp.get_context()


def _is_termux() -> bool:
    return "TERMUX_VERSION" in os.environ or "com.termux" in os.environ.get("PREFIX", "")


def mpf(func, items, *, workers=None, ordered=True) -> list[Outcome]:
    """Map *func* over *items* in parallel; return one Outcome per item.

    Results come back in input order; failures are collected into the
    Outcome instead of aborting the batch.  Small batches (< 4 items)
    run inline — a process pool costs more than it saves on a phone.
    Lambdas/closures fall back to inline execution automatically.
    """
    seq = items if isinstance(items, (list, tuple)) else list(items)
    total = len(seq)
    if total == 0:
        return []
    if workers == 1 or total < 4:
        return [_mp_run(func, i, item) for i, item in enumerate(seq)]

    import pickle

    try:
        pickle.dumps(func)
    except Exception:
        return [_mp_run(func, i, item) for i, item in enumerate(seq)]

    from concurrent.futures import ProcessPoolExecutor, as_completed

    cap = 6 if _is_termux() else 8
    n = max(1, min(workers or cap, os.cpu_count() or 1, total))
    if n < 2:
        return [_mp_run(func, i, item) for i, item in enumerate(seq)]
    chunksize = max(1, min(32, -(-total // (n * 4))))
    packed = [(i, seq[i : i + chunksize]) for i in range(0, total, chunksize)]

    out: dict[int, Outcome] = {}
    reason: str | None = None
    try:
        with ProcessPoolExecutor(max_workers=n, mp_context=_mp_fork_context()) as pool:
            futures = {}
            for start, part in packed:
                if len(part) == 1:
                    futures[pool.submit(_mp_run, func, start, part[0])] = (start, part)
                else:
                    futures[pool.submit(_mp_chunk, func, [(start + j, x) for j, x in enumerate(part)])] = (start, part)
            for fut in as_completed(futures):
                start, part = futures[fut]
                try:
                    results = fut.result()
                except Exception as exc:  # worker died before reporting
                    results = [Outcome(start + j, x, error=f"{type(exc).__name__}: {exc}") for j, x in enumerate(part)]
                for outcome in results:
                    out[outcome.index] = outcome
    except Exception as exc:  # pool infrastructure failure
        reason = f"not completed: {type(exc).__name__}: {exc}"
    for i in range(total):
        if i not in out:
            out[i] = Outcome(i, seq[i], error=reason or "no result")
    return [out[i] for i in range(total)]


# legacy aliases kept so older scripts keep importing
mpf_map = mpf
mpf_joblib = mpf


# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# code transforms — ast-located byte splices; untouched code stays verbatim
# ---------------------------------------------------------------------------
_COMMENT_RE = re.compile(r"^\s*#")
_TOOL_DIR_RE = re.compile(
    r"(?:^|#)\s*(?:noqa\b|type\s*:|pylint:|pyright:|pyre-|pytype:|mypy:|"
    r"ruff:|flake8:|isort:|fmt:|yapf:|black:|autopep8:|pragma\b|nosec\b|"
    r"nocover\b|skipcq|noinspection|coding[:=]|-\*-|vim?:|ex:|region\b|"
    r"endregion\b|cython:|lint:|ty:)",
    re.IGNORECASE,
)


def _line_offsets(text: str) -> list[int]:
    offs = [0]
    for m in re.finditer(r"\n", text):
        offs.append(m.end())
    return offs


def _whole_line_span(text, offs, srow, scol, erow, ecol):
    """Whole-line cut for a statement owning its lines; None if shared."""
    start_off = offs[srow - 1] + scol
    end_off = offs[erow - 1] + ecol
    line_start = offs[srow - 1]
    if text[line_start:start_off].strip():
        return None
    tail_end = offs[erow] if erow < len(offs) else len(text)
    if text[end_off:tail_end].strip():
        return None
    return line_start, tail_end


def _spans_sorted(cuts):
    cuts = [c for c in cuts if c[0] < c[1] or c[2]]
    cuts.sort(key=lambda c: c[0])
    merged = []
    for start, end, repl in cuts:
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
            if repl and merged[-1][2] == "":
                merged[-1][2] = repl
        else:
            merged.append([start, end, repl])
    return merged


def _splice(text, merged):
    for start, end, repl in reversed(merged):
        text = text[:start] + repl + text[end:]
    return text


def _parse_as_code(block: str) -> bool:
    """Does a de-hashed comment block read like real Python?"""
    import ast
    import textwrap

    body = textwrap.dedent(block).strip()
    if not body:
        return False
    for candidate in (body, f"if True:\n{textwrap.indent(body, '    ')}"):
        try:
            tree = ast.parse(candidate)
        except (SyntaxError, ValueError, IndentationError):
            continue
        if tree.body:
            return True
    return False


def _comment_block_is_code(text, offs, rows):
    lines = []
    for r in rows:
        start = offs[r - 1]
        end = offs[r] if r < len(offs) else len(text)
        lines.append(re.sub(r"^\s*#+\s?", "", text[start:end]))
    return _parse_as_code("\n".join(lines))


def strip_source(
    text: str, *, comments: bool, docstrings: bool, module_doc: bool, all_mode: bool
) -> tuple[str, int, int]:
    """Remove comments and/or docstrings; return (new_text, n_comments, n_docs).

    Shebangs, coding cookies, tool directives and commented-out code
    survive unless all_mode=True.  A body left empty gets ``pass``.
    Raises SyntaxError for unparseable input.
    """
    import ast
    import io
    import tokenize

    tree, offs = ast.parse(text), _line_offsets(text)
    cuts: list[tuple[int, int, str]] = []

    n_docs = 0
    if docstrings or module_doc or all_mode:
        scopes = [tree]
        scopes += [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
        for node in scopes:
            drop = (
                all_mode
                or (docstrings and not isinstance(node, ast.Module))
                or (module_doc and isinstance(node, ast.Module))
            )
            if not drop or not node.body:
                continue
            stmt = node.body[0]
            if not (
                isinstance(stmt, ast.Expr)
                and isinstance(stmt.value, ast.Constant)
                and isinstance(stmt.value.value, str)
            ):
                continue
            span = _whole_line_span(text, offs, stmt.lineno, stmt.col_offset, stmt.end_lineno, stmt.end_col_offset)
            if span is None:
                continue
            indent = " " * stmt.col_offset
            cuts.append((span[0], span[1], f"{indent}pass\n" if len(node.body) == 1 else ""))
            n_docs += 1

    n_comments = 0
    if comments or all_mode:
        comment_rows = []
        for tok in tokenize.generate_tokens(io.StringIO(text).readline):
            if tok.type == tokenize.COMMENT:
                comment_rows.append((tok.start[0], tok.start[1], tok.end[1]))
        full_line_flags = {}
        for row, col, _ in comment_rows:
            line_start = offs[row - 1]
            full_line_flags[row] = not text[line_start : line_start + col].strip()

        protected: set[int] = set()
        if not all_mode:
            rows = [r for r, *_ in comment_rows if full_line_flags.get(r)]
            block: list[int] = []
            for r in rows:
                if block and r == block[-1] + 1:
                    block.append(r)
                else:
                    if block and _comment_block_is_code(text, offs, block):
                        protected.update(block)
                    block = [r]
            if block and _comment_block_is_code(text, offs, block):
                protected.update(block)

        for row, col, ecol in comment_rows:
            line_start = offs[row - 1]
            line_end = offs[row] if row < len(offs) else len(text)
            payload = text[line_start + col : line_end]
            if not all_mode:
                if row == 1 and payload.startswith("#!"):
                    continue
                if row <= 2 and re.search(r"coding[:=]", payload):
                    continue
                if _TOOL_DIR_RE.search(payload) or row in protected:
                    continue
            if full_line_flags[row]:
                cuts.append((line_start, line_end, ""))
            else:
                s = line_start + col
                while s > line_start and text[s - 1] in " \t":
                    s -= 1
                eol = line_end - 1 if line_end < len(text) and text[line_end - 1] == "\n" else line_end
                cuts.append((s, eol, ""))
            n_comments += 1

    return _splice(text, _spans_sorted(cuts)), n_comments, n_docs


def collapse_blank_runs(text: str) -> str:
    """Shrink 3+ consecutive newlines to 2 — only when the AST agrees."""
    import ast

    candidate = re.sub(r"\n{3,}", "\n\n", text)
    if candidate == text:
        return text
    try:
        if ast.dump(ast.parse(text)) == ast.dump(ast.parse(candidate)):
            return candidate
    except SyntaxError:
        pass
    return text


def _collapse_pass(text: str, max_len: int = 88) -> str:
    """Collapse one round of multi-line literals (outermost first)."""
    import ast
    import io
    import tokenize

    try:
        tree = ast.parse(text)
    except SyntaxError:
        return text
    offs = _line_offsets(text)
    comment_rows = {
        tok.start[0] for tok in tokenize.generate_tokens(io.StringIO(text).readline) if tok.type == tokenize.COMMENT
    }

    all_targets = []
    for node in ast.walk(tree):
        if (
            isinstance(node, (ast.List, ast.Tuple, ast.Set, ast.Dict))
            and node.end_lineno is not None
            and node.end_lineno > node.lineno
            and not any(r in comment_rows for r in range(node.lineno, node.end_lineno + 1))
        ):
            all_targets.append(node)

    # keep only outermost targets (skip nodes nested inside another target)
    targets = []
    for n in all_targets:
        s = offs[n.lineno - 1] + n.col_offset
        e = offs[n.end_lineno - 1] + n.end_col_offset
        if not any(
            offs[o.lineno - 1] + o.col_offset <= s and offs[o.end_lineno - 1] + o.end_col_offset >= e
            for o in all_targets
            if o is not n
        ):
            targets.append((e, s, n))
    targets.sort(reverse=True)  # apply from the end of the file

    out = text
    for _, start, node in targets:
        end = offs[node.end_lineno - 1] + node.end_col_offset
        if isinstance(node, ast.Dict):
            parts = []
            for k, v in zip(node.keys, node.values):
                if k is None:  # ** unpack
                    parts.append(f"**{ast.get_source_segment(out, v)}")
                else:
                    parts.append(f"{ast.get_source_segment(out, k)}: {ast.get_source_segment(out, v)}")
            body = "{" + ", ".join(parts) + "}"
        else:
            parts = [ast.get_source_segment(out, e) or "" for e in node.elts]
            if isinstance(node, ast.List):
                body = "[" + ", ".join(parts) + "]"
            elif isinstance(node, ast.Set):
                body = "{" + ", ".join(parts) + "}"
            elif len(parts) == 1:
                body = "(" + parts[0] + ",)"
            else:
                body = "(" + ", ".join(parts) + ")"
        if "\n" not in body and len(body) <= max_len:
            out = out[:start] + body + out[end:]
    return out


def format_code(
    text: str, *, max_line_length: int = 88, collapse_literals: bool = True, one_line_defs: bool = True
) -> str:
    """The pfmt transform: collapse literals, then fold one-line bodies."""
    if collapse_literals:
        for _ in range(10):
            new = _collapse_pass(text, max_line_length)
            if new == text:
                break
            text = new
    if one_line_defs:
        text = _one_line_pass(text)
    return text


def _one_line_pass(text: str) -> str:
    """Fold single-statement function bodies onto the def line."""
    import ast

    kinds = (
        ast.Return,
        ast.Expr,
        ast.Pass,
        ast.Raise,
        ast.Assign,
        ast.AnnAssign,
        ast.AugAssign,
        ast.Import,
        ast.ImportFrom,
        ast.Delete,
        ast.Global,
        ast.Nonlocal,
        ast.Assert,
        ast.Break,
        ast.Continue,
    )
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return text
    offs = _line_offsets(text)
    cuts = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if len(node.body) != 1 or not isinstance(node.body[0], kinds):
            continue
        stmt = node.body[0]
        if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant) and isinstance(stmt.value.value, str):
            continue  # docstring stays on its line
        span = _whole_line_span(text, offs, stmt.lineno, stmt.col_offset, stmt.end_lineno, stmt.end_col_offset)
        if span is None:
            continue
        body_text = text[span[0] : span[1]].strip()
        def_start = offs[node.lineno - 1] + node.col_offset
        header = text[def_start : span[0]].rstrip("\n").rstrip()
        if not header.rstrip().endswith(":"):
            continue
        header = header[: header.rfind(":") + 1]
        cuts.append([def_start, span[1], f"{header} {body_text}\n"])
    return _splice(text, _spans_sorted(cuts))


def sort_code(text: str, *, alphabetical: bool = False) -> str:
    """Reorder top-level statements: docstring, __future__, imports,
    assignments, classes, functions, rest — moving verbatim byte blocks."""
    import ast

    try:
        tree = ast.parse(text)
    except SyntaxError:
        return text
    offs = _line_offsets(text)
    lines = text.splitlines(keepends=True)

    def block_span(node):
        start = offs[node.lineno - 1]
        # pull immediately-preceding comment lines into the block
        row = node.lineno - 1
        while row - 1 >= 0 and _COMMENT_RE.match(lines[row - 1]):
            row -= 1
            start -= len(lines[row])
        end = offs[node.end_lineno] if node.end_lineno < len(offs) else len(text)
        return start, end

    blocks = [(block_span(s), s) for s in tree.body]
    if not blocks:
        return text
    doc, future, imports, consts, classes, functions, rest = [], [], [], [], [], [], []
    for pos, (span, s) in enumerate(blocks):
        if (
            pos == 0
            and isinstance(s, ast.Expr)
            and isinstance(s.value, ast.Constant)
            and isinstance(s.value.value, str)
        ):
            doc.append((span, s))
        elif isinstance(s, ast.ImportFrom) and s.module == "__future__":
            future.append((span, s))
        elif isinstance(s, (ast.Import, ast.ImportFrom)):
            imports.append((span, s))
        elif isinstance(s, ast.ClassDef):
            classes.append((span, s))
        elif isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef)):
            functions.append((span, s))
        elif isinstance(s, (ast.Assign, ast.AnnAssign)):
            consts.append((span, s))
        else:
            rest.append((span, s))

    if alphabetical:
        classes.sort(key=lambda b: b[1].name)
        functions.sort(key=lambda b: b[1].name)
    ordered = doc + future + imports + consts + classes + functions + rest
    if [s for s, _ in ordered] == [s for _, s in blocks]:
        return text

    head = text[: blocks[0][0][0]]
    tail = text[blocks[-1][0][1] :]
    body = "".join(text[s:e].rstrip("\n") + "\n\n" for (s, e), _ in ordered)
    return head + body.rstrip("\n") + "\n" + ("" if tail.strip() else tail)


def strip_annotations(text: str) -> str:
    """Remove parameter, return and variable annotations via byte splices."""
    import ast

    try:
        tree = ast.parse(text)
    except SyntaxError:
        return text
    offs = _line_offsets(text)
    cuts: list[tuple[int, int, str | None]] = []

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for a in [*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs]:
                if a.annotation is None:
                    continue
                s = offs[a.lineno - 1] + a.end_col_offset
                e = offs[a.annotation.end_lineno - 1] + a.annotation.end_col_offset
                cuts.append((s, e, None))
            if node.returns is not None:
                line_start = offs[node.returns.lineno - 1]
                ann_start = line_start + node.returns.col_offset
                arrow = text.rfind("->", line_start, ann_start)
                if arrow >= 0:
                    while arrow > line_start and text[arrow - 1] in " \t":
                        arrow -= 1
                    e = offs[node.returns.end_lineno - 1] + node.returns.end_col_offset
                    cuts.append((arrow, e, None))
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            t = node.target
            s = offs[t.end_lineno - 1] + t.end_col_offset
            e = offs[node.annotation.end_lineno - 1] + node.annotation.end_col_offset
            cuts.append((s, e, None))  # "x : T = v" -> "x = v"

    out = text
    for start, end, repl in reversed(sorted(cuts)):
        out = out[:start] + (repl or "") + out[end:]
    return out


def fix_imports(text: str, *, sort: bool = False, remove_unused: bool = False, join_dedupe: bool = False) -> str:
    """Import hygiene in one byte-splicing pass.

    sort: regroup into __future__ / stdlib / third-party / relative,
    alphabetical inside each group.  remove_unused: drop aliases never
    referenced.  join_dedupe: fold duplicate entries.
    """
    import ast

    try:
        tree = ast.parse(text)
    except SyntaxError:
        return text
    offs = _line_offsets(text)
    import_nodes = [s for s in tree.body if isinstance(s, (ast.Import, ast.ImportFrom))]
    if not import_nodes:
        return text

    entries: list[tuple] = []  # ("import", module, asname) | ("from", module, name, asname)
    for node in import_nodes:
        if isinstance(node, ast.Import):
            for a in node.names:
                entries.append(("import", a.name, a.asname))
        else:
            module = "." * node.level + (node.module or "")
            for a in node.names:
                entries.append(("from", module, a.name, a.asname))

    if remove_unused:
        used: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Name):
                used.add(node.id)
        entries = [
            e
            for e in entries
            if (e[-1] or (e[1] if e[0] == "import" else e[2])) in used or (e[0] == "from" and e[2] == "*")
        ]

    if join_dedupe:
        seen, uniq = set(), []
        for e in entries:
            if e not in seen:
                seen.add(e)
                uniq.append(e)
        entries = uniq

    if sort:

        def bucket(e):
            module = e[1]
            if e[0] == "from":
                if module == "__future__":
                    return (0, module)
                if module.startswith("."):
                    return (3, module)
                if module.lstrip(".").split(".")[0] in STDLIB:
                    return (1, module)
                return (2, module)
            if module.split(".")[0] in STDLIB:
                return (1, module)
            return (2, module)

        entries.sort(key=bucket)

    block_lines = []
    for e in entries:
        if e[0] == "import":
            block_lines.append(f"import {e[1]}" + (f" as {e[2]}" if e[2] else ""))
        else:
            block_lines.append(f"from {e[1]} import {e[2]}" + (f" as {e[3]}" if e[3] else ""))
    block = "\n".join(block_lines) + "\n" if block_lines else ""

    # splice the original import statements out, then insert the block
    spans = []
    for node in import_nodes:
        start = offs[node.lineno - 1]
        end = offs[node.end_lineno] if node.end_lineno < len(offs) else len(text)
        spans.append([start, end])
    body = _splice(text, sorted([[s, e, ""] for s, e in spans]))

    # insert after shebang/coding/leading comments and the module docstring
    first = spans[0][0]
    insert = 0
    prefix = body[:first]
    for m in re.finditer(r"(?m)^(#[^\n]*\n|\s*\n)*", prefix):
        insert = m.end()
    if (
        tree.body
        and isinstance(tree.body[0], ast.Expr)
        and isinstance(tree.body[0].value, ast.Constant)
        and isinstance(tree.body[0].value.value, str)
        and tree.body[0] not in import_nodes
    ):
        doc = tree.body[0]
        insert = offs[doc.end_lineno] if doc.end_lineno < len(offs) else len(body)
    if insert > len(body):
        insert = 0
    if block:
        body = body[:insert] + block + body[insert:]
    return body


def dead_code_report(files, entry_points=("main",), include_dunder: bool = False) -> dict[str, str]:
    """Top-level definitions never referenced across *files* -> {name: file}."""
    import ast

    defined: dict[str, str] = {}
    referenced: set[str] = set(entry_points)
    for path in [Path(f) for f in files]:
        try:
            tree = ast.parse(Path(path).read_text(encoding="utf-8", errors="replace"))
        except (OSError, SyntaxError):
            continue
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and (
                include_dunder or not node.name.startswith("__")
            ):
                defined.setdefault(node.name, str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Name):
                referenced.add(node.id)
            elif isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
                referenced.add(node.value.id)
    return {name: path for name, path in defined.items() if name not in referenced}


# # tree-sitter bridge (lazy; uses whichever PyPI provider is installed)
# ---------------------------------------------------------------------------
TS_ALIASES: dict[str, str] = {
    "c++": "cpp",
    "cs": "c_sharp",
    "csharp": "c_sharp",
    "golang": "go",
    "htm": "html",
    "js": "javascript",
    "jsx": "javascript",
    "jsonc": "json",
    "kt": "kotlin",
    "md": "markdown",
    "py": "python",
    "rb": "ruby",
    "rs": "rust",
    "sh": "bash",
    "shell": "bash",
    "tex": "latex",
    "ts": "typescript",
    "yml": "yaml",
}


def _ts_provider() -> str:
    try:
        import tree_sitter_language_pack  # noqa: F401

        return "pack"
    except ImportError:
        pass
    try:
        import tspack  # noqa: F401

        return "tspack"
    except ImportError:
        pass
    try:
        import tree_sitter_languages  # noqa: F401

        return "languages"
    except ImportError:
        raise ImportError("no tree-sitter grammar provider installed; pip install tree-sitter-language-pack") from None


@functools.cache
def get_language(name: str):
    """The shared tree_sitter.Language for *name* (accepts tspack aliases)."""
    key = TS_ALIASES.get(name.strip().lower(), name.strip().lower())
    provider = _ts_provider()
    if provider == "pack":
        from tree_sitter_language_pack import get_language as _gl

        return _gl(key)
    if provider == "tspack":
        import tspack

        return tspack.get_language(key)
    import tree_sitter_languages

    return tree_sitter_languages.get_language(key)


def get_parser(name: str):
    """A fresh tree_sitter.Parser for *name* (parsers are stateful)."""
    from tree_sitter import Parser

    lang = get_language(name)
    try:
        return Parser(lang)
    except TypeError:  # tree-sitter < 0.22
        parser = Parser()
        parser.language = lang
        return parser


def has_language(name: str) -> bool:
    try:
        get_language(name)
        return True
    except Exception:
        return False
