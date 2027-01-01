#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement video2text.py, a Termux script that OCRs every frame of a video with tesseract and appends recognized text to a file.

## Goal
Take the video path from sys.argv[1]; write OCR output to the same path with its suffix replaced by ".txt". Every decoded frame is processed; frames yielding meaningful text have that text appended.

## Interface
- Module-level: video = sys.argv[1] and txtfile = Path(video).with_suffix(".txt"), evaluated at import time.
- process_frame(frame_id: int, frame) -> None: imports cv2, PIL.Image and pytesseract inside. Pipeline: resize the frame 1.5x in both axes with cv2.INTER_CUBIC; convert BGR to grayscale; invert with 255 minus value; run pytesseract.image_to_string(Image.fromarray(gray), lang="eng", config="--oem 3 --psm 6"). If the text stripped of whitespace is longer than 5 characters: dh.cprint("frame {frame_id} --> {text}", color="cyan") and append the text plus a newline to txtfile in append mode with UTF-8. Otherwise dh.cprint("frame {frame_id} --> no text", color="blue").
- main() -> None: open cv2.VideoCapture(video); loop cap.read() until it returns failure; call process_frame with a 0-based frame counter incremented per frame.
- Entry: raise SystemExit(main()).

## Constraints
; from __future__ import annotations; stdlib pathlib and sys; third-party cv2, PIL and pytesseract; dh.cprint(text, color=...) is a colored printer. The device needs tesseract with English language data installed.
"""

from __future__ import annotations
from pathlib import Path
import sys

from dh import cprint


video = sys.argv[1]
txtfile = Path(video).with_suffix(".txt")


def process_frame(frame_id: int, frame) -> None:
    import cv2
    from PIL import Image
    import pytesseract

    frame = cv2.resize(frame, None, fx=1.5, fy=1.5, interpolation=cv2.INTER_CUBIC)
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    gray = 255 - gray
    text = pytesseract.image_to_string(Image.fromarray(gray), lang="eng", config="--oem 3 --psm 6")
    if text and len(text.strip()) > 5:
        cprint(f"frame {frame_id} --> {text}", color="cyan")
        txtfile.open("a", encoding="utf-8").write(text + "\n")
    else:
        cprint(f"frame {frame_id} --> no text", color="blue")


def main() -> None:
    import cv2

    cap = cv2.VideoCapture(video)
    frame_id = 0
    while True:
        ret, frame = cap.read()
        if not ret:
            break
        process_frame(frame_id, frame)
        frame_id += 1


if __name__ == "__main__":
    raise SystemExit(main())
