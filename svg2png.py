#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Convert an SVG file to PNG with CairoSVG, writing the PNG next to the source, optionally deleting the SVG.

## Goal
CLI: python svg2png.py FILE.svg [-r]. Renders the SVG to a .png sibling (suffix replaced) and prints the output path. With -r the original SVG is removed after a successful conversion. Must work as a script and remain importable without side effects (importing must not require cairosvg or do any work).

## Interface
- main() -> int: performs the conversion, returns 0 on success.
No argparse. argv[1] is the SVG path and is required (a missing argument raises IndexError). The string "-r" anywhere in argv[2:] enables deletion of the source.
Entry: the main guard runs raise SystemExit(main()), so the exit status is main's return value (0).

## Behavior
- png = svg.with_suffix(".png"): any existing suffix is replaced, so input path suffix does not have to be .svg.
- cairosvg is imported inside main (lazy import) and the render is cairosvg.svg2png(url=str(svg), write_to=str(png)); dimensions come from the SVG itself.
- On success print "Saved: {png}".
- If -r was given: svg.unlink() then print "Removed: {svg}". Deletion happens only after the render succeeded.
- Missing input file or malformed SVG: the underlying OSError/cairosvg exception propagates as a traceback; no cleanup is attempted.

## Constraints
- stdlib: pathlib, sys. Third-party: cairosvg (svg2png(url=..., write_to=...)), imported only inside main.
- shebang "#!/data/data/com.termux/files/usr/bin/env python"; "from __future__ import annotations".
"""

from __future__ import annotations
from pathlib import Path
import sys


def main() -> int:

    import cairosvg

    svg = Path(sys.argv[1])
    png = svg.with_suffix(".png")
    cairosvg.svg2png(url=str(svg), write_to=str(png))
    print(f"Saved: {png}")
    if "-r" in sys.argv[2:]:
        svg.unlink()
        print(f"Removed: {svg}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
