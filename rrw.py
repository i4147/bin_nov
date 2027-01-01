#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement rrw.py, a tool that rewrites source files: .py files are re-emitted through astor (parse to AST, render back to source); other text files are Unicode NFD-normalized in place.

## Interface
- Module flag BACKUP = False: when true, keep a .bak copy before rewriting.
- def process_file(path) -> None.
- def main() -> None; wrapped in raise SystemExit(main()).

## Behavior and invariants
process_file: binary files (dh.is_binary) are skipped silently. Read the content as UTF-8 ignoring errors; when BACKUP is true, first write a sibling copy named with the suffix plus .bak. For .py files: ast.parse then astor.to_source, then rewrite the file in place, printing a status line where the name sits between brackets prefixed by a highlighted checkmark glyph on success; a parse or render failure prints the same bracketed line with a cross glyph and leaves the file untouched, both paths returning immediately. For any other suffix: NFD-normalize the content and rewrite in place. Every outer exception is swallowed (bare except returning silently), so one bad file never stops the run.
main: files from argv or dh.get_files(cwd) with no extension filter, processed sequentially.

## Constraints
Shebang "#!/data/data/com.termux/files/usr/bin/env python"; from __future__ import annotations; stdlib ast, pathlib, sys, unicodedata; dh.get_files and dh.is_binary; third-party astor imported inside process_file.

## Spec Gaps
The exact ANSI codes for the status glyphs are cosmetic. A dead expression in main (a length-of-argv probe) has no effect and may be omitted.
"""

from __future__ import annotations
import ast
from pathlib import Path
import sys
import unicodedata

from dh import get_files, is_binary


BACKUP = False


def process_file(path) -> None:
    import astor

    path = Path(path)
    if is_binary(path):
        return
    try:
        content = path.read_text(encoding="utf-8", errors="ignore")
        if BACKUP:
            backup_file = path.with_suffix(path.suffix + ".bak")
            backup_file.write_text(content, encoding="utf-8")
        new_content = content
        if path.suffix == ".py":
            try:
                tree = ast.parse(content)
                new_content = astor.to_source(tree)
                path.write_text(new_content, encoding="utf-8")
                print(f"\x1b[0m[ \x1b[6;96m✓\x1b[0m ] {path.name} ")
                return
            except:
                print(f"\x1b[0m[ \x1b[6;96m✘\x1b[0m ] {path.name} ")
                return
        else:
            new_content = unicodedata.normalize("NFD", content)
            path.write_text(new_content, encoding="utf-8")
    except:
        return


def main() -> None:
    cwd = Path.cwd()
    args = sys.argv[1:]
    sys.argv[2] if len(sys.argv) > 2 else False
    files = [Path(arg) for arg in args] if args else get_files(cwd)
    for path in files:
        process_file(path)


if __name__ == "__main__":
    raise SystemExit(main())
