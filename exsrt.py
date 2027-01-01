#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement exsrt.py, a CLI wrapper around the py_subtitle_extractor library that lists the subtitle tracks of a Matroska file and extracts one track to a .srt next to it.

## Interface
- def main() -> None; wrapped in raise SystemExit(main()). Library functions imported inside main: extract_subtitle_tracks(path: str) returns a list of dicts with keys track_number, codec_id, language, name; extract_subtitles_as_srt(path: str, track_number: int) returns SRT text.

## Behavior and invariants
Usage: ARGV0 <input.mkv> [track_number]. No argument: print the usage line and exit 1. Input not a file: print "Error: file not found: PATH" and exit 1. No tracks found: print "No subtitle tracks found in PATH" and exit 1. Otherwise print "Subtitle tracks in NAME:" then one line per track: "  Track #N: CODEC [LANGUAGE] – NAME" using an en dash. An explicit track argument must parse as an integer ("Error: track number must be an integer, got VALUE", exit 1); the default is the first track's number. A track number outside the found set prints "Error: track #N not found. Available: SORTED_NUMBERS" and exits 1. The output path is the input with suffix replaced by .srt; print an empty line then "Extracting track #N -> OUTPUTNAME", write the SRT text as UTF-8, then print "Done.".

## Constraints
Shebang "#!/data/data/com.termux/files/usr/bin/env python"; NO from __future__ import annotations; stdlib pathlib, sys; third-party py_subtitle_extractor as above, imported lazily inside main.
"""

from pathlib import Path
import sys


def main() -> None:
    from py_subtitle_extractor import extract_subtitle_tracks, extract_subtitles_as_srt

    if len(sys.argv) < 2:
        print(f"Usage: {sys.argv[0]} <input.mkv> [track_number]")
        sys.exit(1)

    input_path = Path(sys.argv[1])
    output_path = input_path.with_suffix(".srt")

    if not input_path.is_file():
        print(f"Error: file not found: {input_path}")
        sys.exit(1)

    tracks = extract_subtitle_tracks(str(input_path))
    if not tracks:
        print(f"No subtitle tracks found in {input_path}")
        sys.exit(1)

    print(f"Subtitle tracks in {input_path.name}:")
    for t in tracks:
        print(f"  Track #{t['track_number']}: {t['codec_id']} [{t['language']}] – {t['name']}")

    if len(sys.argv) >= 3:
        try:
            track_number = int(sys.argv[2])
        except ValueError:
            print(f"Error: track number must be an integer, got {sys.argv[2]!r}")
            sys.exit(1)
    else:
        track_number = tracks[0]["track_number"]

    valid_numbers = {t["track_number"] for t in tracks}
    if track_number not in valid_numbers:
        print(f"Error: track #{track_number} not found. Available: {sorted(valid_numbers)}")
        sys.exit(1)

    print(f"\nExtracting track #{track_number} -> {output_path.name}")

    srt_text = extract_subtitles_as_srt(str(input_path), track_number)
    output_path.write_text(srt_text, encoding="utf-8")

    print("Done.")


if __name__ == "__main__":
    raise SystemExit(main())
