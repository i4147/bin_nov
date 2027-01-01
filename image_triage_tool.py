#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a four-subcommand image triage CLI for Termux that classifies images by dark-pixel ratio, counts and collects faceless images with Haar cascades, draws face boxes on a video, and sorts images as safe/sexy/porn with NudeNet or nude — report-only by default.

## Goal
Batch-triage photos and videos from the command line: `image_triage_tool.py {brightness,faces,box-faces,nsfw} [options]`. Each subcommand prints a per-file verdict plus a summary line to stderr, and can optionally copy or move files into label directories. Missing heavy dependencies abort with "Missing optional dependency: pip install <hint>". `main(argv: Sequence[str] | None = None) -> int` dispatches to the subcommand handler and returns its int status; entry `raise SystemExit(main())`.

## Interface
Constants: IMAGE_SUFFIXES = frozenset({".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tiff"}) (case-insensitive match on suffix); CASCADE_NAMES = an ordered tuple of Haar XML file names: haarcascade_frontalface_default.xml, haarcascade_frontalface_alt.xml, haarcascade_frontalface_alt2.xml, haarcascade_frontalface_alt_tree.xml, frontalface_default.xml, frontalface_alt.xml; SEXY_LABELS = frozenset({FEMALE_BREAST_COVERED, BUTTOCKS_COVERED, BELLY, ARMPITS}); PORN_LABELS = frozenset({FEMALE_GENITALIA_EXPOSED, FEMALE_BREAST_EXPOSED, MALE_GENITALIA_EXPOSED, ANUS_EXPOSED, BUTTOCKS_EXPOSED}). `_RGLIB_SKIP_DIRS` is the standard heavy-dir skip set (.git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle).

Functions:
- `rglob(root, pattern="*", skip_dirs=None)` — os.scandir-based recursive fnmatch walker; skips symlinks (never followed) and skip_dirs (default the constant); unscannable dirs ignored; slashed patterns delegate to pathlib rglob.
- `need(module_hint: str) -> SystemExit` — returns (for raising) SystemExit with the message "Missing optional dependency: pip install <module_hint>".
- `find_images(root: Path, recursive: bool = True) -> list[Path]` — a file root returns [root]; a directory root uses rglob when recursive else iterdir; returns a sorted list of files whose lowercase suffix is in IMAGE_SUFFIXES.
- `analyze_brightness(path: Path, dark_threshold: int, ratio_threshold: float) -> tuple[str, float]` — opens the image with Pillow, converts to RGB, counts pixels whose luma (0.299 red + 0.587 green + 0.114 blue) is below dark_threshold; ratio = dark count / max(pixel count, 1); ratio above ratio_threshold yields "Mostly Dark", ratio below 1 - ratio_threshold yields "Mostly Bright", otherwise "Mixed"; returns (label, ratio).
- `load_cascade(extra_dir: Path | None) -> Any` — searches extra_dir first, then OpenCV's bundled haarcascades directory (cv2.data.haarcascades), then ~/.local/share/opencv4/haarcascades; in each directory tries CASCADE_NAMES in order and returns the first cascade whose CascadeClassifier is non-empty; if none found raises SystemExit "No Haar cascade XML found (try --cascade-dir).".
- `count_faces(path: Path, cascade: Any, max_dimension: int) -> int | None` — cv2.imread (None -> None, unreadable); downscales preserving aspect so the larger side is at most max_dimension; converts to grayscale; detectMultiScale with scaleFactor 1.1, minNeighbors 5, minSize 30x30; returns the detection count.
- `check_with_nude(path: Path, resize: bool) -> bool` — nude.Nude(path); when resize and the image's larger side exceeds 800 pixels, detector.resize(maxheight=800, maxwidth=800) before parse(); returns bool(detector.result).
- `nudenet_detector() -> Any` — constructs NudeDetector() once and caches it on a function attribute so later calls reuse it.
- `classify_nudenet(path: Path, threshold: float) -> str` — detector.detect(path) returns a list of dicts with "class" and "score"; collect classes whose score is at least the threshold; intersection with PORN_LABELS returns "porn", with SEXY_LABELS returns "sexy", otherwise "safe".
- `build_parser() -> argparse.ArgumentParser` and `main` — parser description "Image brightness/face/NSFW triage.", required subparsers with dest "command", handlers set via set_defaults.

