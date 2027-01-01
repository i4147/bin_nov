#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a speech and text utility CLI with three subcommands: transcribe audio to text (Google Web Speech or Whisper), speak a text file aloud in bounded chunks via a speaker command, and play audio through GStreamer.

## Goal
Termux-oriented media helper: transcribe converts an audio file into a text file; speak reads a UTF-8 text file aloud in chunks using an external speaker program (termux-tts-speak by default); play streams a local file or http(s) URL with a GStreamer playbin until end of stream.

## Interface
Constants: DEFAULT_OUTPUT "out.txt", DEFAULT_CHUNK_SECONDS 30, DEFAULT_MAX_CHARS 3000, DEFAULT_WHISPER_MODEL "base".
- _missing(package: str, pip_name: str) -> SystemExit carrying "Missing optional dependency '{package}'. Install it with: pip install {pip_name}".
- chunk_text(text: str, max_chars: int = DEFAULT_MAX_CHARS) -> list[str].
- transcribe_google(audio_path: Path, output: Path, chunk_seconds: int) -> int; transcribe_whisper(audio_path: Path, output: Path, model_name: str) -> int.
- cmd_transcribe(args), cmd_speak(args), cmd_play(args) -> int; build_parser() -> argparse.ArgumentParser; main(argv: Sequence[str] | None = None) -> int returning int(handler(args)).

Parser: description "Speech <-> text utilities."; required subparsers dest "command", handlers wired via set_defaults: transcribe (positional input Path; -o/--output Path default out.txt; -e/--engine choices google|whisper default google; -c/--chunk-seconds int default 30; -m/--model default base), speak (positional file Path; -M/--max-chars int default 3000; -s/--speaker default "termux-tts-speak"; -n/--dry-run store_true), play (positional sound string).

## Behavior & Invariants
- chunk_text strips each line; oversize lines are hard-split into max_chars slices; lines join the pending chunk with a newline while the candidate stays within the limit, otherwise the pending chunk flushes; whitespace-only chunks are dropped; order preserved.
- transcribe_google: lazily import pydub and speech_recognition; a missing dependency must surface the _missing message for "speech_recognition/pydub" (pip names SpeechRecognition and pydub) instead of a traceback. Truncate the output file first via dh.atomic_write; chunk length is chunk_seconds times 1000, or the whole file when chunk_seconds is 0, with a ceil-derived count; each chunk exports to a temp wav that is always unlinked, then recognize_google runs; per-chunk failures (UnknownValueError, RequestError, OSError) print "- chunk i/n: {exc}" and continue; recognized text is appended to the output followed by a space with a 100-char preview printed; return 0 only when some chunk produced speech, else 1.
- transcribe_whisper: lazy whisper import; load the model, transcribe, atomic-write the full text, print a 200-char preview, return 0.
- transcribe: missing input -> stderr "Error: input not found: {p}" and 1. speak: missing file -> "Error: file not found: {p}" and 1; text read with errors ignored; speaker string split with shlex; each chunk runs subprocess.run([*cmd, chunk], check=True); FileNotFoundError -> "Error: speaker command not found: {first token}" and 1; a non-zero speaker exit aborts via CalledProcessError; --dry-run only prints chunk progress.
- play: http(s) values pass through as the URI; files become file:// URIs of the absolute percent-encoded path; gi.require_version("Gst", "1.0") failure raises the _missing SystemExit naming PyGObject; playbin must enter PLAYING asynchronously, otherwise print "Error: could not start playback." and return 1; block until EOS, reset to NULL, return 0.

