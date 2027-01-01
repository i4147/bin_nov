#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a video OCR CLI that extracts on-screen text with Tesseract frame by frame, either through a bounded producer/consumer thread pool or sequentially.

## Interface
argparse, prog "video_ocr", description about extracting on-screen text with Tesseract OCR:
- positional input (type Path).
- -o/--output (type Path, default None; derived default is the input path with a .txt suffix).
- -m/--mode (choices "threaded", "sequential"; default "threaded").
- -q/--queue-size (type int, default os.cpu_count() or 1; max frame queue size).
- -f/--frame-start (type int, default None; resolved to 1 in threaded mode, 0 in sequential).
- -s/--scale (type float, default 1.5; resize factor applied before OCR).
- -l/--lang (default "eng"; Tesseract language).
- -p/--psm (type int, default 6); -O/--oem (type int, default 3).
- -M/--min-chars (type int, default 5; minimum stripped text length to record).
- -n/--no-invert (dest "invert", store_false, default True; disables the gray inversion step).

Functions:
- cprint(message: str, color: str = "cyan") -> None: wraps the message in ANSI colors from a module map holding cyan and blue entries plus a reset code, writes to stdout with a newline and flushes.
- ocr_frame(frame, scale: float, lang: str, psm: int, oem: int, invert: bool): cv2 resize with INTER_CUBIC by scale, BGR-to-gray conversion, optional inversion (255 minus each pixel), then pytesseract.image_to_string over a PIL Image of the gray array with the config string "--oem <oem> --psm <psm>".
- emit(frame_num: int, text: str, out_path: Path, min_chars: int) -> None: stripped text longer than min_chars prints a cyan "frame <N>--><text>" line and appends the text plus a newline to out_path (append mode, UTF-8); otherwise a blue "frame <N>-->no text" line.
- worker(in_q, done_q, out_path, opts) -> None: loops until the None sentinel; per item it OCRs, emits, then reports (frame_num, text) on done_q.
- run_threaded(video: Path, out_path: Path, opts) -> None: cv2.VideoCapture; a bounded input Queue (maxsize = queue-size) whose blocking puts provide backpressure; dh.MAX_WORKERS non-daemon worker threads; frames numbered from frame-start; after end-of-video one None sentinel per worker; waits until every submitted frame is acknowledged on done_q, releases the capture, and joins the threads.
- run_sequential(video: Path, out_path: Path, opts) -> None: plain frame loop, no threads.
- build_parser() -> argparse.ArgumentParser; main(argv: Optional[list] = None) -> int.

## Behavior & Invariants
- The input must exist as a file, else parser.error("input video not found: <path>").
- The output path defaults to the input path with its suffix replaced by .txt; the output file is appended to, never truncated.
- main returns 0 on completion.
- cv2, PIL.Image, and pytesseract are imported lazily inside the functions that use them.

