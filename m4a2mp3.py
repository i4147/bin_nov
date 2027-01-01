#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Convert one m4a audio file to mp3 with ffmpeg at a fixed 64k bitrate (Termux device helper environment).

## Interface
- convert_m4a_to_mp3(input_file, bitrate="64k"): converts a single audio file in place (sibling output). Uses dh.runcmd(cmd, show_output=True), which runs the command and returns (rc, stdout, stderr) without raising on nonzero rc.
- CLI (no argparse; __main__ block): exactly one argument required, else print usage "python script.py <input_file.m4a>" with an example and exit 1. Calls the converter with bitrate="64k". Exit codes come from explicit sys.exit calls.

## Behavior & Invariants
- Missing input file: print "Error: Input file '{input_file}' not found." and exit 1.
- Input whose lowercase name does not end with .m4a: print a warning ("doesn't have .m4a extension. Proceeding anyway...") but continue.
- Output path is the input path with suffix replaced by .mp3 (Path.with_suffix).
- ffmpeg command: ffmpeg -i {input} -codec:a libmp3lame -b:a {bitrate} -vn -y {output}. Before running, print the input, output, and bitrate.
- On rc 0 print "Successfully converted to: {output}" and report input size, output size in MB (two decimals) and output/input size ratio as a percentage.
- Conversion errors: print "Error during conversion:" plus stderr and exit 1. ffmpeg missing (FileNotFoundError): print an install-help block (apt/brew/ffmpeg.org) and exit 1.

## Constraints
Stdlib: __future__ annotations, os, pathlib, subprocess, sys. Third-party: dh, only dh.runcmd as above. External binary required: ffmpeg with libmp3lame. Termux shebang and from __future__ import annotations required.

## Known Issues
Source computed the size statistics even when ffmpeg failed, so a missing output file surfaced as a misleading "ffmpeg not found" message; correct behavior reports the conversion failure and prints size stats only after a successful conversion.
"""

from __future__ import annotations
import os
from pathlib import Path
import subprocess
import sys

from dh import runcmd


def convert_m4a_to_mp3(input_file, bitrate="64k"):
    if not os.path.exists(input_file):
        print(f"Error: Input file '{input_file}' not found.")
        sys.exit(1)
    if not input_file.lower().endswith(".m4a"):
        print("Warning: Input file doesn't have .m4a extension. Proceeding anyway...")
    input_path = Path(input_file)
    output_file = str(input_path.with_suffix(".mp3"))
    print(f"Converting: {input_file}")
    print(f"Output: {output_file}")
    print(f"Bitrate: {bitrate}")
    cmd = ["ffmpeg", "-i", input_file, "-codec:a", "libmp3lame", "-b:a", bitrate, "-vn", "-y", output_file]
    try:
        ret, _txt, _err = runcmd(cmd, show_output=True)
        if not ret:
            print(f"Successfully converted to: {output_file}")
        input_size = os.path.getsize(input_file) / (1024 * 1024)
        output_size = os.path.getsize(output_file) / (1024 * 1024)
        print(f"Input size: {input_size:.2f} MB")
        print(f"Output size: {output_size:.2f} MB")
        print(f"Size ratio: {output_size / input_size:.1%}")
    except subprocess.CalledProcessError as e:
        print("Error during conversion:")
        print(e.stderr)
        sys.exit(1)
    except FileNotFoundError:
        print("Error: ffmpeg not found. Please install ffmpeg first.")
        print("Ubuntu/Debian: sudo apt install ffmpeg")
        print("macOS: brew install ffmpeg")
        print("Windows: Download from https://ffmpeg.org/download.html")
        sys.exit(1)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python script.py <input_file.m4a>")
        print("Example: python script.py song.m4a")
        sys.exit(1)
    input_file = sys.argv[1]
    convert_m4a_to_mp3(input_file, bitrate="64k")
