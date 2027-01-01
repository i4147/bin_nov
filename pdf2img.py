#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement pdf2img.py, which converts every PDF under the current directory to per-page JPEGs, then deletes the converted PDFs.

## Goal
Walk the current directory recursively for .pdf files, rasterize each at 300 dpi into output_jpgs/{pdf-stem}/ as page JPEGs via pdf2image and poppler, and remove the original PDF once its images exist.

## Interface
- _RGLIB_SKIP_DIRS and rglob(root, pattern="*", skip_dirs=None): the shared helper contract.
- POPPLER_PATH = None (passed through to pdf2image; poppler must be on PATH).
- convert_pdf_to_jpg(pdf_path: Path, output_folder: Path) -> bool
- process_directory(start_dir: Path, output_base_dir: Path) -> None
Entry: the __main__ block creates cwd/output_jpgs (exist_ok), runs process_directory(cwd, output_jpgs), then prints "Script finished." and the output location. No main() function, no argparse.

## Behavior & Invariants
- convert_pdf_to_jpg: print "Converting '{name}'..."; create output_folder/stem with parents; call convert_from_path with pdf_path, dpi 300, that output folder, fmt jpeg, thread_count 4, poppler_path None; pdf2image writes the pages there; then rename each produced "{stem}_page_{i}.jpeg" (1-based i) to "{stem}_page_{i}.jpg", printing "Warning: Expected file {path} not found after conversion." for any missing page; print "Successfully converted '{name}' to {n} JPG files in '{dir}'." and return True. Any exception prints "Error converting '{name}': {e}", removes the per-PDF output folder when it exists (best-effort, cleanup errors printed), and returns False.
- process_directory: print the start and output banners; iterate rglob(start_dir) keeping regular files with a lowercased .pdf suffix; skip PDFs located under output_base_dir with "Skipping PDF '{name}' as it's within the output directory."; on successful conversion unlink the original and print "Removed original PDF: '{name}'" (an unlink OSError counts as a failure); conversion failures count as failed.
- Summary block: "--- Conversion Summary ---", "Successfully converted and removed: {n} PDF files.", "Failed to convert: {n} PDF files.", and a closing dashes line.

## Constraints
 Stdlib: fnmatch.fnmatchcase, os, pathlib, shutil. Third-party: pdf2image.convert_from_path only (keyword contract as listed); poppler-utils binaries are required on Termux (pkg install poppler). No dh.
"""

from __future__ import annotations
from fnmatch import fnmatchcase
import os
from pathlib import Path
import shutil

from pdf2image import convert_from_path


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


POPPLER_PATH = None


def convert_pdf_to_jpg(pdf_path: Path, output_folder: Path) -> bool:
    try:
        print(f"Converting '{pdf_path.name}'...")
        pdf_output_dir = output_folder / pdf_path.stem
        pdf_output_dir.mkdir(parents=True, exist_ok=True)
        images = convert_from_path(
            pdf_path=pdf_path,
            dpi=300,
            output_folder=pdf_output_dir,
            fmt="jpeg",
            thread_count=4,
            poppler_path=POPPLER_PATH,
        )
        converted_files = []
        for i, _image_path in enumerate(images):
            expected_jpg_name = f"{pdf_path.stem}_page_{i + 1}.jpeg"
            source_jpg_path = pdf_output_dir / expected_jpg_name
            if source_jpg_path.exists():
                final_jpg_path = pdf_output_dir / f"{pdf_path.stem}_page_{i + 1}.jpg"
                shutil.move(source_jpg_path, final_jpg_path)
                converted_files.append(final_jpg_path)
            else:
                print(f"Warning: Expected file {source_jpg_path} not found after conversion.")
        print(f"Successfully converted '{pdf_path.name}' to {len(converted_files)} JPG files in '{pdf_output_dir}'.")
        return True
    except Exception as e:
        print(f"Error converting '{pdf_path.name}': {e}")
        if "pdf_output_dir" in locals() and pdf_output_dir.exists():
            try:
                shutil.rmtree(pdf_output_dir)
            except Exception as cleanup_e:
                print(f"Error during cleanup of '{pdf_output_dir}': {cleanup_e}")
        return False


def process_directory(start_dir: Path, output_base_dir: Path) -> None:
    print(f"Starting PDF to JPG conversion in directory: {start_dir}")
    print(f"Output will be saved in: {output_base_dir}")
    converted_count = 0
    failed_count = 0
    for item in rglob(start_dir, "*"):
        if item.is_file() and item.suffix.lower() == ".pdf":
            if output_base_dir in item.parents:
                print(f"Skipping PDF '{item.name}' as it's within the output directory.")
                continue
            if convert_pdf_to_jpg(item, output_base_dir):
                try:
                    item.unlink()
                    print(f"Removed original PDF: '{item.name}'")
                    converted_count += 1
                except OSError as e:
                    print(f"Error removing original PDF '{item.name}': {e}")
                    failed_count += 1
            else:
                failed_count += 1
    print("\n--- Conversion Summary ---")
    print(f"Successfully converted and removed: {converted_count} PDF files.")
    print(f"Failed to convert: {failed_count} PDF files.")
    print("------------------------")


if __name__ == "__main__":
    cwdectory = Path.cwd()
    output_directory = cwdectory / "output_jpgs"
    output_directory.mkdir(exist_ok=True)
    process_directory(cwdectory, output_directory)
    print("\nScript finished.")
    print(f"Converted JPG files are located in: {output_directory}")
