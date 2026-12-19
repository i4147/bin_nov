#!/data/data/com.termux/files/usr/bin/env python
"""Download the best English subtitles for an MKV video using subliminal."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

import babelfish
from subliminal import download_best_subtitles, save_subtitles
from subliminal.providers import ProviderError
from subliminal.video import scan_video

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

log = logging.getLogger("get_subtitle")


def download_subtitle(video_path: Path, output_dir: Path | None = None) -> bool:
    """Find and save English subtitles for one video. Return True on success."""
    video_path = video_path.expanduser().resolve()
    if not video_path.is_file():
        log.error("File not found: %s", video_path)
        return False
    if video_path.suffix.lower() != ".mkv":
        log.warning("File is not an MKV: %s", video_path)

    out_dir = video_path.parent if output_dir is None else output_dir.expanduser().resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    log.info("Scanning video: %s", video_path)
    try:
        video = scan_video(str(video_path))
    except Exception as exc:
        log.error("Error scanning video: %s", exc)
        return False

    log.info("Found %s (%d bytes, %.2f s)", video.name, video.size, video.duration or 0)
    log.info("Searching for English subtitles...")

    try:
        results = download_best_subtitles([video], {LANGUAGE}, providers=PROVIDERS)
    except ProviderError as exc:
        log.error("Provider error: %s", exc)
        return False
    except Exception as exc:
        log.error("Error downloading subtitles: %s", exc)
        return False

    subtitles = results.get(video) or []
    if not subtitles:
        log.warning("No English subtitles found for %s", video_path.name)
        return False

    try:
        save_subtitles(video, subtitles, single=False, directory=str(out_dir))
    except OSError as exc:
        log.error("Error saving subtitles: %s", exc)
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
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s"
    )
    ok = download_subtitle(args.video, args.output_dir)
    print("✓ Subtitles downloaded successfully!" if ok else "✗ Failed to download subtitles.")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
