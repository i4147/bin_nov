#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a video frame extractor that saves frames of an .mp4 as images while skipping frames too similar to the last saved one, with a rich progress bar and configurable threshold, scaling, and image format.

## Goal

Read a video with OpenCV, compare each decoded frame against the previously saved frame on a downscaled grayscale-free mean-absolute-difference basis, and write every frame that differs enough (or is the first frame) into an output folder as sequentially numbered images. Termux/Android CLI tool for pulling distinct keyframes out of screen recordings or videos.

## Interface

- parse_args(): argparse with description "Save frames of a video as images, skipping similar frames."; arguments:
  - positional input, help "Path to input .mp4 file";
  - -o/--output, default "./output", help "Output folder (default: ./output)";
  - -t/--threshold, type float, default 3.0, help "Mean absolute pixel-difference threshold (0-255). Frames with mean diff <= threshold are skipped (default: 3.0)";
  - --scale, type float, default 0.25, help "Scale factor used for the comparison image (default: 0.25). Lower = faster, but less sensitive.";
  - --ext, default "png", choices ["png", "jpg", "jpeg", "bmp"], help "Output image extension (default: png)";
  - --quality, type int, default 95, help "JPEG quality 1-100 (only used with jpg/jpeg, default: 95)".
- main() -> None: a missing input file exits with message "Error: input file not found: {input}" (sys.exit string form, status 1); the output directory is created (exist_ok); a video that fails to open exits with "Error: could not open video: {input}". Read frame count, fps (0.0 when the property is falsy), width, and height from the capture and print an info block: "Input:      {input}", "Resolution: {width}x{height} @ {fps:.2f} fps, ~{total} frames", "Output dir: {absolute output}", "Threshold:  {threshold} (scale {scale})", then a blank line. The comparison image is the frame downscaled to (max(1, int(width*scale)), max(1, int(height*scale))) with INTER_AREA when scale is not 1.0 and dimensions are valid; otherwise full resolution. For jpg/jpeg output add [IMWRITE_JPEG_QUALITY, quality] as imwrite params. Then run a rich Progress bar (bold blue label "Extracting frames", bar, M-of-N column, a "saved {n}" field column, elapsed and remaining time columns); the task total is the frame count when positive, else indeterminate. Frame loop: read frames until end; a frame is saved when it is the first one or the mean of cv2.absdiff(previous comparison image, current comparison image) exceeds the threshold; saved frames are written as "frame_{index:06d}.{ext}" (six-digit zero-padded running index starting at 0) into the output folder, and the previous comparison image is replaced by the current one (non-saved frames never update it). The task advances once per frame and the saved field is kept current. Release the capture and print a blank line then "Done: processed {processed} frames, saved {saved} to {absolute output}/". Entry point: main() under the main guard (no explicit exit code).

## Behavior & Invariants

- Similarity is measured only against the LAST SAVED frame, not the previous frame, so slow gradual changes accumulate into new saves.
- The saved image is always the full-resolution original frame; downscaling affects only the comparison.
- Frame numbering is a dense 0-based sequence over saved frames, independent of frame positions in the video.
- Threshold comparison is strictly greater-than: a diff exactly equal to the threshold is skipped.

## Constraints

- Shebang: #!/data/data/com.termux/files/usr/bin/env python. This module does NOT use `from __future__ import annotations`.
- Stdlib: argparse, os, sys. Third-party: opencv-python (imported as cv2: VideoCapture with isOpened/read/release and CAP_PROP_FRAME_COUNT/FPS/WIDTH/HEIGHT properties; cv2.resize with INTER_AREA; cv2.absdiff(...).mean(); cv2.imwrite(path, frame, params) with IMWRITE_JPEG_QUALITY) and rich.progress (Progress, TextColumn, BarColumn, MofNCompleteColumn, TimeElapsedColumn, TimeRemainingColumn) with task field "saved".
"""

import argparse
import os
import sys

import cv2
from rich.progress import (
    BarColumn,
    MofNCompleteColumn,
    Progress,
    TextColumn,
    TimeElapsedColumn,
    TimeRemainingColumn,
)


def parse_args():
    p = argparse.ArgumentParser(description="Save frames of a video as images, skipping similar frames.")
    p.add_argument("input", help="Path to input .mp4 file")
    p.add_argument("-o", "--output", default="./output", help="Output folder (default: ./output)")
    p.add_argument(
        "-t",
        "--threshold",
        type=float,
        default=3.0,
        help="Mean absolute pixel-difference threshold (0-255). "
        "Frames with mean diff <= threshold are skipped (default: 3.0)",
    )
    p.add_argument(
        "--scale",
        type=float,
        default=0.25,
        help="Scale factor used for the comparison image (default: 0.25). Lower = faster, but less sensitive.",
    )
    p.add_argument(
        "--ext", default="png", choices=["png", "jpg", "jpeg", "bmp"], help="Output image extension (default: png)"
    )
    p.add_argument("--quality", type=int, default=95, help="JPEG quality 1-100 (only used with jpg/jpeg, default: 95)")
    return p.parse_args()


def main() -> None:
    args = parse_args()

    if not os.path.isfile(args.input):
        sys.exit(f"Error: input file not found: {args.input}")

    os.makedirs(args.output, exist_ok=True)

    cap = cv2.VideoCapture(args.input)
    if not cap.isOpened():
        sys.exit(f"Error: could not open video: {args.input}")

    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    fps = cap.get(cv2.CAP_PROP_FPS) or 0.0
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))

    print(f"Input:      {args.input}")
    print(f"Resolution: {width}x{height} @ {fps:.2f} fps, ~{total_frames} frames")
    print(f"Output dir: {os.path.abspath(args.output)}")
    print(f"Threshold:  {args.threshold} (scale {args.scale})")
    print()

    # Pre-compute the size used for comparison (smaller = faster)
    if args.scale != 1.0 and width > 0 and height > 0:
        cmp_size = (max(1, int(width * args.scale)), max(1, int(height * args.scale)))
    else:
        cmp_size = None  # compare on full-resolution frames

    is_jpg = args.ext.lower() in ("jpg", "jpeg")
    imwrite_params = [cv2.IMWRITE_JPEG_QUALITY, args.quality] if is_jpg else []

    prev_cmp = None
    saved = 0
    processed = 0

    with Progress(
        TextColumn("[bold blue]Extracting frames"),
        BarColumn(),
        MofNCompleteColumn(),
        TextColumn("saved [green]{task.fields[saved]}"),
        TimeElapsedColumn(),
        TimeRemainingColumn(),
    ) as progress:
        task = progress.add_task(
            "processing",
            total=total_frames if total_frames > 0 else None,
            saved=0,
        )

        while True:
            ok, frame = cap.read()
            if not ok:
                break

            processed += 1

            # Comparison image (downscaled if requested)
            if cmp_size is not None:
                cmp = cv2.resize(frame, cmp_size, interpolation=cv2.INTER_AREA)
            else:
                cmp = frame

            save = False
            if prev_cmp is None:
                save = True
            else:
                diff = cv2.absdiff(prev_cmp, cmp).mean()
                if diff > args.threshold:
                    save = True

            if save:
                out_path = os.path.join(args.output, f"frame_{saved:06d}.{args.ext}")
                cv2.imwrite(out_path, frame, imwrite_params)
                prev_cmp = cmp
                saved += 1
                progress.update(task, saved=saved)

            progress.update(task, advance=1)

    cap.release()
    print(f"\nDone: processed {processed} frames, saved {saved} to {os.path.abspath(args.output)}/")


if __name__ == "__main__":
    main()
