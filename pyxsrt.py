#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement pyxsrt, a stdlib-only Termux CLI that uses ffprobe and ffmpeg to list, extract-all, or extract-one embedded subtitle streams from a video file into .srt (or codec-named) files, with configurable naming, overwrite and error policies.

## Goal
Probe a video for subtitle streams, then either list them, extract every one of them into named files, or extract a single chosen stream to <video>.srt. Runs on Android/Termux where ffmpeg/ffprobe are external binaries; the tool never parses video data itself, only ffprobe JSON.

## Interface
CLI (argparse, prog "extract_subs.py", subcommand required):
- Shared parent parser (add_help=False) used by extract and first: `-c` / `--check-ffmpeg` (store_true) runs "ffmpeg -version" first and aborts if missing; `-N` / `--no-overwrite` (store_true) omits the -y flag so ffmpeg prompts before overwriting.
- `extract VIDEO`: extracts all subtitle streams. Options: `-o` / `--output-dir` (str, default None, meaning the video's directory); `-a` / `--naming` with choices ("indexed", "rich", "codec"), default "indexed"; `-O` / `--on-error` with choices ("abort", "continue"), default "abort"; `-v` / `--verbose` (store_true) prints raw and parsed stream details.
- `first VIDEO`: extracts one stream to <video>.srt. Options: `-o` / `--output` (str, default None, meaning <video>.srt); `-n` / `--stream-index` (int, default 0), mapped as 0:s:N.
- `list VIDEO`: prints the streams without extracting; `-V` / `--verbose` (store_true) also prints the raw ffprobe stream records.
- No arguments at all (argv is None and sys.argv has only the script name): print help to stderr and return 2.
- Exit codes: 0 success (including a video with no subtitle streams), 1 on missing video/tools/probe/ffmpeg failures, 2 for the help case.

Constants: `SRT_CODEC_NAMES` = frozenset {"subrip", "srt"}; `PROBE_ENTRIES` = "stream=index,codec_name:stream_tags=language,title:stream_disposition=forced" (the -show_entries value).

Exceptions and data:
- `ToolError(RuntimeError)` and `MissingToolError(RuntimeError)` with no extra behavior.
- `SubtitleStream` frozen slots dataclass with fields in order: stream_index (int), relative_index (int), codec_name (str), language (str), title (str or None), forced (bool).

Functions:
- `require_ffmpeg() -> None`: run "ffmpeg -version" (check=True, output captured); FileNotFoundError raises MissingToolError("ffmpeg is required but not installed.").
- `probe_subtitles(video: Path) -> list[dict]`: run ffprobe with -v error, -select_streams s, -show_entries PROBE_ENTRIES, -of json, on the video path, capturing text output; missing binary raises MissingToolError("ffmpeg/ffprobe is required but not installed."); nonzero exit raises ToolError(stderr stripped or "ffprobe failed on <video>"); returns the JSON "streams" list (empty list when absent).
- `parse_stream(raw: dict, relative_index: int) -> SubtitleStream`: index from raw["index"], codec_name defaulting "sub", language from tags defaulting "und", title from tags or None, forced from the disposition dict (bool, default 0).
- `run_ffmpeg(args: list[str]) -> None`: run ["ffmpeg", *args] capturing text; same MissingToolError message; nonzero exit raises ToolError(stderr stripped or "ffmpeg failed").
- `extract_one(video: Path, subtitle_index: int, dest: Path, overwrite: bool) -> None`: build [-y when overwrite] -i video -map 0:s:<subtitle_index> dest and run it.
- `sanitize_rich_title(title: str) -> str`: replace every non-alphanumeric character with "_".
- `build_output_path(info: SubtitleStream, naming: str, video: Path, out_dir: Path) -> Path`: indexed = "<stem>.sub<relative_index>.<language>.srt"; rich = "<stem>.sub<stream_index>" plus ".<language>" when not "und", plus ".<sanitized title>" when a title exists, plus ".forced" when flagged, then ".srt"; codec = "<stem>.<language>" plus ".<title with spaces replaced by underscores>" when present, then "." + ("srt" when codec_name is in SRT_CODEC_NAMES, else codec_name). All under out_dir.
- `load_streams(video: Path) -> tuple[list[dict], list[SubtitleStream]]`: probe and parse in order.
- `cmd_extract(args) -> int`, `cmd_first(args) -> int`, `cmd_list(args) -> int`, `build_parser() -> argparse.ArgumentParser`, `main(argv: list[str] | None = None) -> int`.

Imports: argparse, dataclasses, json, pathlib, subprocess, sys, typing.TYPE_CHECKING. Stdlib only; ffmpeg and ffprobe are invoked as subprocesses with captured output (text mode).

## Behavior and Invariants
- All commands first check that the video path exists, printing "File not found:<path>" and returning 1 when not.
- extract: with --check-ffmpeg, run require_ffmpeg before probing (missing tool prints its message and returns 1). Probe failures print "Error probing file:<error>" and return 1. Verbose mode prints each raw stream dict and each parsed SubtitleStream before the "Found N subtitle streams." line. With zero streams print "No subtitle streams found." and return 0 without creating the output directory. Otherwise create the output directory (parents, exist_ok) and, per stream in probe order, compute the destination, print "Extracting subtitle stream <index>-><dest>" (verbose prints a detailed line with index, language, forced flag, codec and destination instead), then run extract_one with overwrite = not no_overwrite and relative_index as the map index. Missing ffmpeg aborts immediately (print message, return 1); a ToolError in "abort" mode prints "Error:<error>" and returns 1 at once, while in "continue" mode it prints "Failed to extract subtitle stream <index>:<error>", counts a failure, keeps going, and prints "Extracted:<dest>" for each success in that mode. After the loop, print "<failures> of <total> subtitle stream(s) failed." when any failed, then always print "Done." and return 0.
- first: destination defaults to the video path with suffix replaced by ".srt"; optional --check-ffmpeg runs first; any missing-tool or ToolError prints and returns 1; success returns 0 (silent).
- list: probe (no --check-ffmpeg support on this subcommand), print each parsed SubtitleStream, print raw dicts first when verbose, print "No subtitle streams found." when empty, return 0.
- Shebang `#!/data/data/com.termux/files/usr/bin/env python`, `from __future__ import annotations`, stdlib only, main-guard entry raising SystemExit(main()).
"""

from __future__ import annotations
import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import subprocess
import sys
from typing import TYPE_CHECKING


SRT_CODEC_NAMES: frozenset[str] = frozenset({"subrip", "srt"})
PROBE_ENTRIES: str = "stream=index,codec_name:stream_tags=language,title:stream_disposition=forced"


class ToolError(RuntimeError):
    pass


class MissingToolError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class SubtitleStream:
    stream_index: int
    relative_index: int
    codec_name: str
    language: str
    title: str | None
    forced: bool


def require_ffmpeg() -> None:

    try:
        subprocess.run(["ffmpeg", "-version"], check=True, capture_output=True)
    except FileNotFoundError:
        msg = "ffmpeg is required but not installed."
        raise MissingToolError(msg) from None


def probe_subtitles(video: Path) -> list[dict]:

    cmd: list[str] = [
        "ffprobe",
        "-v",
        "error",
        "-select_streams",
        "s",
        "-show_entries",
        PROBE_ENTRIES,
        "-of",
        "json",
        str(video),
    ]
    try:
        proc: subprocess.CompletedProcess[str] = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError:
        msg = "ffmpeg/ffprobe is required but not installed."
        raise MissingToolError(msg) from None
    if proc.returncode != 0:
        raise ToolError(proc.stderr.strip() or f"ffprobe failed on {video}")
    return json.loads(proc.stdout).get("streams", [])


def parse_stream(raw: dict, relative_index: int) -> SubtitleStream:
    tags: dict = raw.get("tags") or {}
    disposition: dict = raw.get("disposition") or {}
    return SubtitleStream(
        stream_index=int(raw["index"]),
        relative_index=relative_index,
        codec_name=raw.get("codec_name", "sub"),
        language=tags.get("language", "und"),
        title=tags.get("title") or None,
        forced=bool(disposition.get("forced", 0)),
    )


def run_ffmpeg(args: list[str]) -> None:

    try:
        proc: subprocess.CompletedProcess[str] = subprocess.run(["ffmpeg", *args], capture_output=True, text=True)
    except FileNotFoundError:
        msg = "ffmpeg/ffprobe is required but not installed."
        raise MissingToolError(msg) from None
    if proc.returncode != 0:
        raise ToolError(proc.stderr.strip() or "ffmpeg failed")


def extract_one(video: Path, subtitle_index: int, dest: Path, overwrite: bool) -> None:
    args: list[str] = []
    if overwrite:
        args.append("-y")
    args += ["-i", str(video), "-map", f"0:s:{subtitle_index}", str(dest)]
    run_ffmpeg(args)


def sanitize_rich_title(title: str) -> str:
    return "".join(ch if ch.isalnum() else "_" for ch in title)


def build_output_path(info: SubtitleStream, naming: str, video: Path, out_dir: Path) -> Path:
    stem: str = video.stem
    if naming == "indexed":
        name: str = f"{stem}.sub{info.relative_index}.{info.language}.srt"
    elif naming == "rich":
        parts: list[str] = [stem, f"sub{info.stream_index}"]
        if info.language != "und":
            parts.append(info.language)
        if info.title:
            parts.append(sanitize_rich_title(info.title))
        if info.forced:
            parts.append("forced")
        name = ".".join(parts) + ".srt"
    else:
        ext: str = "srt" if info.codec_name in SRT_CODEC_NAMES else info.codec_name
        name = f"{stem}.{info.language}"
        if info.title:
            name += f".{info.title.replace(' ', '_')}"
        name += f".{ext}"
    return out_dir / name


def load_streams(video: Path) -> tuple[list[dict], list[SubtitleStream]]:
    raw: list[dict] = probe_subtitles(video)
    return raw, [parse_stream(item, i) for i, item in enumerate(raw)]


def cmd_extract(args: argparse.Namespace) -> int:

    video: Path = Path(args.video)
    if not video.exists():
        print(f"File not found:{video}")
        return 1
    if args.check_ffmpeg:
        require_ffmpeg()
    try:
        raw_streams: list[dict]
        streams: list[SubtitleStream]
        raw_streams, streams = load_streams(video)
    except MissingToolError as exc:
        print(exc)
        return 1
    except ToolError as exc:
        print(f"Error probing file:{exc}")
        return 1
    if args.verbose:
        for item in raw_streams:
            print(item)
        for info in streams:
            print(info)
    if not streams:
        print("No subtitle streams found.")
        return 0
    out_dir: Path = Path(args.output_dir) if args.output_dir else video.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    if args.verbose:
        print(f"Found {len(streams)} subtitle streams.")
    failures: int = 0
    for info in streams:
        dest: Path = build_output_path(info, args.naming, video, out_dir)
        if args.verbose:
            print(
                f"Extracting stream index {info.stream_index} "
                f"(Lang:{info.language},Forced:{info.forced},"
                f"Codec:{info.codec_name})->{dest}"
            )
        else:
            print(f"Extracting subtitle stream {info.stream_index}->{dest}")
        try:
            extract_one(video, info.relative_index, dest, overwrite=not args.no_overwrite)
        except MissingToolError as exc:
            print(exc)
            return 1
        except ToolError as exc:
            if args.on_error == "abort":
                print(f"Error:{exc}")
                return 1
            print(f"Failed to extract subtitle stream {info.stream_index}:{exc}")
            failures += 1
        else:
            if args.on_error == "continue":
                print(f"Extracted:{dest}")
    if failures:
        print(f"{failures} of {len(streams)} subtitle stream(s) failed.")
    print("Done.")
    return 0


def cmd_first(args: argparse.Namespace) -> int:

    video: Path = Path(args.video)
    if not video.exists():
        print(f"File not found:{video}")
        return 1
    dest: Path = Path(args.output) if args.output else video.with_suffix(".srt")
    if args.check_ffmpeg:
        require_ffmpeg()
    try:
        extract_one(video, args.stream_index, dest, overwrite=not args.no_overwrite)
    except MissingToolError as exc:
        print(exc)
        return 1
    except ToolError as exc:
        print(f"Error:{exc}")
        return 1
    return 0


def cmd_list(args: argparse.Namespace) -> int:

    video: Path = Path(args.video)
    if not video.exists():
        print(f"File not found:{video}")
        return 1
    try:
        raw_streams: list[dict]
        streams: list[SubtitleStream]
        raw_streams, streams = load_streams(video)
    except MissingToolError as exc:
        print(exc)
        return 1
    except ToolError as exc:
        print(f"Error probing file:{exc}")
        return 1
    if args.verbose:
        for item in raw_streams:
            print(item)
    for info in streams:
        print(info)
    if not streams:
        print("No subtitle streams found.")
    return 0


def build_parser() -> argparse.ArgumentParser:

    parser: argparse.ArgumentParser = argparse.ArgumentParser(
        prog="extract_subs.py", description="Extract embedded subtitle streams from a video file using ffmpeg/ffprobe."
    )
    common: argparse.ArgumentParser = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "-c",
        "--check-ffmpeg",
        action="store_true",
        help="run 'ffmpeg -version' first and abort if missing (exsrt2.py behaviour)",
    )
    common.add_argument(
        "-N",
        "--no-overwrite",
        action="store_true",
        help="omit -y so ffmpeg prompts before overwriting existing files (exsrt.py behaviour)",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    p_extract = sub.add_parser("extract", parents=[common], help="extract all subtitle streams")
    p_extract.add_argument("video", help="video file containing subtitle streams")
    p_extract.add_argument(
        "-o",
        "--output-dir",
        default=None,
        help="output directory (default: video's directory; xsub.py used 'subtitles')",
    )
    p_extract.add_argument(
        "-a",
        "--naming",
        choices=("indexed", "rich", "codec"),
        default="indexed",
        help="output naming scheme: indexed=stem.sub<i>.<lang>.srt, "
        "rich=stem.sub<abs>.<lang>.<Title>.forced.srt, "
        "codec=stem.<lang>[.<Title>].<srt|codec> (default: indexed)",
    )
    p_extract.add_argument(
        "-O",
        "--on-error",
        choices=("abort", "continue"),
        default="abort",
        help="abort at first ffmpeg failure or continue with the next stream (default: abort)",
    )
    p_extract.add_argument(
        "-v", "--verbose", action="store_true", help="also print raw and parsed stream details (exsrt3.py behaviour)"
    )
    p_first = sub.add_parser("first", parents=[common], help="extract one subtitle stream to <video>.srt")
    p_first.add_argument("video", help="video file containing subtitle streams")
    p_first.add_argument("-o", "--output", default=None, help="output .srt path (default: <video>.srt)")
    p_first.add_argument(
        "-n", "--stream-index", type=int, default=0, help="subtitle stream to map, as 0:s:N (default: 0)"
    )
    p_list = sub.add_parser("list", help="list subtitle streams without extracting")
    p_list.add_argument("video", help="video file containing subtitle streams")
    p_list.add_argument("-V", "--verbose", action="store_true", help="also print raw ffprobe stream records")
    return parser


def main(argv: list[str] | None = None) -> int:

    parser: argparse.ArgumentParser = build_parser()
    if argv is None and len(sys.argv) == 1:
        parser.print_help(sys.stderr)
        return 2
    args: argparse.Namespace = parser.parse_args(argv)
    if args.command == "extract":
        return cmd_extract(args)
    if args.command == "first":
        return cmd_first(args)
    return cmd_list(args)


if __name__ == "__main__":
    raise SystemExit(main())