CLI contract:
- brightness: target (Path, image or directory); `-d/--dark-threshold` int default 50 (luma below = dark); `-R/--ratio-threshold` float default 0.6; `-s/--sort-dir` Path default None (also copy into label subdirs here).
- faces: target (Path); `-m/--move-to` Path default None (collect no-face images here); `-M/--move` store_true (move instead of copy, with --move-to); `-c/--cascade-dir` Path default None; `-a/--max-dimension` int default 640.
- box-faces: input (Path), output (Path, nargs "?" default "out.mp4"); `-f/--fourcc` default "MJPG"; `-C/--cascade-dir` Path default None.
- nsfw: target (Path); `-D/--detector` choices nudenet|nude default nudenet; `-t/--threshold` float default 0.5 (NudeNet score cutoff); `-r/--resize` store_true (nude: shrink over 800 px first); `-o/--move` store_true (move flagged files into label dirs); `-O/--out-dir` Path default current working directory.

## Behavior and Invariants
- brightness: "No images found." and exit 0 on empty input. Per image print "<name>: <label> (dark pixel ratio: <ratio times 100, one decimal>%)". With --sort-dir, create <sort-dir>/<label lowercased with spaces as hyphens> (mostly-dark, mostly-bright, mixed) and copy2 the file there.
- faces: load the cascade once. Print "<path>: unreadable" for images cv2 cannot read, else "<path>: <N> face(s)". Zero-face images increment the no-face tally and, with --move-to, are copied (or moved with --move) into that directory after mkdir parents. Ends with "# <noface>/<total> image(s) without faces" on stderr. Always returns 0.
- box-faces: missing input file or unopenable capture prints an error to stderr and returns 1. Output parent directory is created; fps falls back to 25.0 when the capture reports 0. Every frame is face-detected (same detectMultiScale parameters), each face gets a 2-pixel-thickness rectangle drawn, and the frame is written to the output; finishes with "Processed <n> frame(s), <m> face box(es) -> <output>" and returns 0.
- nsfw: per image print "<name>: <label>" (nude detector labels are "nude"/"safe"; nudenet labels are "safe"/"sexy"/"porn"); tally counts; with --move and label not "safe", move the file into <out-dir>/<label> (mkdir parents). Summary "# <counts dict>" on stderr. Always returns 0.
- Sorting/copying operations never modify the source unless an explicit move flag is given; report-only is the default for every subcommand.

## Constraints
- Stdlib: argparse, collections.abc (Iterable, Sequence), fnmatch (fnmatchcase), os, pathlib, shutil, sys, typing (Any, cast).
- Third-party, imported lazily inside the functions that need them, as pinned deps: Pillow (PIL.Image.open/convert("RGB")/getdata); opencv-python (cv2.imread, cv2.resize, cv2.cvtColor with COLOR_BGR2GRAY, CascadeClassifier with .empty(), detectMultiScale, VideoCapture with CAP_PROP_FRAME_WIDTH/HEIGHT/FPS, VideoWriter with VideoWriter_fourcc, cv2.rectangle, cv2.data.haarcascades); nudenet (NudeDetector().detect returning class/score dicts); nude (nude.Nude(path) with .resize/.parse/.result). Each is required only for its subcommand.
- Style: shebang `#!/data/data/com.termux/files/usr/bin/env python`; `from __future__ import annotations`; module docstring documenting the merged legacy scripts, per-subcommand dependencies and examples.

