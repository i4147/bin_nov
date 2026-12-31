#!/data/data/com.termux/files/usr/bin/env python
"""
Extract frames from an .mp4 file as images, skipping frames that are similar
to the last saved frame. Uses OpenCV for video I/O and Rich for the progress bar.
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
