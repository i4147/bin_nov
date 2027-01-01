#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement an OCR pipeline that extracts burned-in subtitles from a video: sample frames, OCR the bottom subtitle band with tesseract in parallel, merge repeated lines, and write an SRT file.

## Goal
Input: a video file (Termux, OpenCV with ffmpeg backend). Output: a SubRip .srt with timestamps derived from the video's native fps; default OCR language "fas" (Persian). Library-style API plus a thin argv-based CLI.

## Interface
- _ocr_worker(frame_data: tuple, ocr_config: str) -> tuple[float, str]: input is (timestamp, BGR ndarray); grayscale, OTSU binary threshold, pytesseract.image_to_string(binary, config=ocr_config).strip(); prints the text; any exception returns the timestamp with an empty text.
- _frames_are_similar(a, b, threshold=0.97) -> bool: resize both frames to 64x32, absdiff, similarity = 1 - diff.sum() / (diff.size * 255); similar when at or above the threshold.
- extract_frames(video_path: str, sample_fps=2.0, subtitle_top_ratio=0.75) -> list[(timestamp, region)]: cv2.VideoCapture; unopenable raises OSError "Cannot open video: {path}"; native fps from CAP_PROP_FPS with a 25.0 fallback when zero; sample every max(1, int(native_fps / sample_fps)) frames; region = the frame rows from int(height * subtitle_top_ratio) down (the bottom band), copied; a region is kept only when it is the first or dissimilar from the previously kept one; timestamp = frame_index / native_fps; prints the running frame count as progress; releases the capture.
- _merge_subtitles(subtitles: list[dict], gap_threshold=1.0) -> list[dict]: dicts with start, end and text keys; consecutive entries with identical text and a start within gap_threshold of the current end extend it; others are flushed in order; empty input returns an empty list.
- extract_burned_subs_ocr(video_path: str, output_srt_path: str, lang="fas", sample_fps=2.0, workers: int | None = None) -> None: workers defaults to max(1, cpu_count - 1); OCR config "--oem 3 --psm 6 -l {lang}"; a multiprocessing Pool maps _ocr_worker over frames; spans are (t, t + 1/sample_fps) for nonempty texts, sorted by start, then merged; the SRT is written UTF-8 as index line, "HH:MM:SS,mmm --> HH:MM:SS,mmm", text line, blank line. Prints stage banners [1/3], [2/3], [3/3] and "Done.".
- format_time(seconds: float) -> str: two-digit hours, minutes and seconds, three-digit milliseconds, comma before milliseconds.
CLI (no argparse): with fewer than 2 argv entries print "Usage: python xburned_sub.py <video> [output.srt] [sample_fps] [workers]" and exit 1; output defaults to "extracted_subs.srt", sample fps to 2.0, workers to 4; language is not CLI-selectable.

## Known Issues
- format_time scaled the fractional second by 400, producing milliseconds outside the SRT 000-999 range; fixed behavior scales by 1000.
- The workers argument was ignored (the pool was hard-coded to 4 processes); fixed behavior sizes the pool from workers.
- The usage string contained HTML-escaped angle brackets; fixed behavior prints plain angle brackets.

## Constraints
 Top-level imports: functools.partial, sys, numpy (np.ndarray annotations only). cv2, pytesseract and multiprocessing are imported lazily inside functions. Third-party contracts as used: cv2 (VideoCapture, CAP_PROP_FPS, cvtColor, threshold with THRESH_BINARY plus THRESH_OTSU, resize, absdiff), pytesseract.image_to_string, numpy arrays.
