#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a video face annotator: draw rectangles around detected faces frame by frame and save the annotated video.

## Interface
- detect_and_save_faces(input_video_path: str, output_video_path: str = "out.mp4") -> None: cv2 imported locally.
- Pipeline: a missing input prints "Error: Input video file not found at '<path>'" and calls sys.exit(1). The cascade file is cv2.data.haarcascades joined with "haarcascade_frontalface_default.xml"; missing prints that path plus the advice "Please download it or ensure OpenCV is correctly installed." and exits 1. A VideoCapture that fails to open prints "Error: Could not open video file '<path>'" and exits 1. The VideoWriter uses the MJPG fourcc, the source frame width, height and fps; a writer that fails to open prints "Error: Could not open video writer for '<path>'", releases the capture and exits 1.
- Detection loop: convert each frame to grayscale; detectMultiScale with scaleFactor 1.1, minNeighbors 5, minSize (30, 30); draw one rectangle per detection in color (255, 0, 0) with thickness 2 on the original frame; write the frame. Every 100 frames print "Processed <n> frames...". On finish print "Finished processing. Total frames processed: <n>", then release capture and writer.
- Main guard: argv[1] required, usage "python detect_faces.py <input_video_path> [output_video_path]" and exit 1; argv[2] optional output, default "out.mp4". Create the output's parent directory when missing, printing "Created output directory: <dir>". After the run print "Video processing complete.".

## Constraints
; from __future__ import annotations; stdlib pathlib/sys; third-party cv2 (OpenCV): cv2.data.haarcascades, CascadeClassifier, VideoCapture, VideoWriter, VideoWriter_fourcc, cvtColor, detectMultiScale, rectangle.
"""

from __future__ import annotations
from pathlib import Path
import sys


def detect_and_save_faces(input_video_path: str, output_video_path: str = "out.mp4") -> None:
    import cv2

    if not Path(input_video_path).exists():
        print(f"Error: Input video file not found at '{input_video_path}'")
        sys.exit(1)
    cascade_path = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
    if not Path(cascade_path).exists():
        print(f"Error: Haar Cascade classifier file not found at '{cascade_path}'")
        print("Please download it or ensure OpenCV is correctly installed.")
        sys.exit(1)
    face_cascade = cv2.CascadeClassifier(cascade_path)
    cap = cv2.VideoCapture(input_video_path)
    if not cap.isOpened():
        print(f"Error: Could not open video file '{input_video_path}'")
        sys.exit(1)
    frame_width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    frame_height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps = cap.get(cv2.CAP_PROP_FPS)
    fourcc = cv2.VideoWriter_fourcc(*"MJPG")
    out = cv2.VideoWriter(output_video_path, fourcc, fps, (frame_width, frame_height))
    if not out.isOpened():
        print(f"Error: Could not open video writer for '{output_video_path}'")
        cap.release()
        sys.exit(1)
    print(f"Processing video: '{input_video_path}'")
    print(f"Saving annotated video to: '{output_video_path}'")
    frame_count = 0
    while True:
        ret, frame = cap.read()
        if not ret:
            break
        frame_count += 1
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        faces = face_cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(30, 30))
        for x, y, w, h in faces:
            cv2.rectangle(frame, (x, y), (x + w, y + h), (255, 0, 0), 2)
        out.write(frame)
        if frame_count % 100 == 0:
            print(f"Processed {frame_count} frames...")
    print(f"Finished processing. Total frames processed: {frame_count}")
    cap.release()
    out.release()


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python detect_faces.py <input_video_path> [output_video_path]")
        sys.exit(1)
    input_file = sys.argv[1]
    output_file = "out.mp4"
    if len(sys.argv) > 2:
        output_file = sys.argv[2]
    output_dir = Path(output_file).parent
    if output_dir and not Path(output_dir).exists():
        Path(output_dir).mkdir(parents=True)
        print(f"Created output directory: {output_dir}")
    detect_and_save_faces(input_file, output_file)
    print("Video processing complete.")
