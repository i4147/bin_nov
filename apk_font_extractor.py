#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement an APK font extractor for Termux that scans APK files (or directories of them), pulls out every embedded .ttf/.woff/.woff2 font, renames it from its fontTools metadata to a canonical Family-Style file name, deduplicates, and writes everything to an output directory using a multiprocessing pool of 8 workers.

## Goal
Recover font files buried inside Android APK archives: `apk_font_extractor.py [inputs...] [-o OUT] [-v]`. Default input is the current directory (recursive), default output directory /sdcard/_static/fonts. `main() -> int` returns 0 normally, 1 when the output directory cannot be created or a fatal error occurs, 130 on KeyboardInterrupt (printing "Interrupted by user"); entry `raise SystemExit(main())`.

## Interface
Constants: WORKERS = 8; DEFAULT_OUTPUT_DIR = Path("/sdcard/_static/fonts"); FONT_EXTENSIONS = frozenset({".ttf", ".woff", ".woff2"}); APK_TIMEOUT_SECONDS = 600. `_RGLIB_SKIP_DIRS` is the standard heavy-dir skip set (.git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle).

Dataclass `FontInfo` with fields family_name: str, style_name: str, weight: int, is_italic: bool, extension: str, original_path: Path (default empty Path).

Class `APKFontExtractor` (class attribute FONT_EXTENSIONS = the module constant):
- `__init__(self, output_dir: Path = DEFAULT_OUTPUT_DIR) -> None` — wraps output_dir in Path, mkdir parents, initializes processed_fonts dict (key to saved-path), prints an initialization line naming the output dir and worker count.
- `_find_apk_files(paths: list[Path]) -> list[Path]` — file inputs count when their lowercase suffix is .apk; directory inputs are walked with rglob(path, "*.apk"); returns the list, logging each find at debug and printing the total count.
- `_extract_fonts_from_apk(apk_path: Path) -> list[tuple[Path, bytes, str]]` — opens the APK as a zip; for every entry whose internal path suffix (lowercased) is in FONT_EXTENSIONS, reads its bytes (read failures log a WARNING and skip the entry); returns (internal path, font bytes, lowercase suffix) tuples. BadZipFile logs "Invalid APK file"; any other zip error logs and returns what was gathered so far.
- `_get_font_metadata(font_data: bytes) -> FontInfo | None` — loads the font with fontTools.ttLib.TTFont from the in-memory bytes. Defaults: family "Unknown", style "Regular", weight 400, not italic. From the "name" table: best family name via getBestFamilyName(); style via getName(2, 3, 1, 1033) (name ID 2, Windows platform, English); italic when "italic" appears in the lowercased style. From the "OS/2" table weight = usWeightClass; without OS/2 the weight is inferred from lowercase style substrings: thin 100, extralight/ultralight 200, light 300, medium 500, semibold/demibold 600, bold 700, extrabold/ultrabold 800, black/heavy 900. Extension derived from the leading four bytes: OTTO gives .otf, wOFF gives .woff, wOF2 gives .woff2, otherwise .ttf. Any parse failure logs a WARNING and returns None; the font object is always closed.
- `_generate_font_filename(font_info: FontInfo) -> str` — sanitize family and style separately: strip characters other than word characters, whitespace, and hyphens, then collapse whitespace runs to single hyphens. If the sanitized style (lowercased) is regular, normal, medium, or empty, replace it from the weight: at most 300 gives Light, at least 700 gives Bold, otherwise Regular. Append "-Italic" when the font is italic and the style does not already contain italic (case-insensitive). Result: family hyphen style hyphen extension.
- `_handle_duplicate_filename(filename, source_apk, font_data) -> str` — if the target path does not exist return the filename unchanged; if an existing file is the same font (see next) report "Font already exists" and reuse the name; otherwise try base-N.ext (N = 2, 3, ...) until free.
- `_is_same_font(existing_path: Path, source_apk: Path, font_data: bytes) -> bool` — same only when the existing file's size equals len(font_data) and the key "APKname-size" is present in processed_fonts; stat failures make it not-same.
- `_save_font(font_data: bytes, filename: str, source_apk: Path) -> Path | None` — resolve duplicates, write bytes to output_dir/final name, print "Saved font: <name>", record processed_fonts key, return the path; write failure logs ERROR and returns None.
- `_process_apk(apk_path: Path) -> int` — print "Processing APK: <name>"; extract candidates; per font get metadata: when metadata succeeds, override font_info.original_path with the internal path and force font_info.extension to the zip-entry suffix (the archive's suffix wins over the magic-byte guess), then generate the canonical filename; when metadata fails, fall back to the original entry file name. Save; count successes; print "Extracted <n> font(s) from <name>"; return the count.
- `process(input_paths: list[Path] | None = None) -> int` — None defaults to [current working directory]; string inputs are converted to Path. Find APKs; none found logs a WARNING and returns 0. Run a multiprocessing.Pool(processes=WORKERS), submitting _process_apk per APK via apply_async, then collect with result.get(timeout=APK_TIMEOUT_SECONDS): TimeoutError logs "Timeout processing <name>", other per-APK exceptions log and continue; pool-level failure logs "Error in parallel processing". Prints "Total fonts extracted: <total>" and returns the total.
- `parse_arguments() -> argparse.Namespace` — description "Extract .ttf, .woff, and .woff2 fonts from APK files using a fixed pool of 8 workers.", RawDescriptionHelpFormatter, epilog with the four usage examples (recursive cwd scan, explicit APK list, directory list, custom output). Flags: positional `inputs` nargs="*" (APK files or directories); `-o/--output` type Path default DEFAULT_OUTPUT_DIR; `-v/--verbose` store_true.
- `main() -> int` — configure loguru: remove handlers, add sys.stderr sink at DEBUG when verbose else INFO. Create the output directory (failure logs ERROR and returns 1). Construct APKFontExtractor and process the inputs; a positive total prints "Successfully extracted <n> font(s)", zero logs a WARNING "No fonts were extracted"; return 0; KeyboardInterrupt -> print and return 130; fatal exception logs and returns 1.

## Behavior and Invariants
- Never modifies the APKs; all output goes to the output directory; fonts with metadata get canonical names, damaged fonts still get extracted under their original entry names.
- Duplicate handling never overwrites: new variants get -2, -3 suffixes; identical re-extractions are detected via the size-plus-source key.
- The pool is fixed at WORKERS processes; per-APK work is isolated so one corrupt APK cannot abort the run; every APK gets a per-result timeout of APK_TIMEOUT_SECONDS.
- Progress is printed per APK and totaled at the end; loguru handles debug/warning/error messages.

## Constraints
- Stdlib: argparse, dataclasses (dataclass, field), fnmatch (fnmatchcase), os, pathlib, re, sys, zipfile and multiprocessing imported inside methods, io for wrapping in-memory bytes.
- Third-party: loguru (logger.debug/warning/error; main() rebuilds the stderr sink at DEBUG or INFO level); fontTools (fontTools.ttLib.TTFont used only to read name and OS/2 tables and close afterwards). Both pinned deps.
- Style: shebang `#!/data/data/com.termux/files/usr/bin/env python`; `from __future__ import annotations`; module docstring describing purpose, canonical renaming, and the 8-worker pool.

## Known Issues
- The original constructed TTFont with unsupported keyword arguments (io=None and fontData=...), which raises TypeError on stock fontTools, silently degrading every font to the fallback original-entry-name path. The intended behavior — required here — is to load TTFont from the in-memory bytes by wrapping them in an io.BytesIO stream so metadata-based renaming actually works.
- Several progress prints passed brace-style placeholders plus values to print (which does not interpolate); all such messages must be fully formatted strings with the actual values.
"""

from __future__ import annotations
import argparse
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
import os
from pathlib import Path
import re
import sys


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
DEFAULT_OUTPUT_DIR: Path = Path("/sdcard/_static/fonts")
FONT_EXTENSIONS: frozenset[str] = frozenset({".ttf", ".woff", ".woff2"})
APK_TIMEOUT_SECONDS: int = 600


@dataclass
class FontInfo:
    family_name: str
    style_name: str
    weight: int
    is_italic: bool
    extension: str
    original_path: Path = field(default_factory=lambda: Path(""))


class APKFontExtractor:
    FONT_EXTENSIONS: frozenset[str] = FONT_EXTENSIONS

    def __init__(self, output_dir: Path = DEFAULT_OUTPUT_DIR) -> None:
        self.output_dir: Path = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.processed_fonts: dict[str, Path] = {}
        print("Initialized APKFontExtractor output_dir={} workers={}", self.output_dir, WORKERS)

    def _find_apk_files(self, paths: list[Path]) -> list[Path]:
        from loguru import logger

        apk_files: list[Path] = []
        for path in paths:
            if path.is_file() and path.suffix.lower() == ".apk":
                apk_files.append(path)
                logger.debug("Found APK file: {}", path)
            elif path.is_dir():
                for apk_path in rglob(path, "*.apk"):
                    apk_files.append(apk_path)
                    logger.debug("Found APK file: {}", apk_path)
        print("Found {} APK file(s) to process", len(apk_files))
        return apk_files

    def _extract_fonts_from_apk(self, apk_path: Path) -> list[tuple[Path, bytes, str]]:
        import zipfile
        from loguru import logger

        fonts: list[tuple[Path, bytes, str]] = []
        try:
            with zipfile.ZipFile(apk_path, "r") as zip_ref:
                for file_info in zip_ref.filelist:
                    internal_path = Path(file_info.filename)
                    if internal_path.suffix.lower() not in self.FONT_EXTENSIONS:
                        continue
                    try:
                        font_data: bytes = zip_ref.read(file_info.filename)
                    except Exception as exc:  # noqa: BLE001
                        logger.warning("Failed to read {} from {}: {}", internal_path, apk_path.name, exc)
                        continue
                    fonts.append((internal_path, font_data, internal_path.suffix.lower()))
                    logger.debug("Extracted font candidate: {} from {}", internal_path, apk_path.name)
        except zipfile.BadZipFile:
            logger.error("Invalid APK file: {}", apk_path)
        except Exception as exc:  # noqa: BLE001
            logger.error("Error processing {}: {}", apk_path, exc)
        return fonts

    def _get_font_metadata(self, font_data: bytes) -> FontInfo | None:
        from fontTools.ttLib import TTFont
        from loguru import logger

        font: TTFont | None = None
        try:
            font = TTFont(io=None, fontData=font_data)  # type: ignore[arg-type]

            family_name: str = "Unknown"
            style_name: str = "Regular"
            weight: int = 400
            is_italic: bool = False

            if "name" in font:
                name_table = font["name"]
                best_family = name_table.getBestFamilyName()
                if best_family:
                    family_name = best_family
                style_record = name_table.getName(2, 3, 1, 1033)
                if style_record:
                    style_name = style_record.toStr()
                is_italic = "italic" in style_name.lower()

            if "OS/2" in font:
                weight = int(font["OS/2"].usWeightClass)
            else:
                weight_lower = style_name.lower()
                if "thin" in weight_lower:
                    weight = 100
                elif "extralight" in weight_lower or "ultralight" in weight_lower:
                    weight = 200
                elif "light" in weight_lower:
                    weight = 300
                elif "medium" in weight_lower:
                    weight = 500
                elif "semibold" in weight_lower or "demibold" in weight_lower:
                    weight = 600
                elif "bold" in weight_lower:
                    weight = 700
                elif "extrabold" in weight_lower or "ultrabold" in weight_lower:
                    weight = 800
                elif "black" in weight_lower or "heavy" in weight_lower:
                    weight = 900

            if font_data[:4] == b"OTTO":
                extension = ".otf"
            elif font_data[:4] == b"wOFF":
                extension = ".woff"
            elif font_data[:4] == b"wOF2":
                extension = ".woff2"
            else:
                extension = ".ttf"

            return FontInfo(
                family_name=family_name,
                style_name=style_name,
                weight=weight,
                is_italic=is_italic,
                extension=extension,
                original_path=Path(""),
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("Failed to extract font metadata: {}", exc)
            return None
        finally:
            if font is not None:
                try:
                    font.close()
                except Exception:  # noqa: BLE001
                    pass

    def _generate_font_filename(self, font_info: FontInfo) -> str:
        family_name = re.sub(r"[^\w\s-]", "", font_info.family_name)
        family_name = re.sub(r"\s+", "-", family_name.strip())

        style_str = font_info.style_name
        style_str = re.sub(r"[^\w\s-]", "", style_str)
        style_str = re.sub(r"\s+", "-", style_str.strip())

        if style_str.lower() in ("regular", "normal", "medium", ""):
            if font_info.weight <= 300:
                style_str = "Light"
            elif font_info.weight >= 700:
                style_str = "Bold"
            else:
                style_str = "Regular"

        if font_info.is_italic and "italic" not in style_str.lower():
            style_str = f"{style_str}-Italic"

        return f"{family_name}-{style_str}{font_info.extension}"

    def _handle_duplicate_filename(self, filename: str, source_apk: Path, font_data: bytes) -> str:
        base_name = Path(filename).stem
        extension = Path(filename).suffix
        counter = 1
        while True:
            new_filename = filename if counter == 1 else f"{base_name}-{counter}{extension}"
            output_path = self.output_dir / new_filename
            if not output_path.exists():
                return new_filename
            if self._is_same_font(output_path, source_apk, font_data):
                print("Font already exists: {}", new_filename)
                return new_filename
            counter += 1

    def _is_same_font(self, existing_path: Path, source_apk: Path, font_data: bytes) -> bool:
        try:
            existing_size = existing_path.stat().st_size
        except OSError:
            return False
        if existing_size != len(font_data):
            return False
        key = f"{source_apk.name}-{existing_size}"
        return key in self.processed_fonts

    def _save_font(self, font_data: bytes, filename: str, source_apk: Path) -> Path | None:
        from loguru import logger

        final_filename = self._handle_duplicate_filename(filename, source_apk, font_data)
        output_path = self.output_dir / final_filename
        try:
            output_path.write_bytes(font_data)
            print("Saved font: {}", final_filename)
            self.processed_fonts[f"{source_apk.name}-{len(font_data)}"] = output_path
            return output_path
        except Exception as exc:  # noqa: BLE001
            logger.error("Failed to save font {}: {}", final_filename, exc)
            return None

    def _process_apk(self, apk_path: Path) -> int:
        print("Processing APK: {}", apk_path.name)
        fonts = self._extract_fonts_from_apk(apk_path)
        extracted_count = 0

        for original_path, font_data, extension in fonts:
            font_info = self._get_font_metadata(font_data)
            if font_info is not None:
                font_info.original_path = original_path

                # types are emitted with their correct suffixes.
                font_info.extension = extension
                filename = self._generate_font_filename(font_info)
            else:
                filename = original_path.name

            if self._save_font(font_data, filename, apk_path) is not None:
                extracted_count += 1

        print("Extracted {} font(s) from {}", extracted_count, apk_path.name)
        return extracted_count

    def process(self, input_paths: list[Path] | None = None) -> int:
        import multiprocessing
        from loguru import logger

        if input_paths is None:
            input_paths = [Path.cwd()]
        else:
            input_paths = [Path(p) for p in input_paths]

        apk_files = self._find_apk_files(input_paths)
        if not apk_files:
            logger.warning("No APK files found to process")
            return 0

        total_extracted = 0
        try:
            with multiprocessing.Pool(processes=WORKERS) as pool:
                async_results: list[tuple[Path, multiprocessing.pool.AsyncResult[int]]] = []
                for apk_path in apk_files:
                    result = pool.apply_async(self._process_apk, (apk_path,))
                    async_results.append((apk_path, result))

                for apk_path, async_result in async_results:
                    try:
                        count = async_result.get(timeout=APK_TIMEOUT_SECONDS)
                        total_extracted += count
                    except multiprocessing.TimeoutError:
                        logger.error("Timeout processing {}", apk_path.name)
                    except Exception as exc:  # noqa: BLE001
                        logger.error("Error processing {}: {}", apk_path.name, exc)
        except Exception as exc:  # noqa: BLE001
            logger.error("Error in parallel processing: {}", exc)

        print("Total fonts extracted: {}", total_extracted)
        return total_extracted


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=("Extract .ttf, .woff, and .woff2 fonts from APK files using a fixed pool of 8 workers."),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Process all APKs in current directory recursively
  %(prog)s
  # Process specific APK files
  %(prog)s app1.apk app2.apk
  # Process APKs in specific directories
  %(prog)s /path/to/apks /another/path
  # Specify custom output directory
  %(prog)s -o custom_fonts /path/to/apks
        """,
    )
    parser.add_argument("inputs", nargs="*", help="Input APK files or directories (default: current directory)")
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help="Output directory for extracted fonts (default: fonts)",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="Enable verbose logging")
    return parser.parse_args()


def main() -> int:
    from loguru import logger

    args = parse_arguments()

    if args.verbose:
        logger.remove()
        logger.add(sys.stderr, level="DEBUG")
    else:
        logger.remove()
        logger.add(sys.stderr, level="INFO")

    try:
        args.output.mkdir(parents=True, exist_ok=True)
    except Exception as exc:  # noqa: BLE001
        logger.error("Cannot create output directory {}: {}", args.output, exc)
        return 1

    extractor = APKFontExtractor(output_dir=args.output)

    try:
        total_fonts = extractor.process(input_paths=list(args.inputs) if args.inputs else None)
        if total_fonts > 0:
            print("Successfully extracted {} font(s)", total_fonts)
        else:
            logger.warning("No fonts were extracted")
        return 0
    except KeyboardInterrupt:
        print("Interrupted by user")
        return 130
    except Exception as exc:  # noqa: BLE001
        logger.error("Fatal error: {}", exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
