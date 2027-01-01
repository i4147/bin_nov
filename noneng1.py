#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a Termux language-scanning CLI that detects non-English text files across a directory tree using a pluggable detection backend, running scans in a worker pool where each worker initializes its own detector, and optionally saving a report of matching paths.

## Goal
Scans files or directories (default: current directory) for text whose detected language is not English. Each file is decoded incrementally (UTF-8, UTF-8-sig, or UTF-16 by BOM; binary files with NUL bytes are skipped) and sampled in overlapping 4000-character windows; samples with too few letters or too many unprintable characters are ignored. Matches print immediately as they complete; afterwards the tool offers to save all matching paths to noneng.txt in the working directory. Typical use: finding translated docs in a project tree on Android.

## Interface
Constants: CHUNK_SIZE = 64 KiB (read granularity), DETECTION_SIZE = 4000 (sample length), MIN_LETTERS = 20 (minimum alphabetic characters per sample), module globals _BACKEND and _DETECTOR holding the per-worker backend state. dh exports used: MAX_WORKERS (imported as WORKERS, the pool size) and SKIP_DIRS (prune list).

Class ScanResult: frozen, slotted dataclass with path: Path, found: bool, languages: tuple[str, ...], error: str | None.

Functions:
- parse_arguments() -> argparse.Namespace: description "Detect non-English text in text-based files."; positional paths (nargs="*", type=Path); -b/--backend (choices pycld2, gcld3, langdetect, lingua, fast_langdetect, fasttext; default pycld2).
- create_detector(backend: str) -> Any: builds the backend object: the pycld2 module itself; a gcld3.NNetLanguageIdentifier limited to 0..4000 bytes; langdetect's DetectorFactory with seed 0; a lingua detector built from all languages; the fast_langdetect detect callable; or a fasttext model loaded from the FASTTEXT_MODEL environment variable (missing variable or unreadable path raises RuntimeError with a message naming FASTTEXT_MODEL). Unknown backends raise RuntimeError "Unsupported backend: X". Heavy libraries are imported lazily inside this function.
- validate_backend(backend: str) -> None: constructs a detector and logs "Language backend validated: {}" (import-time failure of an optional backend propagates).
- initialize_worker(backend: str) -> None: pool initializer setting the _BACKEND and _DETECTOR globals in each worker process.
- detect_language(text: str) -> str: dispatches on the worker global backend and returns a lowercase language code or name, or "unknown" when the backend yields nothing: pycld2 detect with bestEffort; gcld3 FindLanguage; langdetect detect; lingua detect_language_of; fast_langdetect detect returning either a dict with a lang/language key or a plain value; fasttext predict (newline-free text, top-1) with the label prefix stripped. An uninitialized backend raises RuntimeError "Worker backend is not initialized: X".
- is_english(language: str) -> bool: normalized value equals en, eng, or english, or starts with en_.
- is_usable_text(text: str) -> bool: non-empty, at least 20 alphabetic characters, and at least an 85 percent printable ratio (newline, CR, and tab count as printable).
- text_samples(path: Path) -> Iterator[str]: incremental decode-and-slice generator producing overlapping samples (window advances by half the sample length) as described in Goal; UnicodeError logs "Unable to decode file: PATH"; OSError raises RuntimeError("PATH: EXC").
- scan_file(path: Path) -> ScanResult: aggregates the set of distinct non-English, non-unknown languages across samples (sorted tuple); a detection error aborts that file with error "language detection failed: EXC"; any other exception becomes an error result with the message.
- collect_files(inputs: Iterable[Path]) -> list[Path]: expands user homes, skips symlinks, raises FileNotFoundError("Input path does not exist: X") for missing paths, deduplicates resolved file paths, and walks directories depth-first (stack-based) pruning SKIP_DIRS names and symlinks; per-directory and per-entry OSError logs "Unable to inspect directory {}: EXC" / "Unable to inspect {}: EXC" and continues.
- display_path(path: Path, base: Path) -> Path: relative to base when possible, else absolute.
- print_result(result: ScanResult, base: Path, matches: list[Path], failures: list[ScanResult]) -> None: error results are appended to failures and logged; found results append the displayed path to matches and print "PATH: non-English text detected (lang1, lang2)" with flush, plus an info log.
- print_worker_error(error: BaseException, failures: list[ScanResult]) -> None: logs "Worker failure: EXC" and records a synthetic ScanResult with path "<worker>".
- ask_to_save_report(matches: list[Path], report_path: Path) -> bool: no matches logs "No non-English text was detected." and returns False; otherwise prompts "Save the report to PATH? [y/N] " (EOF logs an error and returns False); accepts y or yes.
- save_report(matches: list[Path], report_path: Path) -> None: writes the sorted unique path strings, newline-joined with a final newline, via an explicit newline control; logs "Report saved to PATH"; OSError logs "Unable to save report PATH: EXC" and re-raises.
- main() -> int.

