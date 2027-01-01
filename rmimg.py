#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Strip img tags and background-image styles from HTML-like files, reporting space saved.

## Goal
Remove every img element and any background-image declarations from inline style attributes of HTML-like documents, rewriting files in place. Processes 8 spawn-context worker processes with a bounded window of at most 16 pending tasks (apply_async plus a deque that pops one result whenever it exceeds 16, then drains the rest). Finally reports the directory size difference.

## Interface
dh helpers used: gsz(path) byte size of a file or directory; fsz(n) human-readable size string; get_files(root, ext=[...]) matching file paths; cprint(text, color=...) colored print.
- process_file(path: Path) -> None: read utf-8, parse with BeautifulSoup html.parser, decompose all img tags; for each tag with a style attribute rebuild it as the semicolon-joined segments not containing background-image, stripped; delete the attribute entirely when nothing remains; write back utf-8. Then prints the file name with no newline and appends a status: unchanged file prints NO CHANGE in yellow, shrinkage prints " + {fsz(diff)}", growth prints " - {fsz(diff)}" where diff is size before minus after. All exceptions are swallowed silently.
- main() -> None. Entry: raise SystemExit(main()), exit code 0.

## Behavior & Invariants
- Inputs: argv paths if given, else get_files(cwd, ext=[".html", ".htm", ".md", ".rst", ".txt"]).
- Overall report: "space saved : {fsz(before - after)}" over the whole tree.
- No file ever raises; failures just leave the file untouched.

## Constraints
Stdlib: __future__ annotations, collections.deque, pathlib, sys, multiprocessing (get_context spawn, Pool). Third-party: bs4 (BeautifulSoup, html.parser), dh (as above; bs4 and dh imported inside the functions using them). Termux shebang.
"""

from __future__ import annotations
from collections import deque
from pathlib import Path
import sys

from dh import cprint, fsz, get_files, gsz


def process_file(path: Path) -> None:
    from bs4 import BeautifulSoup

    before = gsz(path)
    Path(path)
    try:
        html = path.read_text(encoding="utf-8")
        soup = BeautifulSoup(html, "html.parser")
        for img in soup.find_all("img"):
            img.decompose()
        for tag in soup.find_all(style=True):
            style = tag["style"]
            new_style = "; ".join(s for s in style.split(";") if "background-image" not in s).strip()
            if new_style:
                tag["style"] = new_style
            else:
                del tag["style"]
        clean_html = str(soup)
        path.write_text(clean_html, encoding="utf-8")
        after = gsz(path)
        print(f"{path.name}", end=" ")
        diffsize = before - after
        if diffsize == 0:
            cprint("NO CHANGE", color="yellow")
        elif diffsize > 0:
            cprint(f" + {fsz(diffsize)}")
        elif diffsize < 0:
            cprint(f" - {fsz(diffsize)}")
    except:
        pass


def main() -> None:
    from multiprocessing import get_context

    cwd = Path.cwd()
    before = gsz(cwd)
    args = sys.argv[1:]
    if args:
        files = [Path(f) for f in args]
    else:
        files = get_files(cwd, ext=[".html", ".htm", ".md", ".rst", ".txt"])
    with get_context("spawn").Pool(8) as p:
        pending = deque()
        for f in files:
            pending.append(p.apply_async(process_file, (f,)))
            if len(pending) > 16:
                pending.popleft().get()
        while pending:
            pending.popleft().get()
    diff_size = before - gsz(cwd)
    print(f"space saved : {fsz(diff_size)}")


if __name__ == "__main__":
    raise SystemExit(main())
