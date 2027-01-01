#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement audio2txt.py, a CLI that transcribes an M4A audio file to text using Google speech recognition.

## Goal
Convert an M4A recording to WAV in a temp file, transcribe it with speech_recognition's Google backend, write the text to out.txt (or a given output path), and always clean up the temp WAV.

## Interface
- m4a_to_text(input_file, output_file="out.txt"): full pipeline for one file.
Script entry: exactly one argv element required; otherwise print a usage line (Usage: python m4a_to_text.py <input_file.m4a>) plus an example line and exit 1; then call m4a_to_text(sys.argv[1]).

## Behavior and Invariants
- Third-party imports happen inside the function: pydub.AudioSegment and speech_recognition as sr.
- Missing input: print Error: Input file '<path>' not found. and exit 1. A non-.m4a extension only warns (Warning: Input file doesn't have .m4a extension. Continuing anyway...) and proceeds.
- Create a NamedTemporaryFile with suffix .wav and delete=False, remember its name.
- Convert: AudioSegment.from_file(input_file, format="m4a") exported to the temp WAV; announce Converting and Loading stages.
- Recognition: sr.Recognizer over the temp WAV via sr.AudioFile; call adjust_for_ambient_noise with duration 1, then record the whole source; announce the transcription stage.
- Success: write the text UTF-8 to output_file, print a saved confirmation, and print the transcribed text, truncated to the first 200 characters with an ellipsis when longer.
- sr.UnknownValueError: print Error: Speech recognition could not understand the audio and exit 1. sr.RequestError: print Error: Could not request results from speech recognition service; <details> and exit 1.
- The temp WAV is removed in a finally block whenever it exists.

## Constraints
Shebang: Termux env python; from __future__ import annotations first. Stdlib: os, sys, tempfile. Third-party pinned deps: pydub (AudioSegment.from_file and export to wav) and speech_recognition (Recognizer, AudioFile, recognize_google) as used above.

## Spec Gaps
None.
"""

from __future__ import annotations
import os
import sys
import tempfile


def m4a_to_text(input_file, output_file="out.txt"):
    from pydub import AudioSegment
    import speech_recognition as sr

    if not os.path.exists(input_file):
        print(f"Error: Input file '{input_file}' not found.")
        sys.exit(1)
    if not input_file.lower().endswith(".m4a"):
        print("Warning: Input file doesn't have .m4a extension. Continuing anyway...")
    print(f"Processing: {input_file}")
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as temp_wav:
        temp_wav_path = temp_wav.name
    try:
        print("Converting M4A to WAV...")
        audio = AudioSegment.from_file(input_file, format="m4a")
        audio.export(temp_wav_path, format="wav")
        recognizer = sr.Recognizer()
        print("Loading audio file...")
        with sr.AudioFile(temp_wav_path) as source:
            print("Adjusting for ambient noise...")
            recognizer.adjust_for_ambient_noise(source, duration=1)
            audio_data = recognizer.record(source)
        print("Transcribing audio to text...")
        try:
            text = recognizer.recognize_google(audio_data)
            with open(output_file, "w", encoding="utf-8") as f:
                f.write(text)
            print(f"✓ Transcription saved to: {output_file}")
            print(f"Transcribed text:\n{text[:200]}..." if len(text) > 200 else f"Transcribed text:\n{text}")
        except sr.UnknownValueError:
            print("Error: Speech recognition could not understand the audio")
            sys.exit(1)
        except sr.RequestError as e:
            print(f"Error: Could not request results from speech recognition service; {e}")
            sys.exit(1)
    finally:
        if os.path.exists(temp_wav_path):
            os.unlink(temp_wav_path)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python m4a_to_text.py <input_file.m4a>")
        print("Example: python m4a_to_text.py recording.m4a")
        sys.exit(1)
    input_file = sys.argv[1]
    m4a_to_text(input_file)
