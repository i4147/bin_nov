#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement subtitle_cli.py, a CLI that downloads the best subtitles for a video file with subliminal and saves them next to it.

## CLI contract
argparse with description "A lightweight CLI tool to download English subtitles for movies or videos." and exactly these arguments:
- path (positional): help "Path to the video file (e.g., movie.mp4)".
- -l / --language: string, default "eng", help "Language code for the subtitle (default: 'en' for English)".
- -v / --verbose: action store_true, help "Enable verbose logging to see provider search details".

## Behavior and invariants
Print "Scanning video file: PATH...", then scan_video(path); on failure print "Error scanning video file: MESSAGE" to stderr and exit 1. Build a babelfish Language from the language argument and print "Searching for 'LANGUAGE NAME' subtitles...", then download_best_subtitles({video}, {language}). When the subtitle list for the video is non-empty, save_subtitles(video, subtitles) and print "Success! Downloaded N subtitle file(s) for 'PATH'."; otherwise print "No matching subtitles found across providers." to stderr and exit 0. All third-party imports happen inside main.

## Constraints
Shebang "#!/data/data/com.termux/files/usr/bin/env python"; from __future__ import annotations; stdlib argparse, sys; third-party subliminal (scan_video, download_best_subtitles, save_subtitles) and babelfish (Language).

## Known Issues
The -v/--verbose flag is parsed but both branches of the check are empty (dead flag). The fixed behavior enables verbose provider logging when it is set (for example raising the logging level) and keeps quiet output otherwise.
"""

from __future__ import annotations
import argparse
import sys


def main() -> None:

    from babelfish import Language
    from subliminal import download_best_subtitles, save_subtitles, scan_video

    parser = argparse.ArgumentParser(
        description="A lightweight CLI tool to download English subtitles for movies or videos."
    )
    parser.add_argument("path", help="Path to the video file (e.g., movie.mp4)")
    parser.add_argument(
        "-l", "--language", default="eng", help="Language code for the subtitle (default: 'en' for English)"
    )
    parser.add_argument(
        "-v", "--verbose", action="store_true", help="Enable verbose logging to see provider search details"
    )

    args = parser.parse_args()

    if args.verbose:
        pass
    else:
        pass

    print(f"Scanning video file: {args.path}...")
    try:
        video = scan_video(args.path)
    except Exception as e:
        print(f"Error scanning video file: {e}", file=sys.stderr)
        sys.exit(1)

    target_language = Language(args.language)
    print(f"Searching for '{target_language.name}' subtitles...")

    subtitles = download_best_subtitles({video}, {target_language})

    if subtitles[video]:
        save_subtitles(video, subtitles[video])
        print(f"Success! Downloaded {len(subtitles[video])} subtitle file(s) for '{args.path}'.")
    else:
        print("No matching subtitles found across providers.", file=sys.stderr)


if __name__ == "__main__":
    raise SystemExit(main())
