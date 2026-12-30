#!/data/data/com.termux/files/usr/bin/env python
"""
Download the best English subtitles for an MKV video using subliminal.

"""

from __future__ import annotations
import argparse
from pathlib import Path
import sys

import babelfish


PROVIDERS = ["opensubtitles", "podnapisi", "addic7ed", "tvsubtitles"]
LANGUAGE = babelfish.Language("eng")

EPILOG = """examples:
  %(prog)s movie.mkv
  %(prog)s ~/Videos/movie.mkv ~/Subtitles
  %(prog)s -v movie.mkv ./subs

exit status:
  0  subtitles downloaded
  1  scan, search, or download failed
  2  invalid arguments
"""


def download_subtitle(video_path: Path, output_dir: Path | None = None) -> bool:
    """Find and save English subtitles for one video. Return True on success."""
    from loguru import logger
    from subliminal import download_best_subtitles, save_subtitles
    from subliminal.providers import ProviderError
    from subliminal.video import scan_video

    video_path = video_path.expanduser().resolve()
    if not video_path.is_file():
        logger.error("File not found: {}", video_path)
        return False
    if video_path.suffix.lower() != ".mkv":
        logger.warning("File is not an MKV: {}", video_path)

    out_dir = video_path.parent if output_dir is None else output_dir.expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    logger.info("Scanning video: {}", video_path)
    try:
        video = scan_video(str(video_path))
    except Exception as exc:
        logger.error("Error scanning video: {}", exc)
        return False

    logger.info("Found {} ({} bytes, {} s)", video.name, video.size, video.duration or 0)
    logger.info("Searching for English subtitles...")

    try:
        results = download_best_subtitles([video], {LANGUAGE}, providers=PROVIDERS)
    except ProviderError as exc:
        logger.error("Provider error: {}", exc)
        return False
    except Exception as exc:
        logger.error("Error downloading subtitles: {}", exc)
        return False

    subtitles = results.get(video) or []
    if not subtitles:
        logger.warning("No English subtitles found for {}", video_path.name)
        return False

    try:
        save_subtitles(video, subtitles, single=False, directory=str(out_dir))
    except OSError as exc:
        logger.error("Error saving subtitles: {}", exc)
        return False

    print(f"Subtitles saved to: {out_dir / f'{video_path.stem}.en.srt'}")
    return True


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Download the best English subtitles for an MKV video.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("video", type=Path, help="path to the .mkv file")
    parser.add_argument(
        "output_dir",
        type=Path,
        nargs="?",
        default=None,
        help="directory for the .srt file (default: same folder as the video)",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="enable debug logging")
    return parser


def main(argv: list[str] | None = None) -> int:
    from loguru import logger

    args = build_parser().parse_args(argv)
    logger.remove()
    logger.add(
        sys.stderr,
        level="DEBUG" if args.verbose else "INFO",
        format="{time:YYYY-MM-DD HH:mm:ss,SSS} - {level} - {message}",
    )
    ok = download_subtitle(args.video, args.output_dir)
    print("✓ Subtitles downloaded successfully!" if ok else "✗ Failed to download subtitles.")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
