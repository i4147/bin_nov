#!/data/data/com.termux/files/usr/bin/env python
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
