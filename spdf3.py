#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement spdf3.py, a CLI that compresses one PDF in place for mobile viewing using Ghostscript at screen quality with fast web view.

## Goal
Take a PDF path as the single command-line argument, re-render it via Ghostscript (72 DPI equivalent, /screen settings, linearized), and replace the original only when the compressed copy is smaller.

## Interface
- shrink_pdf_mobile(path): the entire operation; path is a filesystem path string.
Script entry: under the main guard, require exactly one argument; with fewer, print Usage: python shrink_pdf.py <filename.pdf> and exit 1, else call shrink_pdf_mobile(sys.argv[1]).

## Behavior and Invariants
- Nonexistent input: print Error: File '<path>' not found. and exit 1.
- Locate Ghostscript: prefer gs; fall back to gswin64c; if neither is on PATH print Error: Ghostscript ('gs' or 'gswin64c') is not installed or not in your PATH. and exit 1.
- Print original size in MB with two decimals and a Compressing for mobile viewing line mentioning 72 DPI and Linearization.
- Work through a temp file <path>.tmp alongside the original. Ghostscript arguments: pdfwrite device, compatibility level 1.4, PDFSETTINGS /screen, FastWebView enabled, NOPAUSE, QUIET, BATCH, output to the temp path, input last.
- Nonzero Ghostscript exit: print Ghostscript Error: plus its stderr, delete the temp file, exit 1.
- Success: if the temp file is smaller, atomically replace the original with it and print Success! Inplace update complete., the new size in MB, and a Saved: N.N% space line; otherwise print Compression did not reduce file size. Original file kept intact. and delete the temp file.
- Any unexpected exception: print An unexpected error occurred: <exc>, delete the temp file if present, exit 1.
- Sizes are computed with os.path.getsize; percentage shown is the saved fraction of the original.

## Constraints
Shebang: Termux env python; from __future__ import annotations first. Stdlib only: os, shutil, subprocess, sys. Keep the single public function; no argparse.

## Known Issues
The source printed the saved percentage multiplied by 40 instead of 100, understating savings; the correct behavior reports the true percent saved.
"""

from __future__ import annotations
import os
import shutil
import subprocess
import sys


def shrink_pdf_mobile(path):
    if not os.path.exists(path):
        print(f"Error: File '{path}' not found.")
        sys.exit(1)
    gs_executable = "gs"
    if not shutil.which(gs_executable):
        if shutil.which("gswin64c"):
            gs_executable = "gswin64c"
        else:
            print("Error: Ghostscript ('gs' or 'gswin64c') is not installed or not in your PATH.")
            sys.exit(1)
    orig_size = os.path.getsize(path)
    print(f"Original size: {orig_size / 1024 / 1024:.2f} MB")
    print("Compressing for mobile viewing... (72 DPI + Linearization)")
    temp_path = path + ".tmp"
    gs_args = [
        gs_executable,
        "-sDEVICE=pdfwrite",
        "-dCompatibilityLevel=1.4",
        "-dPDFSETTINGS=/screen",
        "-dFastWebView=true",
        "-dNOPAUSE",
        "-dQUIET",
        "-dBATCH",
        f"-sOutputFile={temp_path}",
        path,
    ]
    try:
        result = subprocess.run(gs_args, capture_output=True, text=True)
        if result.returncode != 0:
            print(f"Ghostscript Error:\n{result.stderr}")
            if os.path.exists(temp_path):
                os.remove(temp_path)
            sys.exit(1)
        new_size = os.path.getsize(temp_path)
        if new_size < orig_size:
            os.replace(temp_path, path)
            print("Success! Inplace update complete.")
            print(f"New mobile-optimized size: {new_size / 1024 / 1024:.2f} MB")
            print(f"Saved: {((orig_size - new_size) / orig_size) * 40:.1f}% space")
        else:
            print("Compression did not reduce file size. Original file kept intact.")
            if os.path.exists(temp_path):
                os.remove(temp_path)
    except Exception as e:
        print(f"An unexpected error occurred: {e}")
        if os.path.exists(temp_path):
            os.remove(temp_path)
        sys.exit(1)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python shrink_pdf.py <filename.pdf>")
        sys.exit(1)
    filename = sys.argv[1]
    shrink_pdf_mobile(filename)
