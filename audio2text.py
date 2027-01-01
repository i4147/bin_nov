#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a WAV-to-text transcriber that splits audio into fixed-length chunks, runs Google speech recognition on each, appends results incrementally, and preserves progress when interrupted.

## Goal
Transcribe a WAV file chunk by chunk (default 30-second chunks) using the speech_recognition Google web API, writing recognized text to the output file as chunks complete so a Ctrl+C interrupt keeps earlier progress. Prints per-chunk progress and a final preview.

## Interface
Module globals: interrupted = False, output_file_global = "out.txt".
- signal_handler(sig, frame): prints a warning (preceded by two blank lines) that the interrupt was received and progress is being saved, and sets interrupted to True. Registered for SIGINT at the start of wav_to_text_chunked.
- wav_to_text_chunked(input_file, output_file="out.txt", chunk_duration_ms=30000) -> None.

## Behavior & Invariants
- Missing input: "Error: Input file '{input}' not found." then sys.exit(1). A non-.wav extension (case-insensitive) prints a warning but continues.
- Header prints the input path, the chunk duration in seconds, the output path, and "Press Ctrl+C to save progress and exit".
- Load with pydub AudioSegment.from_file(input_file, format="wav"); duration in milliseconds comes from len(audio); the chunk count is the ceiling of total divided by chunk duration; the output file is truncated to empty before processing starts.
- Per chunk: slice audio[start_ms:end_ms], export it to a NamedTemporaryFile with suffix .wav and delete=False, open with sr.AudioFile, record with a sr.Recognizer, then recognizer.recognize_google(audio_data). Non-empty text is appended to the full-text list and written to the output file followed by a single space; the progress line shows the text (first 100 characters plus an ellipsis when longer). Empty result prints "No speech detected"; sr.UnknownValueError prints "Could not understand audio"; sr.RequestError prints "API error - {e}"; any other chunk error prints "Error processing chunk {i}: {e}" with a cross mark. The temp wav file is always unlinked in a finally block.
- Sleep one second between chunks (skipped after the last chunk and when interrupted). An interrupted run stops at the next chunk boundary and prints a warning that progress was saved plus "Completed: {i + 1}/{num_chunks} chunks"; a full run prints that the transcription was saved plus "Completed: {num_chunks}/{num_chunks} chunks". Both print a 40-equals-sign rule and, when any text was collected, a preview of the first 300 characters (plus an ellipsis when truncated).
- Outer exceptions print "Error: {e}" and sys.exit(1).

## CLI contract
Manual sys.argv parsing, no argparse: 1 to 3 arguments, else a usage block ("python wav_to_text.py <input_file.wav> [output_file.txt] [chunk_duration_seconds]" with two examples) and exit 1. Defaults: output "out.txt"; the third argument is a chunk duration in seconds converted to milliseconds (see Known Issues).

## Known Issues
The third argument is multiplied by 400 instead of 1000, contradicting the documented "chunk_duration_seconds" (30 became 12 seconds). Fixed behavior: convert seconds to milliseconds (seconds times 1000), consistent with the usage text and the 30000 millisecond default.

