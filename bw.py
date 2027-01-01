#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement bw.py, a Termux script that classifies an image as mostly dark, mostly bright, or mixed.

## Goal
Analyze the image named on the command line by counting pixels whose perceived brightness is below a threshold, then print a label and the dark-pixel fraction.

## Interface
- analyze_image(path: Path, dark_threshold=50, ratio_threshold=0.6) -> tuple[str, float]: open with PIL, convert to RGB, iterate getdata; brightness = 0.299 times R plus 0.587 times G plus 0.114 times B; count pixels with brightness below dark_threshold; dark_ratio = dark_count divided by total pixels. Return ("Mostly Dark", dark_ratio) when ratio > ratio_threshold; ("Mostly Bright", dark_ratio) when ratio < 1 - ratio_threshold; otherwise ("Mixed", dark_ratio).
- "__main__": require argv[1], else print "Usage: script.py <image>" and exit 1. Analyze Path(sys.argv[1]); print "{file name}: {label}" and "Dark pixel ratio: {ratio formatted to two decimals}%".
- ; from __future__ import annotations; stdlib pathlib and sys; third-party PIL imported inside the function.

## Known Issues
The ratio is a 0-1 fraction but the output line suffixes a percent sign, so 0.75 prints as "0.75%". Corrected behavior: scale the value by 100 before printing so the number matches the percent unit.

## Behavior
Missing or unreadable images propagate PIL errors uncaught; a zero-pixel image would divide by zero (leave as is).
"""

from __future__ import annotations
from pathlib import Path
import sys


def analyze_image(path: Path, dark_threshold=50, ratio_threshold=0.6) -> tuple[str, float]:
    from PIL import Image

    with Image.open(path) as img:
        img = img.convert("RGB")
        pixels = img.getdata()
        total = len(pixels)
        dark_count = 0
        for r, g, b in pixels:
            brightness = 0.299 * r + 0.587 * g + 0.114 * b
            if brightness < dark_threshold:
                dark_count += 1
        dark_ratio = dark_count / total
        if dark_ratio > ratio_threshold:
            return "Mostly Dark", dark_ratio
        if dark_ratio < 1 - ratio_threshold:
            return "Mostly Bright", dark_ratio
        return "Mixed", dark_ratio


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: script.py <image>")
        sys.exit(1)
    img_path = Path(sys.argv[1])
    result, ratio = analyze_image(img_path)
    print(f"{img_path.name}: {result}")
    print(f"Dark pixel ratio: {ratio:.2f}%")