## Constraints
- Shebang: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations.
- Stdlib: argparse, os, pathlib, queue, sys, threading, typing. Third-party: cv2 (VideoCapture, resize, color conversion, INTER_CUBIC), Pillow (Image.fromarray), pytesseract (image_to_string). External: dh.MAX_WORKERS (an int) sizing the worker thread pool.
"""

from __future__ import annotations
import argparse
import os
from pathlib import Path
from queue import Queue
import sys
import threading
from typing import TYPE_CHECKING, Any, Optional

from dh import MAX_WORKERS


_ANSI: dict[str, str] = {"cyan": "\033[36m", "blue": "\033[34m", "reset": "\033[0m"}


def cprint(message: str, color: str = "cyan") -> None:

    prefix = _ANSI.get(color, "")
    sys.stdout.write(f"{prefix}{message}{_ANSI['reset']}\n")
    sys.stdout.flush()


def ocr_frame(frame: Any, scale: float, lang: str, psm: int, oem: int, invert: bool):

    import cv2
    from PIL import Image
    import pytesseract

    resized = cv2.resize(frame, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    gray = cv2.cvtColor(resized, cv2.COLOR_BGR2GRAY)
    if invert:
        gray = 255 - gray
    config = f"--oem {oem} --psm {psm}"
    return pytesseract.image_to_string(Image.fromarray(gray), lang=lang, config=config)


def emit(frame_num: int, text: str, out_path: Path, min_chars: int) -> None:
    if text and len(text.strip()) > min_chars:
        cprint(f"frame {frame_num}-->{text}", color="cyan")
        with out_path.open("a", encoding="utf-8") as fh:
            fh.write(text + "\n")
    else:
        cprint(f"frame {frame_num}-->no text", color="blue")


def worker(in_q: "Queue", done_q: "Queue", out_path: Path, opts: argparse.Namespace) -> None:
    while True:
        item = in_q.get()
        if item is None:
            break
        frame_num, frame = item
        text = ocr_frame(frame, opts.scale, opts.lang, opts.psm, opts.oem, opts.invert)
        emit(frame_num, text, out_path, opts.min_chars)
        done_q.put((frame_num, text))


def run_threaded(video: Path, out_path: Path, opts: argparse.Namespace) -> None:

    import cv2

    cap = cv2.VideoCapture(str(video))
    in_q: "Queue" = Queue(maxsize=opts.queue_size)
    done_q: "Queue" = Queue()
    workers = [
        threading.Thread(target=worker, args=(in_q, done_q, out_path, opts), daemon=False) for _ in range(MAX_WORKERS)
    ]
    for w in workers:
        w.start()
    count = 0
    frame_num = opts.frame_start
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        in_q.put((frame_num, frame))
        frame_num += 1
        count += 1
    for _ in workers:
        in_q.put(None)
    received = 0
    while received < count:
        done_q.get()
        received += 1
    cap.release()
    for w in workers:
        w.join()


def run_sequential(video: Path, out_path: Path, opts: argparse.Namespace) -> None:

    import cv2

    cap = cv2.VideoCapture(str(video))
    frame_num = opts.frame_start
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        text = ocr_frame(frame, opts.scale, opts.lang, opts.psm, opts.oem, opts.invert)
        emit(frame_num, text, out_path, opts.min_chars)
        frame_num += 1
    cap.release()


def build_parser() -> argparse.ArgumentParser:

    parser = argparse.ArgumentParser(
        prog="video_ocr", description="Extract on-screen text from a video using Tesseract OCR."
    )
    parser.add_argument("input", type=Path, help="Path to the input video.")
    parser.add_argument("-o", "--output", type=Path, default=None, help="Output text file (default: <input>.txt).")
    parser.add_argument(
        "-m",
        "--mode",
        choices=("threaded", "sequential"),
        default="threaded",
        help="Execution strategy (default: threaded).",
    )
    parser.add_argument(
        "-q",
        "--queue-size",
        type=int,
        default=os.cpu_count() or 1,
        help="Max size of the frame queue (default: CPU count).",
    )
    parser.add_argument(
        "-f", "--frame-start", type=int, default=None, help="First frame index (default: 1 threaded, 0 sequential)."
    )
    parser.add_argument(
        "-s", "--scale", type=float, default=1.5, help="Resize factor applied before OCR (default: 1.5)."
    )
    parser.add_argument("-l", "--lang", default="eng", help="Tesseract language (default: eng).")
    parser.add_argument("-p", "--psm", type=int, default=6, help="Tesseract PSM (default: 6).")
    parser.add_argument("-O", "--oem", type=int, default=3, help="Tesseract OEM (default: 3).")
    parser.add_argument(
        "-M", "--min-chars", type=int, default=5, help="Minimum stripped text length to record (default: 5)."
    )
    parser.add_argument(
        "-n", "--no-invert", dest="invert", action="store_false", help="Disable the 255-gray inversion step."
    )
    parser.set_defaults(invert=True)
    return parser


def main(argv: Optional[list] = None) -> int:

    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.input.is_file():
        parser.error(f"input video not found: {args.input}")
    if args.frame_start is None:
        args.frame_start = 1 if args.mode == "threaded" else 0
    out_path: Path = args.output if args.output is not None else args.input.with_suffix(".txt")
    if args.mode == "threaded":
        run_threaded(args.input, out_path, args)
    else:
        run_sequential(args.input, out_path, args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