CLI behavior: no flags beyond paths and -b. Exit codes: 0 normal completion (including no files), 1 for initialization failure, scan failure, save failure, or any per-file/worker failures, 130 on KeyboardInterrupt (workers terminated and joined).

## Behavior & Invariants
- Backend validation happens in the parent process before scanning; each pool worker re-creates the detector via the initializer.
- Pool: multiprocessing.Pool with WORKERS processes, one apply_async per file, callback printing results as they finish, error_callback capturing worker exceptions; close then join; interruption terminates the pool.
- Logging uses loguru at info/warning/error levels with brace-style messages; the only stdout output is the per-match lines.
- Report path is fixed to "noneng.txt" in the current working directory; any exception during the save step returns exit code 1.

## Constraints
Stdlib: argparse, codecs, dataclasses, pathlib, typing, multiprocessing (imported in main). Third-party: dh (MAX_WORKERS, SKIP_DIRS); fast_langdetect and langdetect imported at module top; fasttext, gcld3, lingua, pycld2 imported lazily inside create_detector; loguru imported lazily throughout. from __future__ import annotations required. Shebang: #!/data/data/com.termux/files/usr/bin/env python. Keep the incremental BOM-aware decoder with the overlapping-window sampling, the deduplicating stack walk, and the callback-driven pool. Entry point under a __main__ guard calling SystemExit(main()).