## Constraints
Stdlib only; optional third parties imported lazily: pydub plus SpeechRecognition (google), openai-whisper (whisper), PyGObject gi with GStreamer 1.0 (play). dh.atomic_write creates/overwrites output files. Shebang and from __future__ import annotations required.
"""

from __future__ import annotations
import argparse
from collections.abc import Sequence
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
from typing import TYPE_CHECKING

from dh import atomic_write


DEFAULT_OUTPUT: str = "out.txt"
DEFAULT_CHUNK_SECONDS: int = 30
DEFAULT_MAX_CHARS: int = 3000
DEFAULT_WHISPER_MODEL: str = "base"


def _missing(package: str, pip_name: str) -> SystemExit:
    return SystemExit(f"Missing optional dependency '{package}'. Install it with: pip install {pip_name}")


def chunk_text(text: str, max_chars: int = DEFAULT_MAX_CHARS) -> list[str]:
    chunks: list[str] = []
    current: str = ""
    for raw_line in text.splitlines():
        line: str = raw_line.strip()
        while len(line) > max_chars:
            if current:
                chunks.append(current)
                current = ""
            chunks.append(line[:max_chars])
            line = line[max_chars:]
        candidate: str = f"{current}\n{line}".strip() if current else line
        if len(candidate) <= max_chars:
            current = candidate
        else:
            if current:
                chunks.append(current)
            current = line
    if current.strip():
        chunks.append(current)
    return [c for c in chunks if c.strip()]


def transcribe_google(audio_path: Path, output: Path, chunk_seconds: int) -> int:

    from pydub import AudioSegment
    import speech_recognition as sr

    try:
        pass
    except ImportError:
        msg = "speech_recognition/pydub"
        raise _missing(msg, "SpeechRecognition pydub") from None
    audio = AudioSegment.from_file(str(audio_path))
    total_ms: int = len(audio)
    chunk_ms: int = chunk_seconds * 1000 if chunk_seconds > 0 else total_ms
    num_chunks: int = max(1, (total_ms + chunk_ms - 1) // chunk_ms)
    recognizer = sr.Recognizer()
    atomic_write(output, "", encoding="utf-8")
    parts: list[str] = []
    print(f"Processing {audio_path} ({total_ms / 1000:.1f}s) in {num_chunks} chunk(s)")
    for index in range(num_chunks):
        chunk = audio[index * chunk_ms : min((index + 1) * chunk_ms, total_ms)]
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as handle:
            tmp: str = handle.name
        try:
            chunk.export(tmp, format="wav")
            with sr.AudioFile(tmp) as source:
                data = recognizer.record(source)
            text: str = recognizer.recognize_google(data)
        except (sr.UnknownValueError, sr.RequestError, OSError) as exc:
            print(f"  - chunk {index + 1}/{num_chunks}: {exc}")
            continue
        finally:
            Path(tmp).unlink(missing_ok=True)
        if text.strip():
            parts.append(text)
            with output.open("a", encoding="utf-8") as sink:
                sink.write(text + " ")
            print(f"  + chunk {index + 1}/{num_chunks}: {text[:100]}")
    print(f"Saved transcription to {output} ({len(parts)} chunk(s) with speech)")
    return 0 if parts else 1


def transcribe_whisper(audio_path: Path, output: Path, model_name: str) -> int:

    import whisper

    try:
        pass
    except ImportError:
        msg = "whisper"
        raise _missing(msg, "openai-whisper") from None
    print(f"Loading Whisper model '{model_name}'...")
    model = whisper.load_model(model_name)
    result: dict[str, object] = model.transcribe(str(audio_path))
    text: str = str(result["text"])
    atomic_write(output, text, encoding="utf-8")
    print(f"Saved transcription to {output}")
    print(text[:200])
    return 0


def cmd_transcribe(args: argparse.Namespace) -> int:

    if not args.input.is_file():
        print(f"Error: input not found: {args.input}", file=sys.stderr)
        return 1
    if args.engine == "whisper":
        return transcribe_whisper(args.input, args.output, args.model)
    return transcribe_google(args.input, args.output, args.chunk_seconds)


def cmd_speak(args: argparse.Namespace) -> int:

    if not args.file.is_file():
        print(f"Error: file not found: {args.file}", file=sys.stderr)
        return 1
    text: str = args.file.read_text(encoding="utf-8", errors="ignore")
    chunks: list[str] = chunk_text(text, args.max_chars)
    command: list[str] = shlex.split(args.speaker)
    print(f"Loaded {args.file}: {len(chunks)} chunk(s), speaker={args.speaker!r}")
    for index, chunk in enumerate(chunks, start=1):
        print(f"Speaking chunk {index}/{len(chunks)} ({len(chunk)} chars)...")
        if args.dry_run:
            continue
        try:
            subprocess.run([*command, chunk], check=True)
        except FileNotFoundError:
            print(f"Error: speaker command not found: {command[0]}", file=sys.stderr)
            return 1
    return 0


def cmd_play(args: argparse.Namespace) -> int:

    from urllib.request import pathname2url
    import gi
    from gi.repository import Gst

    try:
        gi.require_version("Gst", "1.0")
    except (ImportError, ValueError):
        msg = "gi (PyGObject)"
        raise _missing(msg, "PyGObject  # plus distro GStreamer") from None
    sound: str = args.sound
    uri: str = (
        sound if sound.startswith(("http://", "https://")) else "file://" + pathname2url(str(Path(sound).absolute()))
    )
    Gst.init(None)
    playbin = Gst.ElementFactory.make("playbin", "playbin")
    playbin.props.uri = uri
    if playbin.set_state(Gst.State.PLAYING) != Gst.StateChangeReturn.ASYNC:
        print("Error: could not start playback.", file=sys.stderr)
        return 1
    playbin.get_bus().poll(Gst.MessageType.EOS, Gst.CLOCK_TIME_NONE)
    playbin.set_state(Gst.State.NULL)
    return 0


def build_parser() -> argparse.ArgumentParser:

    parser = argparse.ArgumentParser(description="Speech <-> text utilities.")
    sub = parser.add_subparsers(dest="command", required=True)
    tr = sub.add_parser("transcribe", help="Audio -> text (Google Web Speech or Whisper)")
    tr.add_argument("input", type=Path, help="Input audio file (wav/m4a/mp3/...)")
    tr.add_argument(
        "-o", "--output", type=Path, default=Path(DEFAULT_OUTPUT), help=f"Output text file (default: {DEFAULT_OUTPUT})"
    )
    tr.add_argument("-e", "--engine", choices=("google", "whisper"), default="google")
    tr.add_argument(
        "-c",
        "--chunk-seconds",
        type=int,
        default=DEFAULT_CHUNK_SECONDS,
        help="Google engine: seconds per request, 0 = whole file (default: 30)",
    )
    tr.add_argument("-m", "--model", default=DEFAULT_WHISPER_MODEL, help="Whisper engine: model name (default: base)")
    tr.set_defaults(handler=cmd_transcribe)
    sp = sub.add_parser("speak", help="Read a text file aloud in chunks")
    sp.add_argument("file", type=Path, help="Text file to speak")
    sp.add_argument(
        "-M", "--max-chars", type=int, default=DEFAULT_MAX_CHARS, help="Max characters per utterance (default: 3000)"
    )
    sp.add_argument(
        "-s",
        "--speaker",
        default="termux-tts-speak",
        help="Command that speaks its last argument (default: termux-tts-speak)",
    )
    sp.add_argument("-n", "--dry-run", action="store_true", help="Only list the chunks")
    sp.set_defaults(handler=cmd_speak)
    pl = sub.add_parser("play", help="Play an audio file/URL with GStreamer")
    pl.add_argument("sound", help="Audio file path or http(s) URL")
    pl.set_defaults(handler=cmd_play)
    return parser


def main(argv: Sequence[str] | None = None) -> int:

    args: argparse.Namespace = build_parser().parse_args(argv)
    handler = args.handler
    return int(handler(args))


if __name__ == "__main__":
    raise SystemExit(main())
