#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement whisper2txt.py, a Termux script that transcribes an audio file with OpenAI Whisper and saves the text.

## Goal
Transcribe the given audio file (for example .m4a) using the Whisper "base" model, write the full transcript to out.txt, and preview the transcribed text.

## Interface
- m4a_to_text_whisper(input_file, output_file="out.txt"): import whisper inside. Missing input file: print "Error: Input file '{input_file}' not found." and sys.exit(1). Print "Loading Whisper model...", load with whisper.load_model("base"), print "Processing: {input_file}", then result = model.transcribe(input_file). Write result["text"] to output_file UTF-8. Print "✓ Transcription saved to: {output_file}", then the preview: when the text is longer than 200 characters print "Transcribed text:" followed by the first 200 characters and an ellipsis; otherwise print "Transcribed text:" followed by the full text.
- "__main__": require exactly two argv items, else print "Usage: python m4a_to_text.py <input_file.m4a>" and exit 1; then transcribe argv[1] with the default output name.
- ; from __future__ import annotations; stdlib os and sys; third-party whisper (load_model and transcribe returning a dict containing "text").

## Constraints
The first run downloads the base model. Transcription or model-loading failures propagate uncaught.
"""

from __future__ import annotations
import os
import sys


def m4a_to_text_whisper(input_file, output_file="out.txt"):
    import whisper

    if not os.path.exists(input_file):
        print(f"Error: Input file '{input_file}' not found.")
        sys.exit(1)
    print("Loading Whisper model...")
    model = whisper.load_model("base")
    print(f"Processing: {input_file}")
    result = model.transcribe(input_file)
    with open(output_file, "w", encoding="utf-8") as f:
        f.write(result["text"])
    print(f"✓ Transcription saved to: {output_file}")
    print(
        f"Transcribed text:\n{result['text'][:200]}..."
        if len(result["text"]) > 200
        else f"Transcribed text:\n{result['text']}"
    )


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python m4a_to_text.py <input_file.m4a>")
        sys.exit(1)
    m4a_to_text_whisper(sys.argv[1])