## Known Issues
- The source imports a function named detect from both fast_langdetect and langdetect at module top, so the second import shadows the first; consequently the fast_langdetect backend actually calls langdetect's detect. The required behavior: the fast_langdetect backend must invoke the fast_langdetect implementation (keep a private reference to it, for example an aliased import), while the langdetect backend continues to use langdetect with DetectorFactory seeded to 0.
- Module import fails outright when fast_langdetect or langdetect is missing even when another backend is selected; the intended design keeps only backend libraries required lazily, so an unneeded missing backend must not prevent startup.
"""

from __future__ import annotations
import argparse
import codecs
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Iterable, Iterator

from dh import (
    MAX_WORKERS as WORKERS,
    SKIP_DIRS,
)
from fast_langdetect import detect
from langdetect import DetectorFactory, detect


CHUNK_SIZE: int = 64 * 1024
DETECTION_SIZE: int = 4000
MIN_LETTERS: int = 20
_BACKEND: str = ""
_DETECTOR: Any = None


@dataclass(frozen=True, slots=True)
class ScanResult:
    path: Path
    found: bool
    languages: tuple[str, ...]
    error: str | None


def parse_arguments() -> argparse.Namespace:

    parser = argparse.ArgumentParser(description="Detect non-English text in text-based files.")
    parser.add_argument(
        "paths", nargs="*", type=Path, help="Files or directories to scan. Defaults to the current directory."
    )
    parser.add_argument(
        "-b",
        "--backend",
        choices=("pycld2", "gcld3", "langdetect", "lingua", "fast_langdetect", "fasttext"),
        default="pycld2",
        help="Language-detection backend. Defaults to pycld2.",
    )
    return parser.parse_args()


def create_detector(backend: str) -> Any:

    import fasttext
    import gcld3
    from lingua import LanguageDetectorBuilder
    import pycld2

    if backend == "pycld2":
        return pycld2
    if backend == "gcld3":
        return gcld3.NNetLanguageIdentifier(min_num_bytes=0, max_num_bytes=DETECTION_SIZE)
    if backend == "langdetect":
        DetectorFactory.seed = 0
        return DetectorFactory
    if backend == "lingua":
        return LanguageDetectorBuilder.from_all_languages().build()
    if backend == "fast_langdetect":
        return detect
    if backend == "fasttext":
        model_path_text = __import__("os").environ.get("FASTTEXT_MODEL")
        if not model_path_text:
            msg = (
                "The fasttext backend requires FASTTEXT_MODEL to point to a "
                "valid fastText language-identification model."
            )
            raise RuntimeError(msg)
        model_path = Path(model_path_text).expanduser()
        if not model_path.is_file():
            msg = f"FASTTEXT_MODEL does not point to a readable file: {model_path}"
            raise RuntimeError(msg)
        return fasttext.load_model(str(model_path))
    msg = f"Unsupported backend: {backend}"
    raise RuntimeError(msg)


def validate_backend(backend: str) -> None:

    from loguru import logger

    create_detector(backend)
    logger.info("Language backend validated: {}", backend)


def initialize_worker(backend: str) -> None:
    global _BACKEND, _DETECTOR
    _BACKEND = backend
    _DETECTOR = create_detector(backend)


def detect_language(text: str) -> str:
    if _BACKEND == "pycld2":
        _, _, details = _DETECTOR.detect(text, bestEffort=True)
        if not details:
            return "unknown"
        return str(details[0][1]).lower()
    if _BACKEND == "gcld3":
        result = _DETECTOR.FindLanguage(text)
        return str(result.language).lower()
    if _BACKEND == "langdetect":
        return str(detect(text)).lower()
    if _BACKEND == "lingua":
        language = _DETECTOR.detect_language_of(text)
        if language is None:
            return "unknown"
        return str(language.name).lower()
    if _BACKEND == "fast_langdetect":
        result = _DETECTOR(text)
        if isinstance(result, dict):
            language = result.get("lang") or result.get("language")
            return str(language or "unknown").lower()
        return str(result).lower()
    if _BACKEND == "fasttext":
        labels, _ = _DETECTOR.predict(text.replace("\n", " "), k=1)
        if not labels:
            return "unknown"
        return str(labels[0]).removeprefix("__label__").lower()
    msg = f"Worker backend is not initialized: {_BACKEND}"
    raise RuntimeError(msg)


def is_english(language: str) -> bool:
    normalized = language.strip().lower()
    return normalized in {"en", "eng", "english"} or normalized.startswith("en_")


def is_usable_text(text: str) -> bool:
    if not text:
        return False
    letters = sum(character.isalpha() for character in text)
    if letters < MIN_LETTERS:
        return False
    printable = sum(character.isprintable() or character in "\n\r\t" for character in text)
    return printable / len(text) >= 0.85


def text_samples(path: Path) -> Iterator[str]:

    from loguru import logger

    try:
        with path.open("rb") as handle:
            first_chunk = handle.read(CHUNK_SIZE)
            if not first_chunk:
                return
            if first_chunk.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
                encoding = "utf-16"
            elif first_chunk.startswith(codecs.BOM_UTF8):
                encoding = "utf-8-sig"
            else:
                if b"\x00" in first_chunk:
                    return
                encoding = "utf-8"
            decoder = codecs.getincrementaldecoder(encoding)(errors="replace")
            pending = ""
            for raw_chunk in (first_chunk, *iter(lambda: handle.read(CHUNK_SIZE), b"")):
                decoded = decoder.decode(raw_chunk)
                if not decoded:
                    continue
                pending += decoded
                while len(pending) >= DETECTION_SIZE:
                    sample = pending[:DETECTION_SIZE]
                    pending = pending[DETECTION_SIZE // 2 :]
                    if is_usable_text(sample):
                        yield sample
            pending += decoder.decode(b"", final=True)
            if is_usable_text(pending):
                yield pending[:DETECTION_SIZE]
    except UnicodeError:
        logger.error("Unable to decode file: {}", path)
    except OSError as error:
        msg = f"{path}: {error}"
        raise RuntimeError(msg) from error


def scan_file(path: Path) -> ScanResult:
    languages: set[str] = set()
    try:
        for sample in text_samples(path):
            try:
                language = detect_language(sample)
            except Exception as error:
                return ScanResult(path=path, found=False, languages=(), error=f"language detection failed: {error}")
            if language != "unknown" and not is_english(language):
                languages.add(language)
        return ScanResult(path=path, found=bool(languages), languages=tuple(sorted(languages)), error=None)
    except Exception as error:
        return ScanResult(path=path, found=False, languages=(), error=str(error))


def collect_files(inputs: Iterable[Path]) -> list[Path]:

    from loguru import logger

    files: dict[Path, Path] = {}
    pending: list[Path] = []
    for input_path in inputs:
        candidate = input_path.expanduser()
        if candidate.is_symlink():
            continue
        if not candidate.exists():
            msg = f"Input path does not exist: {candidate}"
            raise FileNotFoundError(msg)
        if candidate.is_file():
            resolved = candidate.resolve()
            files.setdefault(resolved, resolved)
            continue
        if candidate.is_dir():
            pending.append(candidate)
            continue
    while pending:
        directory = pending.pop()
        if directory.is_symlink():
            continue
        try:
            entries = directory.iterdir()
        except OSError as error:
            logger.error("Unable to inspect directory {}: {}", directory, error)
            continue
        try:
            for child in entries:
                try:
                    if child.is_symlink():
                        continue
                    if child.is_dir():
                        if child.name in SKIP_DIRS:
                            continue
                        pending.append(child)
                        continue
                    if child.is_file():
                        resolved = child.resolve()
                        files.setdefault(resolved, resolved)
                except OSError as error:
                    logger.error("Unable to inspect {}: {}", child, error)
        except OSError as error:
            logger.error("Unable to enumerate directory {}: {}", directory, error)
    return list(files.values())


def display_path(path: Path, base: Path) -> Path:
    try:
        return path.relative_to(base)
    except ValueError:
        return path


def print_result(result: ScanResult, base: Path, matches: list[Path], failures: list[ScanResult]) -> None:

    from loguru import logger

    shown_path = display_path(result.path, base)
    if result.error is not None:
        failures.append(result)
        logger.error("{}: {}", shown_path, result.error)
        return
    if result.found:
        matches.append(shown_path)
        print(f"{shown_path}: non-English text detected ({', '.join(result.languages)})", flush=True)
        logger.info("Non-English text found in {}", shown_path)


def print_worker_error(error: BaseException, failures: list[ScanResult]) -> None:

    from loguru import logger

    logger.error("Worker failure: {}", error)
    failures.append(ScanResult(path=Path("<worker>"), found=False, languages=(), error=str(error)))


def ask_to_save_report(matches: list[Path], report_path: Path) -> bool:

    from loguru import logger

    if not matches:
        logger.info("No non-English text was detected.")
        return False
    try:
        answer = input(f"Save the report to {report_path}? [y/N] ").strip().lower()
    except EOFError:
        logger.error("Unable to read report confirmation from standard input.")
        return False
    return answer in {"y", "yes"}


def save_report(matches: list[Path], report_path: Path) -> None:

    from loguru import logger

    try:
        unique_matches = sorted({str(path) for path in matches})
        with report_path.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write("\n".join(unique_matches))
            handle.write("\n")
        logger.info("Report saved to {}", report_path)
    except OSError as error:
        logger.error("Unable to save report {}: {}", report_path, error)
        raise


def main() -> int:

    import multiprocessing
    from loguru import logger

    arguments = parse_arguments()
    base = Path.cwd()
    try:
        validate_backend(arguments.backend)
        inputs = arguments.paths or [base]
        files = collect_files(inputs)
    except Exception as error:
        logger.error("Initialization failed: {}", error)
        return 1
    if not files:
        logger.warning("No files were found to scan.")
        return 0
    logger.info("Scanning {} file(s) with {} worker(s) using {}", len(files), WORKERS, arguments.backend)
    matches: list[Path] = []
    failures: list[ScanResult] = []
    pool = multiprocessing.Pool(processes=WORKERS, initializer=initialize_worker, initargs=(arguments.backend,))
    try:
        for file_path in files:
            pool.apply_async(
                scan_file,
                (file_path,),
                callback=lambda result: print_result(result, base, matches, failures),
                error_callback=lambda error: print_worker_error(error, failures),
            )
        pool.close()
        pool.join()
    except KeyboardInterrupt:
        logger.error("Interrupted by user; terminating workers.")
        pool.terminate()
        pool.join()
        return 130
    except Exception as error:
        logger.error("Scanning failed: {}", error)
        pool.terminate()
        pool.join()
        return 1
    report_path = base / "noneng.txt"
    try:
        if ask_to_save_report(matches, report_path):
            save_report(matches, report_path)
    except Exception:
        return 1
    if failures:
        logger.error("{} file(s) failed during scanning.", len(failures))
        return 1
    logger.info("Scan complete: {} file(s) contained non-English text.", len(matches))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
