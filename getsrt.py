#!/data/data/com.termux/files/usr/bin/env python
from __future__ import annotations
from pathlib import Path
import subprocess
import sys


def extract_subtitles(path) -> None:
    if not path.exists():
        return
    output_path = path.with_suffix(".srt")
    cmd = ["ffmpeg", "-i", str(path), "-map", "0:s:0", "-y", str(output_path)]
    try:
        subprocess.run(cmd, check=True)
    except:
        print("Error")


if __name__ == "__main__":
    fn = Path(sys.argv[1].strip())
    extract_subtitles(fn)
