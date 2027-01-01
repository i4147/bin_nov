#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: OCR every frame of a video file with tesseract into a text file, using a pool of worker processes.

## Goal
Read all frames of the video given as the first command-line argument, run OCR on each frame in cpu_count() worker processes, and append recognized text to a sibling .txt file (same name, suffix replaced by .txt).

## Interface
- Module level: video = sys.argv[1] (an argument is REQUIRED at import time); txtfile = Path(video).with_suffix(".txt").
- ocr_worker(q_in: Queue, q_out: Queue) -> None: loops pulling (frame_id, frame) items from q_in; a None item ends the worker. Preprocessing: cv2.resize by factor 1.5 both axes with INTER_CUBIC, convert BGR to gray, invert (255 minus gray). OCR with pytesseract.image_to_string(Image.fromarray(gray), lang="eng", config="--oem 3 --psm 6"). Text whose stripped length exceeds 5: cprint "frame {id} --> {text}" in cyan and append text plus newline to txtfile (append mode, utf-8); otherwise cprint "frame {id} --> no text" in blue. Always puts (frame_id, text) on q_out. cv2, PIL.Image, pytesseract imported inside the worker.
- main() -> None: full pipeline. Entry: raise SystemExit(main()).

## Behavior & Invariants
- Work distribution: q_in is a Queue with maxsize cpu_count() (backpressure so memory stays bounded); the reader pushes frames until VideoCapture.read fails, then sends exactly one None sentinel per worker and drains q_out until the sent count is received; only then are workers joined and the capture released.
- Workers run as multiprocessing Process objects (one per CPU), started before reading frames.
- Empty or unreadable videos simply produce zero frames and an empty output file.

## Constraints
Third-party: dh (cprint colored print), cv2 (OpenCV), PIL (Image), pytesseract (needs the tesseract binary with eng data). Stdlib: __future__ annotations, multiprocessing (Process, Queue, cpu_count), pathlib, sys. Termux shebang.

## Known Issues
Entry line double-wrapped main in SystemExit so the exit code was always 1; fixed entry exits 0.
"""

from __future__ import annotations
from multiprocessing import Process, Queue, cpu_count
from pathlib import Path
import sys

from dh import cprint


video = sys.argv[1]
txtfile = Path(video).with_suffix(".txt")


def ocr_worker(q_in: Queue, q_out: Queue) -> None:
    import cv2
    from PIL import Image
    import pytesseract

    while True:
        item = q_in.get()
        if item is None:
            break
        frame_id, frame = item
        frame = cv2.resize(frame, None, fx=1.5, fy=1.5, interpolation=cv2.INTER_CUBIC)
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        gray = 255 - gray
        text = pytesseract.image_to_string(Image.fromarray(gray), lang="eng", config="--oem 3 --psm 6")
        if text and len(text.strip()) > 5:
            cprint(f"frame {frame_id} --> {text}", color="cyan")
            txtfile.open("a", encoding="utf-8").write(text + "\n")
        else:
            cprint(f"frame {frame_id} --> no text", color="blue")
        q_out.put((frame_id, text))


def main() -> None:
    import cv2

    cap = cv2.VideoCapture(video)
    q_in = Queue(maxsize=cpu_count())
    q_out = Queue()
    workers = [Process(target=ocr_worker, args=(q_in, q_out)) for _ in range(cpu_count())]
    for w in workers:
        w.start()
    frame_id = 0
    sent = 0
    while True:
        ret, frame = cap.read()
        if not ret:
            break
        frame_id += 1
        q_in.put((frame_id, frame))
        sent += 1
    for _ in workers:
        q_in.put(None)
    received = 0
    while received < sent:
        _fid, _text = q_out.get()
        received += 1
    cap.release()
    for w in workers:
        w.join()


if __name__ == "__main__":
    raise SystemExit(main())