## Known Issues
- The original guarded each optional import with a try/except ImportError around a bare pass, which can never fire, so missing dependencies surfaced as raw ImportErrors instead of the friendly message. The intended behavior, specified here, is that a failed import of Pillow, cv2, nude or nudenet raises the need() SystemExit with the matching pip install hint.
"""

from __future__ import annotations
import argparse
from collections.abc import Iterable, Sequence
from fnmatch import fnmatchcase
import os
from pathlib import Path
import shutil
import sys
from typing import TYPE_CHECKING, Any, cast


_RGLIB_SKIP_DIRS = {
    ".git",
    ".hg",
    ".svn",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".tox",
    ".nox",
    ".venv",
    "venv",
    "env",
    ".env",
    "node_modules",
    "site-packages",
    "dist",
    "build",
    "target",
    ".idea",
    ".vscode",
    ".cache",
    "__pypackages__",
    ".gradle",
}


def rglob(root, pattern="*", skip_dirs=None):
    """Path.rglob replacement built on os.scandir.

    Recursively matches `pattern` (fnmatch syntax) below `root`, skipping
    symlinked files and directories and common heavy directories (.git,
    __pycache__, node_modules, venvs, caches, ...). Never follows symlinks.
    """
    if skip_dirs is None:
        skip_dirs = _RGLIB_SKIP_DIRS
    root = Path(root)
    if "/" in pattern:
        # slashed patterns: delegate to pathlib (rare; equivalent semantics)
        return root.rglob(pattern)
    out = []

    def _walk(base):
        try:
            with os.scandir(base) as it:
                entries = list(it)
        except OSError:
            return
        for entry in entries:
            if entry.is_symlink():
                continue
            if entry.is_dir(follow_symlinks=False) and entry.name not in skip_dirs:
                _walk(entry.path)
            if fnmatchcase(entry.name, pattern):
                out.append(Path(entry.path))

    _walk(str(root))
    return out


IMAGE_SUFFIXES: frozenset[str] = frozenset({".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tiff"})
CASCADE_NAMES: tuple[str, ...] = (
    "haarcascade_frontalface_default.xml",
    "haarcascade_frontalface_alt.xml",
    "haarcascade_frontalface_alt2.xml",
    "haarcascade_frontalface_alt_tree.xml",
    "frontalface_default.xml",
    "frontalface_alt.xml",
)
SEXY_LABELS: frozenset[str] = frozenset({"FEMALE_BREAST_COVERED", "BUTTOCKS_COVERED", "BELLY", "ARMPITS"})
PORN_LABELS: frozenset[str] = frozenset({
    "FEMALE_GENITALIA_EXPOSED",
    "FEMALE_BREAST_EXPOSED",
    "MALE_GENITALIA_EXPOSED",
    "ANUS_EXPOSED",
    "BUTTOCKS_EXPOSED",
})


def need(module_hint: str) -> SystemExit:
    """Exit message for a missing optional dependency."""
    return SystemExit(f"Missing optional dependency: pip install {module_hint}")


def find_images(root: Path, recursive: bool = True) -> list[Path]:
    """Collect image files from a file or directory argument."""
    if root.is_file():
        return [root]
    candidates = rglob(root, "*") if recursive else root.iterdir()
    return sorted(p for p in candidates if p.is_file() and p.suffix.lower() in IMAGE_SUFFIXES)


# -------------------------------------------------------------- brightness
def analyze_brightness(path: Path, dark_threshold: int, ratio_threshold: float) -> tuple[str, float]:
    """Return (Mostly Dark|Mostly Bright|Mixed, dark-ratio 0..1)."""

    from PIL import Image

    try:
        pass
    except ImportError:
        msg = "Pillow"
        raise need(msg) from None
    with Image.open(path) as img:
        rgb = img.convert("RGB")
        pixels = list(cast("Iterable[tuple[int, int, int]]", rgb.getdata()))
    dark: int = sum(1 for r, g, b in pixels if 0.299 * r + 0.587 * g + 0.114 * b < dark_threshold)
    ratio: float = dark / max(len(pixels), 1)
    if ratio > ratio_threshold:
        return "Mostly Dark", ratio
    if ratio < 1 - ratio_threshold:
        return "Mostly Bright", ratio
    return "Mixed", ratio


def cmd_brightness(args: argparse.Namespace) -> int:
    """Classify each image by its dark-pixel ratio."""

    images: list[Path] = find_images(args.target)
    if not images:
        print("No images found.")
        return 0
    for path in images:
        label, ratio = analyze_brightness(path, args.dark_threshold, args.ratio_threshold)
        print(f"{path.name}: {label} (dark pixel ratio: {ratio * 100:.1f}%)")
        if args.sort_dir is not None:
            dest_dir: Path = args.sort_dir / label.lower().replace(" ", "-")
            dest_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, dest_dir / path.name)
    return 0


# ------------------------------------------------------------------- faces
def load_cascade(extra_dir: Path | None) -> Any:
    """Load the best available Haar frontal-face cascade."""

    import cv2

    try:
        pass
    except ImportError:
        msg = "opencv-python"
        raise need(msg) from None
    search_dirs: list[Path] = []
    if extra_dir is not None:
        search_dirs.append(extra_dir)
    search_dirs.append(Path(str(cv2.data.haarcascades)))
    search_dirs.append(Path.home() / ".local" / "share" / "opencv4" / "haarcascades")
    for directory in search_dirs:
        for name in CASCADE_NAMES:
            candidate: Path = directory / name
            if candidate.is_file():
                cascade = cv2.CascadeClassifier(str(candidate))
                if not cascade.empty():
                    return cascade
    msg = "No Haar cascade XML found (try --cascade-dir)."
    raise SystemExit(msg)


def count_faces(path: Path, cascade: Any, max_dimension: int) -> int | None:
    """Number of faces in an image (None = unreadable)."""

    import cv2

    image = cv2.imread(str(path))
    if image is None:
        return None
    height, width = image.shape[:2]
    scale: float = min(1.0, max_dimension / max(width, height)) if max(width, height) else 1.0
    if scale < 1.0:
        image = cv2.resize(image, (int(width * scale), int(height * scale)))
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    faces = cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(30, 30))
    return len(faces)


def cmd_faces(args: argparse.Namespace) -> int:
    """Report face counts; optionally copy faceless images aside."""

    cascade: Any = load_cascade(args.cascade_dir)
    images: list[Path] = find_images(args.target)
    noface: int = 0
    for path in images:
        count: int | None = count_faces(path, cascade, args.max_dimension)
        if count is None:
            print(f"{path}: unreadable")
            continue
        print(f"{path}: {count} face(s)")
        if count == 0:
            noface += 1
            if args.move_to is not None:
                args.move_to.mkdir(parents=True, exist_ok=True)
                if args.move:
                    shutil.move(str(path), str(args.move_to / path.name))
                else:
                    shutil.copy2(path, args.move_to / path.name)
    print(f"# {noface}/{len(images)} image(s) without faces", file=sys.stderr)
    return 0


def cmd_box_faces(args: argparse.Namespace) -> int:
    """Draw rectangles around faces in every frame of a video."""

    import cv2

    try:
        pass
    except ImportError:
        msg = "opencv-python"
        raise need(msg) from None
    if not args.input.is_file():
        print(f"Error: input not found: {args.input}", file=sys.stderr)
        return 1
    cascade: Any = load_cascade(args.cascade_dir)
    capture = cv2.VideoCapture(str(args.input))
    if not capture.isOpened():
        print(f"Error: cannot open {args.input}", file=sys.stderr)
        return 1
    width: int = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH))
    height: int = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps: float = float(capture.get(cv2.CAP_PROP_FPS)) or 25.0
    args.output.parent.mkdir(parents=True, exist_ok=True)
    writer = cv2.VideoWriter(str(args.output), cv2.VideoWriter_fourcc(*args.fourcc), fps, (width, height))
    frames: int = 0
    total_faces: int = 0
    while True:
        ok, frame = capture.read()
        if not ok:
            break
        frames += 1
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        faces = cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(30, 30))
        for x, y, w, h in faces:
            total_faces += 1
            cv2.rectangle(frame, (int(x), int(y)), (int(x + w), int(y + h)), (255, 0, 0), 2)
        writer.write(frame)
    capture.release()
    writer.release()
    print(f"Processed {frames} frame(s), {total_faces} face box(es) -> {args.output}")
    return 0


# -------------------------------------------------------------------- nsfw
def check_with_nude(path: Path, resize: bool) -> bool:
    """True when the ``nude`` library flags an image."""
    import cv2
    import nude as nude_lib

    try:
        pass
    except ImportError:
        msg = "nude"
        raise need(msg) from None
    detector = nude_lib.Nude(str(path))
    if resize:
        try:
            image = cv2.imread(str(path))
            if image is not None and max(image.shape[:2]) > 800:
                detector.resize(maxheight=800, maxwidth=800)
        except ImportError:
            pass
    detector.parse()
    return bool(detector.result)


def nudenet_detector() -> Any:
    """Construct a NudeNet detector (cached as a function attribute)."""
    from nudenet import NudeDetector

    cached: Any = getattr(nudenet_detector, "_cached", None)
    if cached is not None:
        return cached
    try:
        pass
    except ImportError:
        msg = "nudenet"
        raise need(msg) from None
    detector: Any = NudeDetector()
    nudenet_detector._cached = detector  # ty: ignore[missing-attribute]
    return detector


def classify_nudenet(path: Path, threshold: float) -> str:
    """Return safe|sexy|porn for an image using NudeNet."""
    detector: Any = nudenet_detector()
    detections: list[Any] = list(detector.detect(str(path)))
    labels: set[str] = {str(item.get("class", "")) for item in detections if float(item.get("score", 0)) >= threshold}
    if labels & PORN_LABELS:
        return "porn"
    if labels & SEXY_LABELS:
        return "sexy"
    return "safe"


def cmd_nsfw(args: argparse.Namespace) -> int:
    """Classify images as safe/sexy/porn (nudenet) or nude/not (nude)."""

    images: list[Path] = find_images(args.target)
    out_root: Path = args.out_dir
    counts: dict[str, int] = {}
    for path in images:
        if args.detector == "nude":
            label: str = "nude" if check_with_nude(path, args.resize) else "safe"
        else:
            label = classify_nudenet(path, args.threshold)
        counts[label] = counts.get(label, 0) + 1
        print(f"{path.name}: {label}")
        if args.move and label != "safe":
            dest_dir: Path = out_root / label
            dest_dir.mkdir(parents=True, exist_ok=True)
            shutil.move(str(path), str(dest_dir / path.name))
    print(f"# {counts}", file=sys.stderr)
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Create the command-line parser."""

    parser = argparse.ArgumentParser(description="Image brightness/face/NSFW triage.")
    sub = parser.add_subparsers(dest="command", required=True)
    br = sub.add_parser("brightness", help="Mostly-dark vs mostly-bright")
    br.add_argument("target", type=Path, help="Image file or directory")
    br.add_argument("-d", "--dark-threshold", type=int, default=50, help="Luma below = dark (default: 50)")
    br.add_argument("-R", "--ratio-threshold", type=float, default=0.6, help="Dark ratio cutoff (default: 0.6)")
    br.add_argument("-s", "--sort-dir", type=Path, default=None, help="Also copy into label subdirs here")
    br.set_defaults(handler=cmd_brightness)
    fa = sub.add_parser("faces", help="Count faces; collect the faceless ones")
    fa.add_argument("target", type=Path)
    fa.add_argument("-m", "--move-to", type=Path, default=None, help="Copy no-face images here")
    fa.add_argument("-M", "--move", action="store_true", help="Move instead of copy (with --move-to)")
    fa.add_argument("-c", "--cascade-dir", type=Path, default=None)
    fa.add_argument("-a", "--max-dimension", type=int, default=640, help="Downscale cap (default: 640)")
    fa.set_defaults(handler=cmd_faces)
    bx = sub.add_parser("box-faces", help="Draw face boxes on a video")
    bx.add_argument("input", type=Path)
    bx.add_argument("output", nargs="?", type=Path, default=Path("out.mp4"))
    bx.add_argument("-f", "--fourcc", default="MJPG")
    bx.add_argument("-C", "--cascade-dir", type=Path, default=None)
    bx.set_defaults(handler=cmd_box_faces)
    ns = sub.add_parser("nsfw", help="NSFW classification/sorting")
    ns.add_argument("target", type=Path)
    ns.add_argument("-D", "--detector", choices=("nudenet", "nude"), default="nudenet")
    ns.add_argument("-t", "--threshold", type=float, default=0.5, help="NudeNet score cutoff")
    ns.add_argument("-r", "--resize", action="store_true", help="nude: shrink >800px first")
    ns.add_argument("-o", "--move", action="store_true", help="Move flagged files into label dirs")
    ns.add_argument("-O", "--out-dir", type=Path, default=Path.cwd())
    ns.set_defaults(handler=cmd_nsfw)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point."""

    args: argparse.Namespace = build_parser().parse_args(argv)
    return int(args.handler(args))


if __name__ == "__main__":
    raise SystemExit(main())
