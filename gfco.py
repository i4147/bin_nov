#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a Termux CLI font converter that converts font files between the TTF/OTF/WOFF/WOFF2/EOT containers with fontTools, processing them through a four-worker pool selected by a --pool-method strategy flag.

## Goal
Take one or more font files (or, with none given, discover all supported fonts under the current directory recursively) and convert each to the requested target format, writing results next to the source or into an output directory, optionally deleting the originals, and reporting sizes and the byte delta per file. Typical Termux use: shrinking web fonts to WOFF2 on device. Exit codes: 0 on success and on "no fonts found"; 1 when fontTools is missing, the interpreter strategy is unavailable, or the batch raises.

## Interface
- rglob(root, pattern="*", skip_dirs=None) -> list[Path] - os.scandir-based recursive matcher replacing Path.rglob.
- convert_font(input_path: Path, target_format: str, output_dir: Optional[Path] = None, remove_original: bool = False) -> None - convert one file; all failures are reported and swallowed inside this function (it returns normally after a failed conversion).
- _worker_wrapper(args: tuple[Path, str, Optional[Path], bool]) -> None - unpacks and calls convert_font (the mp.Pool task shape).
- find_fonts_in_current_dir() -> list[Path] - files under Path.cwd() whose lowercase suffix is in SUPPORTED_EXT.
- main() -> None.
Module constants: _RGLIB_SKIP_DIRS (set of .git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle) and SUPPORTED_EXT = {".ttf", ".otf", ".woff", ".woff2", ".eot"}.
CLI (argparse, description "Convert font files between formats using fonttools with multiprocessing / concurrent.futures."): positional input_files (nargs="*", type=Path); -t/--to (str, default "ttf", help mentions ttf, otf, woff, woff2, eot); -o/--output-dir (type=Path, default None); -r/--remove (store_true, remove original when conversion succeeded); -p/--pool-method (str, default "imap_unordered", choices: map, imap, imap_unordered, starmap, apply, apply_async, apply_asybc, thread, process, interpreter).

## Behavior & Invariants
- Startup: importing fontTools.ttLib.TTFont must be guarded; on ImportError print "Error: 'fonttools' library is not installed. Install it using: pip install fonttools[woff] brotli" and exit 1. InterpreterPoolExecutor is bound only on Python 3.14+ and set to None otherwise.
- convert_font validates first: format is lowercased and stripped of a leading dot; unknown formats raise ValueError "Unsupported format '<fmt>'. Choose from: ttf, otf, woff, woff2, eot"; missing/non-file sources raise FileNotFoundError "Source font file not found: <path>". EOT is never written: print the notice that native EOT writing requires specialized binary mapping and fontTools focuses on sfnt formats, skip, and return. The output directory (explicit or the source parent) is created with parents; the output file is "<stem>.<format>" in it.
- Conversion opens TTFont on the source, sets flavor to the target for woff/woff2 and to None (plain sfnt) otherwise, and saves. Any exception during conversion prints either the brotli hint (when the target contains woff2 and the error text mentions brotli: "[-] Error: WOFF2 conversion requires the 'brotli' package. Install it via: pip install brotli") or "[-] Error converting <name>: <e>", then returns without raising. Successful conversions print: "[*] Processing: <name> -> <FORMAT>"; "[+] Saved successfully to: <path>"; "[+] Original Size: X KB | New Size: Y KB" (two decimals); "[+] Size increased by N bytes (P%)"/"decreased by"/"remained unchanged"; then a blank line. Percentages are relative to the original size (0 when the original is empty).
- Removal: only when remove_original is set and the output file exists; unlink failures print "[!] Warning: Could not remove original file: <err>" and continue.
- main flow: with no positional inputs, scan the current directory recursively for supported fonts (announce the scan); if none, print "[-] No supported font files found in the current directory." and exit 0. Print a banner: "=== Font Converter Initialized ===", "Target Format: <UPPER>", "Files to process: <n>", "Pool Method: <m> (Workers: 4)", "Remove originals: <bool>", blank line. Exactly four workers always. The misspelled choice apply_asybc is accepted and normalized to apply_async.
- Dispatch: map/imap/imap_unordered/starmap/apply/apply_async all use multiprocessing.Pool(4) over the task tuples (starmap/apply/apply_async call convert_font directly with unpacked args, the rest go through _worker_wrapper; apply_async collects AsyncResult objects and gets each); thread uses ThreadPoolExecutor(4); process uses ProcessPoolExecutor(4); interpreter uses InterpreterPoolExecutor(4) and, when that class is None (< 3.14), prints "[-] Error: InterpreterPoolExecutor is not available (requires Python 3.14+)." and exits 1. Any exception escaping the batch prints "[-] Execution error during parallel batch processing: <err>" and exits 1. On success print "=== Conversion Complete ===".

