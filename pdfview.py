#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux terminal pager that finds PDF files, extracts their text page by page with a selectable backend (optionally parallel), and displays it in screen-sized parts with keyboard navigation.

## Goal
Given PDF files or directories, the tool locates PDFs (case-insensitive .pdf suffix), extracts text per page using pdfminer.six, pypdf, PyMuPDF, or a Ghostscript-plus-Tesseract OCR system fallback, splits the text into terminal-sized screens, and shows them in an interactive cbreak-mode pager (or dumps plain text when not attached to a TTY). Multiple inputs are paged sequentially. Exit codes: 0 on success, 130 on Ctrl-C, 1 on any fatal error.

## Interface
Constants: WORKERS = 8 (default extraction worker count); PDF_SUFFIXES = frozenset({".pdf"}); _RGLIB_SKIP_DIRS = set of pruned directory names (.git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle).

Dataclasses (frozen, slots):
- InputFile(path: Path, backend: str, page_count: int) — declared contract, currently unreferenced (see Known Issues).
- ScreenPart(page_number: int, part_number: int, part_count: int, text: str) — one terminal screen of one page.

Functions:
- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: recursive scandir glob, never follows symlinks, prunes skip_dirs (default _RGLIB_SKIP_DIRS); patterns containing a slash delegate to Path.rglob; returns entries whose names match the fnmatch pattern.
- render_screen(part: ScreenPart, screen_index: int, screen_count: int) -> None: clears the screen, writes the title "Page N | Part i/m | Screen i/n", a rule of box-drawing dash characters repeated min(len(title), columns) times, then the text and a newline, flushed.
- parse_arguments(argv: Sequence[str]) -> argparse.Namespace.
- configure_logging(level: str) -> None: loguru with all handlers removed and a single stderr sink at the given level, enqueue disabled.
- unique_paths(paths: Iterable[Path]) -> Iterator[Path]; find_pdf_files(paths: Sequence[Path], recursive: bool) -> list[Path] (deduplicated, resolved, sorted).
- executable_exists(name: str) -> bool; importable(module_name: str) -> bool; usable_python_backends() -> list[str]; usable_system_backend() -> bool; resolve_backend(requested: str) -> str.
- page_count_pdfminer(path) / page_count_pypdf(path) / page_count_pymupdf(path) / page_count_pdfinfo(path) -> int; get_page_count(path: Path, backend: str) -> int.
- extract_pdfminer_page / extract_pypdf_page / extract_pymupdf_page / extract_system_page, each (path: Path, page_number: int) -> str (1-based page numbers).
- extract_page(task: tuple[str, int, str]) -> str: dispatch on backend name; unknown backend raises RuntimeError.
- terminal_size() -> tuple[int, int]: shutil.get_terminal_size with (80, 24) fallback, columns clamped to at least 20, rows to at least 5.
- wrap_text(value: str, width: int) -> list[str]; split_into_screen_parts(page_number: int, text: str, columns: int, rows: int) -> list[ScreenPart]; make_screen_parts(page_text: Sequence[str]) -> list[ScreenPart].
- clear_screen() -> None: writes the ANSI clear-screen and cursor-home sequences (ESC[2J and ESC[H).
- read_key() -> str; pager(parts: Sequence[ScreenPart]) -> None.
- extract_file(path: Path, backend: str, workers: int) -> list[str]; process_file(path: Path, requested_backend: str, workers: int) -> None; main(argv: Sequence[str]) -> int.

CLI contract (prog name is the script name; description "Display extracted PDF text in a scrollable terminal pager."): positional paths, nargs *, type Path, PDF files or directories defaulting to the current directory; -b/--backend default "pdfminer", choices pdfminer, pypdf, pymupdf, system, auto; --workers type int default 8; --no-recursive store_true (do not search directories recursively); --log-level choices TRACE DEBUG INFO WARNING ERROR CRITICAL, default WARNING.

## Behavior & Invariants
File discovery: empty path list means the current directory. Non-recursive mode only looks at direct files and direct children of directories (non-symlink files with a .pdf suffix, compared lowercase); recursive mode walks with rglob. Symlinks are always skipped; every kept path is resolved and deduplicated; missing or unsupported paths log a warning (recursive) or are ignored silently (non-recursive). Results are sorted.

Backend resolution: "auto" picks the first available Python backend in the order pdfminer, pypdf, pymupdf (fitz), else the system OCR pair when both gs and tesseract exist, else raises RuntimeError advising installation of pdfminer.six, pypdf or pymupdf, or gs and tesseract. An explicitly requested backend is validated (importability for Python backends, both tools for system); an unavailable Python backend falls back to the system backend with a warning; a fully unavailable request raises RuntimeError.

Page counting: pdfminer counts PDFPage.get_pages from a binary handle; pypdf uses PdfReader(strict=False) page count; pymupdf uses fitz page_count with the document closed in a finally block; system mode shells out to pdfinfo and parses the Pages key (positive int required, otherwise RuntimeError; missing pdfinfo is RuntimeError). Unknown backends raise RuntimeError.

Extraction: pdfminer uses extract_text_to_fp with LAParams, restricting to the single 0-based page, codec utf-8; pypdf returns extract_text() or an empty string; pymupdf returns get_text("text") or an empty string, closing the document in a finally block; system mode renders the page to a grayscale PNG at 200 dpi with gs (-q -dSAFER -dBATCH -dNOPAUSE -sDEVICE=pnggray, first and last page pinned, output into a TemporaryDirectory prefixed pdf-screen-) then runs tesseract to stdout with --dpi 200 --psm 3; missing tools raise RuntimeError naming them, and subprocess failures propagate via check=True. Pages are extracted through a ProcessPoolExecutor with max_workers equal to the --workers value, mapping extract_page over (path string, 1-based page, backend) tasks with chunksize 1; the returned list preserves page order.

Paging: text is wrapped per line with textwrap (replace_whitespace off, drop_whitespace off, long words broken, hyphens not split), CRLF and CR normalized to LF, trailing blank lines dropped, an all-empty result yields a single empty line. Each page is cut into chunks of max(1, rows minus 2 header lines) wrapped lines, and part_count is filled in afterwards; make_screen_parts sizes once from terminal_size and numbers pages from 1. The pager warns and returns when there are no parts; with a non-TTY stdin or stdout it prints every part behind a "=== Page N ===" header. Interactive mode puts the terminal in cbreak mode (tty.setcbreak), renders part by part, and maps keys: q or the Ctrl-C character quits; pagedown, down arrow or space advance; pageup, up arrow or b go back; home goes to the first and end to the last screen (index clamped to bounds). Escape sequences are decoded from ESC-prefixed reads (5 leads to pageup, 6 to pagedown, A to up, B to down, H to home, F to end, anything else to escape). On exit the original termios settings are restored with TCSADRAIN and the screen is cleared.

process_file: resolves the backend, extracts, and on any extraction failure retries with the system backend when the request was not already system and the system pair is usable (logging the original exception), otherwise re-raises. Zero extracted pages raises RuntimeError naming the file. The file path is printed before paging.

main: parses arguments, configures logging, validates that workers is at least 1 (ValueError otherwise), discovers files (FileNotFoundError when none), and pages each file in order, returning 0. The module entry guard converts KeyboardInterrupt to exit 130 with an "Interrupted." log and any other exception to exit 1 with a full traceback log.

## Constraints
; from __future__ import annotations. Stdlib: argparse, dataclasses, fnmatch, io.StringIO, os, pathlib, shutil, subprocess, sys, tempfile, termios, textwrap, tty, typing, concurrent.futures.ProcessPoolExecutor. Third-party: loguru (module-level logger); pdfminer.six, pypdf and PyMuPDF (fitz) are imported lazily inside the functions that use them so that backends stay optional. System mode additionally requires the external binaries gs, tesseract and pdfinfo (page counting only).

## Known Issues
- The InputFile dataclass is declared but never used; keep it as part of the declared contract or drop it, but it must not affect behavior.
- In extract_pdfminer_page a page iterator is built but unused; only extract_text_to_fp output matters. Implement the extraction directly without the dead variable.
"""

from __future__ import annotations
import argparse
from dataclasses import dataclass
from fnmatch import fnmatchcase
from io import StringIO
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import termios
import textwrap
import tty
from typing import Iterable, Iterator, Sequence

from loguru import logger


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


WORKERS: int = 8
PDF_SUFFIXES: frozenset[str] = frozenset({".pdf"})


@dataclass(frozen=True, slots=True)
class InputFile:
    path: Path
    backend: str
    page_count: int


@dataclass(frozen=True, slots=True)
class ScreenPart:
    page_number: int
    part_number: int
    part_count: int
    text: str


def render_screen(part: ScreenPart, screen_index: int, screen_count: int) -> None:
    clear_screen()
    title: str = (
        f"Page {part.page_number} | Part {part.part_number}/{part.part_count} "
        f"| Screen {screen_index + 1}/{screen_count}"
    )

    sys.stdout.write(f"{title}\n{'─' * min(len(title), terminal_size()[0])}\n")
    sys.stdout.write(part.text)
    sys.stdout.write("\n")
    sys.stdout.flush()


def parse_arguments(argv: Sequence[str]) -> argparse.Namespace:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(
        description="Display extracted PDF text in a scrollable terminal pager."
    )
    parser.add_argument(
        "paths", nargs="*", type=Path, help="PDF files or directories. Defaults to the current directory."
    )
    parser.add_argument(
        "-b",
        "--backend",
        default="pdfminer",
        choices=("pdfminer", "pypdf", "pymupdf", "system", "auto"),
        help=(
            "Text extraction backend. The default is pdfminer. 'auto' tries Python libraries and then system OCR tools."
        ),
    )
    parser.add_argument(
        "--workers", type=int, default=WORKERS, help=f"Number of extraction workers; default: {WORKERS}."
    )
    parser.add_argument(
        "--no-recursive", action="store_true", help="Do not recursively search directories for PDF files."
    )
    parser.add_argument(
        "--log-level",
        choices=("TRACE", "DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"),
        default="WARNING",
        help="Loguru log level; default: WARNING.",
    )
    return parser.parse_args(argv)


def configure_logging(level: str) -> None:
    logger.remove()
    logger.add(sys.stderr, level=level, enqueue=False)


def unique_paths(paths: Iterable[Path]) -> Iterator[Path]:
    seen: set[Path] = set()

    for raw_path in paths:
        path: Path = raw_path.expanduser()

        if path.is_symlink():
            logger.debug("Skipping symlink: {}", path)
            continue

        if path.is_file():
            if path.suffix.lower() in PDF_SUFFIXES:
                resolved: Path = path.resolve()
                if resolved not in seen:
                    seen.add(resolved)
                    yield resolved
            continue

        if not path.is_dir():
            logger.warning("Ignoring missing or unsupported path: {}", path)
            continue

        iterator: Iterable[Path] = rglob(path, "*")
        for child in iterator:
            if child.is_symlink():
                continue
            if child.is_file() and child.suffix.lower() in PDF_SUFFIXES:
                resolved = child.resolve()
                if resolved not in seen:
                    seen.add(resolved)
                    yield resolved


def find_pdf_files(paths: Sequence[Path], recursive: bool) -> list[Path]:
    if not paths:
        paths = (Path.cwd(),)

    if not recursive:
        result: list[Path] = []
        seen: set[Path] = set()

        for raw_path in paths:
            path: Path = raw_path.expanduser()

            if path.is_symlink():
                continue

            if path.is_file() and path.suffix.lower() in PDF_SUFFIXES:
                resolved: Path = path.resolve()
                if resolved not in seen:
                    seen.add(resolved)
                    result.append(resolved)
                continue

            if path.is_dir():
                for child in path.iterdir():
                    if not child.is_symlink() and child.is_file() and child.suffix.lower() in PDF_SUFFIXES:
                        resolved = child.resolve()
                        if resolved not in seen:
                            seen.add(resolved)
                            result.append(resolved)

        return sorted(result)

    return sorted(unique_paths(paths))


def executable_exists(name: str) -> bool:
    return shutil.which(name) is not None


def importable(module_name: str) -> bool:
    try:
        __import__(module_name)
    except ImportError:
        return False
    return True


def usable_python_backends() -> list[str]:
    result: list[str] = []

    if importable("pdfminer"):
        result.append("pdfminer")
    if importable("pypdf"):
        result.append("pypdf")
    if importable("fitz"):
        result.append("pymupdf")

    return result


def usable_system_backend() -> bool:
    return executable_exists("gs") and executable_exists("tesseract")


def resolve_backend(requested: str) -> str:
    if requested == "auto":
        available: list[str] = usable_python_backends()
        if available:
            return available[0]
        if usable_system_backend():
            return "system"
        raise RuntimeError(
            "No usable Python PDF library or system OCR tool was found. "
            "Install pdfminer.six, pypdf, or pymupdf; or install gs and tesseract."
        )

    if requested == "pdfminer" and importable("pdfminer"):
        return requested

    if requested == "pypdf" and importable("pypdf"):
        return requested

    if requested == "pymupdf" and importable("fitz"):
        return requested

    if requested == "system" and usable_system_backend():
        return requested

    if requested != "system" and usable_system_backend():
        logger.warning("Requested backend '{}' is unavailable; using system OCR fallback.", requested)
        return "system"

    raise RuntimeError(f"Backend '{requested}' is unavailable and no system OCR fallback exists.")


def page_count_pdfminer(path: Path) -> int:

    from pdfminer.pdfpage import PDFPage

    with path.open("rb") as handle:
        count: int = sum(1 for _ in PDFPage.get_pages(handle))
    return count


def page_count_pypdf(path: Path) -> int:

    from pypdf import PdfReader

    reader: PdfReader = PdfReader(str(path), strict=False)
    return len(reader.pages)


def page_count_pymupdf(path: Path) -> int:

    import fitz

    document = fitz.open(str(path))
    try:
        return document.page_count
    finally:
        document.close()


def page_count_pdfinfo(path: Path) -> int:
    if not executable_exists("pdfinfo"):
        raise RuntimeError("pdfinfo is required to count pages for system OCR.")

    completed: subprocess.CompletedProcess[str] = subprocess.run(
        ["pdfinfo", str(path)], check=True, capture_output=True, text=True
    )

    for line in completed.stdout.splitlines():
        key, separator, value = line.partition(":")
        if separator and key.strip().lower() == "pages":
            count: int = int(value.strip())
            if count > 0:
                return count

    raise RuntimeError(f"pdfinfo did not report a valid page count for {path}")


def get_page_count(path: Path, backend: str) -> int:
    if backend == "pdfminer":
        return page_count_pdfminer(path)
    if backend == "pypdf":
        return page_count_pypdf(path)
    if backend == "pymupdf":
        return page_count_pymupdf(path)
    if backend == "system":
        return page_count_pdfinfo(path)
    raise RuntimeError(f"Unknown backend: {backend}")


def extract_pdfminer_page(path: Path, page_number: int) -> str:

    from pdfminer.high_level import extract_text_to_fp
    from pdfminer.layout import LAParams
    from pdfminer.pdfpage import PDFPage

    output: StringIO = StringIO()

    with path.open("rb") as handle:
        pages = PDFPage.get_pages(handle, pagenos={page_number - 1}, check_extractable=False)
        extract_text_to_fp(handle, output, laparams=LAParams(), page_numbers=[page_number - 1], codec="utf-8")

    return output.getvalue()


def extract_pypdf_page(path: Path, page_number: int) -> str:

    from pypdf import PdfReader

    reader: PdfReader = PdfReader(str(path), strict=False)
    page = reader.pages[page_number - 1]
    return page.extract_text() or ""


def extract_pymupdf_page(path: Path, page_number: int) -> str:

    import fitz

    document = fitz.open(str(path))
    try:
        page = document.load_page(page_number - 1)
        return page.get_text("text") or ""
    finally:
        document.close()


def extract_system_page(path: Path, page_number: int) -> str:
    required_tools: tuple[str, ...] = ("gs", "tesseract")
    missing: list[str] = [tool for tool in required_tools if not executable_exists(tool)]
    if missing:
        raise RuntimeError(f"System OCR backend requires missing tools: {', '.join(missing)}")

    with tempfile.TemporaryDirectory(prefix="pdf-screen-") as temporary_directory:
        image_path: Path = Path(temporary_directory) / "page.png"

        gs_command: list[str] = [
            "gs",
            "-q",
            "-dSAFER",
            "-dBATCH",
            "-dNOPAUSE",
            "-sDEVICE=pnggray",
            "-r200",
            f"-dFirstPage={page_number}",
            f"-dLastPage={page_number}",
            f"-sOutputFile={image_path}",
            str(path),
        ]
        subprocess.run(gs_command, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)

        tesseract_command: list[str] = ["tesseract", str(image_path), "stdout", "--dpi", "200", "--psm", "3"]
        completed: subprocess.CompletedProcess[str] = subprocess.run(
            tesseract_command, check=True, capture_output=True, text=True, errors="replace"
        )

    return completed.stdout


def extract_page(task: tuple[str, int, str]) -> str:
    path_string, page_number, backend = task
    path: Path = Path(path_string)

    if backend == "pdfminer":
        return extract_pdfminer_page(path, page_number)
    if backend == "pypdf":
        return extract_pypdf_page(path, page_number)
    if backend == "pymupdf":
        return extract_pymupdf_page(path, page_number)
    if backend == "system":
        return extract_system_page(path, page_number)

    raise RuntimeError(f"Unknown backend: {backend}")


def terminal_size() -> tuple[int, int]:
    size: os.terminal_size = shutil.get_terminal_size((80, 24))
    columns: int = max(20, size.columns)
    rows: int = max(5, size.lines)
    return columns, rows


def wrap_text(value: str, width: int) -> list[str]:
    normalized: str = value.replace("\r\n", "\n").replace("\r", "\n")
    result: list[str] = []

    for line in normalized.split("\n"):
        if not line:
            result.append("")
            continue

        result.extend(
            textwrap.wrap(
                line,
                width=width,
                replace_whitespace=False,
                drop_whitespace=False,
                break_long_words=True,
                break_on_hyphens=False,
            )
            or [""]
        )

    while result and result[-1] == "":
        result.pop()

    return result or [""]


def split_into_screen_parts(page_number: int, text: str, columns: int, rows: int) -> list[ScreenPart]:
    header_lines: int = 2
    usable_lines: int = max(1, rows - header_lines)
    wrapped: list[str] = wrap_text(text, columns)

    parts: list[ScreenPart] = [
        ScreenPart(page_number, index + 1, 0, "\n".join(chunk))
        for index, start in enumerate(range(0, len(wrapped), usable_lines))
        for chunk in [wrapped[start : start + usable_lines]]
    ]

    part_count: int = len(parts)
    return [
        ScreenPart(page_number=part.page_number, part_number=part.part_number, part_count=part_count, text=part.text)
        for part in parts
    ]


def make_screen_parts(page_text: Sequence[str]) -> list[ScreenPart]:
    columns, rows = terminal_size()
    result: list[ScreenPart] = []

    for page_number, text in enumerate(page_text, start=1):
        result.extend(split_into_screen_parts(page_number=page_number, text=text, columns=columns, rows=rows))

    return result


def clear_screen() -> None:
    sys.stdout.write("\033[2J\033[H")


def read_key() -> str:
    character: str = sys.stdin.read(1)

    if character != "\033":
        return character

    sequence: str = character + sys.stdin.read(1)
    if sequence == "\033[":
        sequence += sys.stdin.read(1)

        if sequence.endswith("5"):
            sequence += sys.stdin.read(1)
            return "pageup"

        if sequence.endswith("6"):
            sequence += sys.stdin.read(1)
            return "pagedown"

        if sequence.endswith("A"):
            return "up"

        if sequence.endswith("B"):
            return "down"

        if sequence.endswith("H"):
            return "home"

        if sequence.endswith("F"):
            return "end"

    return "escape"


def pager(parts: Sequence[ScreenPart]) -> None:
    if not parts:
        logger.warning("No text was extracted.")
        return

    if not sys.stdin.isatty() or not sys.stdout.isatty():
        for part in parts:
            print(f"\n=== Page {part.page_number} ===")
            print(part.text)
        return

    file_descriptor: int = sys.stdin.fileno()
    original_settings = termios.tcgetattr(file_descriptor)

    try:
        tty.setcbreak(file_descriptor)
        index: int = 0

        while True:
            render_screen(parts[index], index, len(parts))
            key: str = read_key().lower()

            if key in {"q", "\x03"}:
                break
            if key in {"pagedown", "down", " "}:
                index = min(index + 1, len(parts) - 1)
            elif key in {"pageup", "up", "b"}:
                index = max(index - 1, 0)
            elif key == "home":
                index = 0
            elif key == "end":
                index = len(parts) - 1
    finally:
        termios.tcsetattr(file_descriptor, termios.TCSADRAIN, original_settings)
        clear_screen()


def extract_file(path: Path, backend: str, workers: int) -> list[str]:
    from concurrent.futures import ProcessPoolExecutor

    page_count: int = get_page_count(path, backend)
    logger.info("Extracting {} pages from {} with {}", page_count, path, backend)

    tasks: list[tuple[str, int, str]] = [(str(path), page_number, backend) for page_number in range(1, page_count + 1)]

    with ProcessPoolExecutor(max_workers=workers) as executor:
        return list(executor.map(extract_page, tasks, chunksize=1))


def process_file(path: Path, requested_backend: str, workers: int) -> None:
    backend: str = resolve_backend(requested_backend)
    logger.info("Opening {} using backend {}", path, backend)

    try:
        page_text: list[str] = extract_file(path, backend, workers)
    except Exception:
        if requested_backend != "system" and usable_system_backend():
            logger.exception("Backend '{}' failed for {}; retrying with system OCR.", backend, path)
            page_text = extract_file(path, "system", workers)
        else:
            raise

    if len(page_text) == 0:
        raise RuntimeError(f"No pages found in PDF: {path}")

    print(f"\n{path}\n")
    pager(make_screen_parts(page_text))


def main(argv: Sequence[str]) -> int:
    arguments: argparse.Namespace = parse_arguments(argv)
    configure_logging(arguments.log_level)

    if arguments.workers < 1:
        raise ValueError("--workers must be at least 1")

    paths: list[Path] = find_pdf_files(arguments.paths, recursive=not arguments.no_recursive)

    if not paths:
        raise FileNotFoundError("No PDF files were found.")

    for path in paths:
        process_file(path=path, requested_backend=arguments.backend, workers=arguments.workers)

    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main(sys.argv[1:]))
    except KeyboardInterrupt:
        logger.error("Interrupted.")
        raise SystemExit(130)
    except Exception:
        logger.exception("Fatal error.")
        raise SystemExit(1)