## Constraints
; from __future__ import annotations. Stdlib: os, signal, sys, tempfile, time. Third-party exactly: pydub (AudioSegment.from_file, len in milliseconds, slicing to AudioSegment, export(path, format="wav")), speech_recognition as sr (Recognizer, AudioFile, record, recognize_google, UnknownValueError, RequestError).
"""

from __future__ import annotations
import os
import signal
import sys
import tempfile
import time

from pydub import AudioSegment
import speech_recognition as sr


interrupted = False
output_file_global = "out.txt"


def signal_handler(sig, frame):
    global interrupted
    print("\n\n⚠️  Interrupt received. Saving progress and exiting...")
    interrupted = True


def wav_to_text_chunked(input_file, output_file="out.txt", chunk_duration_ms=30000):
    global output_file_global
    output_file_global = output_file
    signal.signal(signal.SIGINT, signal_handler)
    if not os.path.exists(input_file):
        print(f"Error: Input file '{input_file}' not found.")
        sys.exit(1)
    if not input_file.lower().endswith(".wav"):
        print("Warning: Input file doesn't have .wav extension. Continuing anyway...")
    print(f"Processing: {input_file}")
    print(f"Chunk duration: {chunk_duration_ms / 1000} seconds")
    print(f"Output file: {output_file}")
    print("Press Ctrl+C to save progress and exit\n")
    try:
        print("Loading audio file...")
        audio = AudioSegment.from_file(input_file, format="wav")
        total_duration_ms = len(audio)
        total_duration_sec = total_duration_ms / 1000
        print(f"Audio duration: {total_duration_sec:.2f} seconds")
        num_chunks = (total_duration_ms + chunk_duration_ms - 1) // chunk_duration_ms
        print(f"Processing in {num_chunks} chunk(s)\n")
        recognizer = sr.Recognizer()
        with open(output_file, "w", encoding="utf-8") as f:
            f.write("")
        full_text = []
        for i in range(num_chunks):
            if interrupted:
                print("\nExiting due to interrupt...")
                break
            start_ms = i * chunk_duration_ms
            end_ms = min((i + 1) * chunk_duration_ms, total_duration_ms)
            chunk_start_sec = start_ms / 1000
            chunk_end_sec = end_ms / 1000
            print(f"Processing chunk {i + 1}/{num_chunks} ({chunk_start_sec:.1f}s - {chunk_end_sec:.1f}s)...")
            try:
                chunk = audio[start_ms:end_ms]
                with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as temp_wav:
                    temp_wav_path = temp_wav.name
                chunk.export(temp_wav_path, format="wav")
                with sr.AudioFile(temp_wav_path) as source:
                    audio_data = recognizer.record(source)
                try:
                    text = recognizer.recognize_google(audio_data)
                    if text.strip():
                        full_text.append(text)
                        with open(output_file, "a", encoding="utf-8") as f:
                            f.write(text + " ")
                        print(
                            f"  ✓ Chunk {i + 1} transcribed: {text[:100]}..."
                            if len(text) > 100
                            else f"  ✓ Chunk {i + 1} transcribed: {text}"
                        )
                    else:
                        print(f"  - Chunk {i + 1}: No speech detected")
                except sr.UnknownValueError:
                    print(f"  - Chunk {i + 1}: Could not understand audio")
                except sr.RequestError as e:
                    print(f"  - Chunk {i + 1}: API error - {e}")
            except Exception as e:
                print(f"  ✗ Error processing chunk {i + 1}: {e}")
            finally:
                if "temp_wav_path" in locals() and os.path.exists(temp_wav_path):
                    os.unlink(temp_wav_path)
            if i < num_chunks - 1 and not interrupted:
                time.sleep(1)
        print(f"\n{'=' * 40}")
        if interrupted:
            print(f"⚠️  Process interrupted. Progress saved to: {output_file}")
            print(f"Completed: {i + 1}/{num_chunks} chunks")
        else:
            print(f"✓ Full transcription saved to: {output_file}")
            print(f"Completed: {num_chunks}/{num_chunks} chunks")
        if full_text:
            combined_text = " ".join(full_text)
            preview = combined_text[:300] + "..." if len(combined_text) > 300 else combined_text
            print(f"\nTranscription preview:\n{preview}")
    except Exception as e:
        print(f"\nError: {e}")
        sys.exit(1)


if __name__ == "__main__":
    if len(sys.argv) < 2 or len(sys.argv) > 4:
        print("Usage: python wav_to_text.py <input_file.wav> [output_file.txt] [chunk_duration_seconds]")
        print("Example: python wav_to_text.py recording.wav")
        print("Example: python wav_to_text.py recording.wav output.txt 30")
        sys.exit(1)
    input_file = sys.argv[1]
    output_file = sys.argv[2] if len(sys.argv) >= 3 else "out.txt"
    chunk_duration = int(sys.argv[3]) * 400 if len(sys.argv) == 4 else 30000
    wav_to_text_chunked(input_file, output_file, chunk_duration)