## Constraints
- ; `from __future__ import annotations` required.
- Stdlib as used: argparse, fnmatch.fnmatchcase, os, pathlib.Path, sys, typing; multiprocessing and concurrent.futures are imported lazily inside main (concurrent.futures.InterpreterPoolExecutor at module top behind the version check). Third-party: fontTools.ttLib.TTFont (open by path, .flavor attribute set to "woff"/"woff2" or None, .save(path)) as a pinned dependency installed as fonttools with the woff extra plus brotli. Keep the scandir walker and the single convert function that never raises for per-file conversion errors.

## Known Issues
- The choices list contains the historical misspelling "apply_asybc"; it must remain a valid choice for compatibility but be treated as apply_async (the code already normalizes it).
"""

from __future__ import annotations
import argparse
from fnmatch import fnmatchcase
import os
from pathlib import Path
import sys
from typing import TYPE_CHECKING, Any, Optional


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
    from fontTools.ttLib import TTFont
except ImportError:
    print("Error: 'fonttools' library is not installed. Install it using: pip install fonttools[woff] brotli")
    sys.exit(1)
if sys.version_info >= (3, 14):
    from concurrent.futures import InterpreterPoolExecutor
else:  # fallback for older interpreters
    InterpreterPoolExecutor: Any = None
SUPPORTED_EXT: set[str] = {".ttf", ".otf", ".woff", ".woff2", ".eot"}


def convert_font(
    input_path: Path, target_format: str, output_dir: Optional[Path] = None, remove_original: bool = False
) -> None:
    target_format = target_format.lower().lstrip(".")
    valid_formats = {"ttf", "otf", "woff", "woff2", "eot"}
    if target_format not in valid_formats:
        msg = f"Unsupported format '{target_format}'. Choose from: {', '.join(valid_formats)}"
        raise ValueError(msg)
    if not input_path.exists() or not input_path.is_file():
        msg = f"Source font file not found: {input_path}"
        raise FileNotFoundError(msg)
    if target_format == "eot":
        print(
            f"[-] Notice: Native EOT writing requires specialized binary mapping. "
            f"Fonttools focuses on sfnt formats. Skipping EOT conversion for: {input_path.name}"
        )
        return
    out_dir = output_dir or input_path.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    output_path = out_dir / f"{input_path.stem}.{target_format}"
    print(f"[*] Processing: {input_path.name} -> {target_format.upper()}")
    try:
        font = TTFont(str(input_path))
        if target_format in {"woff", "woff2"}:
            font.flavor = target_format
        else:
            font.flavor = None
        font.save(str(output_path))
    except Exception as e:
        if "woff2" in target_format and "brotli" in str(e).lower():
            print("[-] Error: WOFF2 conversion requires the 'brotli' package. Install it via: pip install brotli")
        else:
            print(f"[-] Error converting {input_path.name}: {e}")
        return
    original_size = input_path.stat().st_size
    new_size = output_path.stat().st_size
    size_diff = new_size - original_size
    percent_change = (size_diff / original_size) * 100 if original_size > 0 else 0
    if size_diff > 0:
        change_str = f"increased by {abs(size_diff):,} bytes ({abs(percent_change):.2f}%) 📈"
    elif size_diff < 0:
        change_str = f"decreased by {abs(size_diff):,} bytes ({abs(percent_change):.2f}%) 📉"
    else:
        change_str = "remained unchanged ⚖️"
    print(f"    [+] Saved successfully to: {output_path}")
    print(f"    [+] Original Size: {original_size / 1024:.2f} KB | New Size: {new_size / 1024:.2f} KB")
    print(f"    [+] Size {change_str}")
    if remove_original and output_path.exists():
        try:
            input_path.unlink()
            print(f"    [+] Removed original source file: {input_path.name} 🗑️")
        except Exception as rm_err:
            print(f"    [!] Warning: Could not remove original file: {rm_err}")
    print()


def _worker_wrapper(args: tuple[Path, str, Optional[Path], bool]) -> None:
    convert_font(*args)


def find_fonts_in_current_dir() -> list[Path]:

    current_dir = Path.cwd()
    found_fonts = [f for f in rglob(current_dir, "*") if f.is_file() and f.suffix.lower() in SUPPORTED_EXT]
    return found_fonts


def main() -> None:

    import concurrent.futures
    import multiprocessing as mp

    parser = argparse.ArgumentParser(
        description="Convert font files between formats using fonttools with multiprocessing / concurrent.futures."
    )
    parser.add_argument("input_files", nargs="*", type=Path, help="Path(s) to font file(s) to convert.")
    parser.add_argument(
        "-t", "--to", type=str, default="ttf", help="Target format (ttf, otf, woff, woff2, eot). Defaults to 'ttf'."
    )
    parser.add_argument(
        "-o", "--output-dir", type=Path, default=None, help="Optional output directory for converted fonts."
    )
    parser.add_argument(
        "-r", "--remove", action="store_true", help="Remove the original font file if conversion is successful."
    )
    parser.add_argument(
        "-p",
        "--pool-method",
        type=str,
        default="imap_unordered",
        choices=[
            "map",
            "imap",
            "imap_unordered",
            "starmap",
            "apply",
            "apply_async",
            "apply_asybc",
            "thread",
            "process",
            "interpreter",
        ],
        help="Method/Executor strategy to use with 4 workers. Defaults to 'imap_unordered'.",
    )
    args = parser.parse_args()
    pool_method = "apply_async" if args.pool_method == "apply_asybc" else args.pool_method
    input_files = args.input_files
    if not input_files:
        print("[*] No input files specified. Scanning current directory recursively...")
        input_files = find_fonts_in_current_dir()
        if not input_files:
            print("[-] No supported font files found in the current directory.")
            sys.exit(0)
    num_workers = 4
    tasks = [(file_path, args.to, args.output_dir, args.remove) for file_path in input_files]
    print(f"\n=== Font Converter Initialized ===")
    print(f"Target Format: {args.to.upper()}")
    print(f"Files to process: {len(input_files)}")
    print(f"Pool Method: {pool_method} (Workers: {num_workers})")
    print(f"Remove originals: {args.remove}\n")
    try:
        if pool_method in {"map", "imap", "imap_unordered", "starmap", "apply", "apply_async"}:
            with mp.Pool(processes=num_workers) as pool:
                if pool_method == "map":
                    pool.map(_worker_wrapper, tasks)
                elif pool_method == "imap":
                    for _ in pool.imap(_worker_wrapper, tasks):
                        pass
                elif pool_method == "imap_unordered":
                    for _ in pool.imap_unordered(_worker_wrapper, tasks):
                        pass
                elif pool_method == "starmap":
                    pool.starmap(convert_font, tasks)
                elif pool_method == "apply":
                    for task in tasks:
                        pool.apply(convert_font, task)
                elif pool_method == "apply_async":
                    results = [pool.apply_async(convert_font, task) for task in tasks]
                    for r in results:
                        r.get()
        elif pool_method == "thread":
            with concurrent.futures.ThreadPoolExecutor(max_workers=num_workers) as executor:
                list(executor.map(lambda t: convert_font(*t), tasks))
        elif pool_method == "process":
            with concurrent.futures.ProcessPoolExecutor(max_workers=num_workers) as executor:
                list(executor.map(lambda t: convert_font(*t), tasks))
        elif pool_method == "interpreter":
            if InterpreterPoolExecutor is None:
                print("[-] Error: InterpreterPoolExecutor is not available (requires Python 3.14+).")
                sys.exit(1)
            with InterpreterPoolExecutor(max_workers=num_workers) as executor:
                list(executor.map(lambda t: convert_font(*t), tasks))
    except Exception as err:
        print(f"[-] Execution error during parallel batch processing: {err}")
        sys.exit(1)
    print("=== Conversion Complete ===")


if __name__ == "__main__":
    raise SystemExit(main())