- Entry: the main guard parses sys.argv and calls extract_burned_subs_ocr.
"""

from __future__ import annotations
from functools import partial
import sys

import numpy as np


def _ocr_worker(frame_data: tuple, ocr_config: str) -> tuple[float, str]:
    import cv2
    import pytesseract

    time_pos, subtitle_region = frame_data
    try:
        gray = cv2.cvtColor(subtitle_region, cv2.COLOR_BGR2GRAY)
        _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
        text = pytesseract.image_to_string(binary, config=ocr_config).strip()
        print(text)
        return time_pos, text
    except Exception:
        return time_pos, ""


def _frames_are_similar(a: np.ndarray, b: np.ndarray, threshold: float = 0.97) -> bool:
    import cv2

    small_a = cv2.resize(a, (64, 32))
    small_b = cv2.resize(b, (64, 32))
    diff = cv2.absdiff(small_a, small_b)
    similarity = 1.0 - diff.sum() / (diff.size * 255.0)
    return similarity >= threshold


def extract_frames(
    video_path: str, sample_fps: float = 2.0, subtitle_top_ratio: float = 0.75
) -> list[tuple[float, np.ndarray]]:
    import cv2

    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise OSError(f"Cannot open video: {video_path}")
    native_fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    frame_interval = max(1, int(native_fps / sample_fps))
    frames: list[tuple[float, np.ndarray]] = []
    prev_region: np.ndarray | None = None
    frame_count = 0
    while True:
        ret, frame = cap.read()
        if not ret:
            break
        if frame_count % frame_interval == 0:
            h = frame.shape[0]
            region = frame[int(h * subtitle_top_ratio) :].copy()
            if prev_region is None or not _frames_are_similar(prev_region, region):
                frames.append((frame_count / native_fps, region))
                prev_region = region
        frame_count += 1
        print(frame_count)
    cap.release()
    return frames


def _merge_subtitles(subtitles: list[dict], gap_threshold: float = 1.0) -> list[dict]:
    if not subtitles:
        return []
    merged: list[dict] = []
    cur = dict(subtitles[0])
    for sub in subtitles[1:]:
        same_text = sub["text"] == cur["text"]
        close_enough = sub["start"] - cur["end"] <= gap_threshold
        if same_text and close_enough:
            cur["end"] = sub["end"]
        else:
            merged.append(cur)
            cur = dict(sub)
    merged.append(cur)
    return merged


def extract_burned_subs_ocr(
    video_path: str, output_srt_path: str, lang: str = "fas", sample_fps: float = 2.0, workers: int | None = None
) -> None:
    import multiprocessing

    if workers is None:
        workers = max(1, multiprocessing.cpu_count() - 1)
    print(f"[1/3] Extracting frames  ({sample_fps} fps sample)…")
    frames = extract_frames(video_path, sample_fps=sample_fps)
    print(f"      {len(frames)} unique frames queued for OCR")
    ocr_config = f"--oem 3 --psm 6 -l {lang}"
    worker_fn = partial(_ocr_worker, ocr_config=ocr_config)
    print(f"[2/3] Running OCR with {workers} worker(s)…")
    with multiprocessing.Pool(processes=4) as pool:
        results: list[tuple[float, str]] = pool.map(worker_fn, frames)
    subtitles = [{"start": t, "end": t + 1.0 / sample_fps, "text": txt} for t, txt in results if txt]
    subtitles.sort(key=lambda s: s["start"])
    subtitles = _merge_subtitles(subtitles)
    print(f"[3/3] Writing {len(subtitles)} subtitle(s) → {output_srt_path}")
    with open(output_srt_path, "w", encoding="utf-8") as f:
        for i, sub in enumerate(subtitles, 1):
            f.write(f"{i}\n")
            f.write(f"{format_time(sub['start'])} --> {format_time(sub['end'])}\n")
            f.write(f"{sub['text']}\n\n")
    print("Done.")


def format_time(seconds: float) -> str:
    h = int(seconds // 3600)
    m = int(seconds % 3600 // 60)
    s = seconds % 60
    ms = int((s - int(s)) * 400)
    return f"{h:02d}:{m:02d}:{int(s):02d},{ms:03d}"


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python script.py &lt;video&gt; [output.srt] [sample_fps] [workers]")
        sys.exit(1)
    video = sys.argv[1]
    output = sys.argv[2] if len(sys.argv) > 2 else "extracted_subs.srt"
    fps_arg = float(sys.argv[3]) if len(sys.argv) > 3 else 2.0
    worker_arg = int(sys.argv[4]) if len(sys.argv) > 4 else 4
    extract_burned_subs_ocr(video, output, sample_fps=fps_arg, workers=worker_arg)
