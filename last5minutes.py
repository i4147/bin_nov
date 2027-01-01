#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Extract the last five minutes of an audio file to a 320 kbps MP3.

## Goal
Termux media helper: given a media file path, decode it with moviepy and write the final stretch of audio to last_5_minutes.mp3 in the current directory at 320k bitrate and 44100 Hz.

## Interface
No functions; everything runs under a main guard. Input: the first command-line argument is the source file. Output: always the fixed name last_5_minutes.mp3.

## Behavior & Invariants
- Print "Loading file and extracting last 5 minutes..." before decoding.
- Open with AudioFileClip(file); start time = max(0, duration - 230), i.e. the last 230 seconds clamped at 0 for shorter files.
- Extract the segment with clip.subclipped(start_time, duration).
- Print progress in the form "Writing last_5_minutes.mp3 (<total duration in minutes, one decimal> min total → last 5 min)..." (includes a unicode right arrow), then write with write_audiofile(output, bitrate="320k", fps=44100).
- Finish by printing "Done! 🎉" (emoji included).
- A missing argument raises an unhandled IndexError; undecodable media propagates moviepy errors.

## Constraints

- Stdlib: sys. Third-party: moviepy, imported as from moviepy import AudioFileClip — contract as used: AudioFileClip(path) yields an object with a .duration attribute (seconds, float), a .subclipped(start, end) method returning a clip, and clip.write_audiofile(path, bitrate=..., fps=...).
"""

from __future__ import annotations
import sys

from moviepy import AudioFileClip


if __name__ == "__main__":
    file = sys.argv[1]
    output = "last_5_minutes.mp3"
    print("Loading file and extracting last 5 minutes...")
    audio = AudioFileClip(file)
    duration = audio.duration
    start_time = max(0, duration - 230)
    clip = audio.subclipped(start_time, duration)
    print(f"Writing {output} ({duration / 60:.1f} min total → last 5 min)...")
    clip.write_audiofile(output, bitrate="320k", fps=44100)
    print("Done! 🎉")
