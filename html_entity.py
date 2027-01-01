#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement html_entity.py, a Termux CLI utility that replaces known HTML entities with their literal characters in text files, editing files in place.

## Interface
Module requires: shebang `#!/data/data/com.termux/files/usr/bin/env python`, `from __future__ import annotations`, stdlib pathlib/re/sys, plus `from dh import get_nobinary`. dh is a device-side helper lib; here use `get_nobinary(root)` which returns a list of non-binary file paths under root as Path objects.

Module-level constants:
- `HTML_ENTITIES: dict[str, str]` mapping 24 entities to replacements: lt/gt/amp/quot/apos, nbsp to space, copy to (c) glyph, reg, euro, pound, yen, dollar, cent, sect, dagger, Dagger, hellip, mdash, ndash, lsquo, rsquo, ldquo, rdquo (each to its Unicode char; ampersand last-safe since alternatives are literal-token replaced).
- `ENTITY_PATTERN` = compiled regex alternation of all escaped keys of HTML_ENTITIES.

Functions:
- `replace_entities(text: str) -> str` — substitute every occurrence of any entity key in text with its mapped character.
- `process_file(path: Path) -> tuple[Path, bool, str]` — read file as UTF-8, apply replace_entities, rewrite file only if content changed; return (path, changed, empty string), or (path, False, str(exception)) on any error; never raises.
- `main() -> None`.

## Behavior
main imports multiprocessing locally, resolves cwd, takes file paths from sys.argv[1:], else defaults to get_nobinary(cwd). Processes files with a multiprocessing Pool of 8 via pool.map(process_file, files). Partitions results into changed and errored lists, then prints a summary banner (40 equals signs, SUMMARY, 40 dashes), a checkmark line counting modified files with resolved cwd-relative paths (or a checkmark line saying no files were modified), then any errors as cross-marked cwd-relative path plus message, then counts of Modified and Errors. Entry point: under main guard, `raise SystemExit(main())`.
"""

from __future__ import annotations
from pathlib import Path
import re
import sys

from dh import get_nobinary


HTML_ENTITIES = {
    "&lt;": "<",
    "&gt;": ">",
    "&amp;": "&",
    "&quot;": '"',
    "&apos;": "'",
    "&nbsp;": " ",
    "&copy;": "©",
    "&reg;": "®",
    "&euro;": "€",
    "&pound;": "£",
    "&yen;": "¥",
    "&dollar;": "$",
    "&cent;": "¢",
    "&sect;": "§",
    "&dagger;": "†",
    "&Dagger;": "‡",
    "&hellip;": "…",
    "&mdash;": "—",
    "&ndash;": "–",
    "&lsquo;": "'",
    "&rsquo;": "'",
    "&ldquo;": '"',
    "&rdquo;": '"',
}
ENTITY_PATTERN = re.compile("|".join(re.escape(k) for k in HTML_ENTITIES))


def replace_entities(text: str) -> str:
    def replacer(match) -> str:
        return HTML_ENTITIES[match.group(0)]

    return ENTITY_PATTERN.sub(replacer, text)


def process_file(path: Path) -> tuple[Path, bool, str]:
    try:
        with open(path, encoding="utf-8") as f:
            content = f.read()
        new_content = replace_entities(content)
        changed = content != new_content
        if changed:
            with open(path, "w", encoding="utf-8") as f:
                f.write(new_content)
        return (path, changed, "")
    except Exception as e:
        return (path, False, str(e))


def main() -> None:
    import multiprocessing as mp

    cwd = Path.cwd().resolve()
    args = sys.argv[1:]
    files = [Path(p) for p in args] if args else get_nobinary(cwd)
    changed_files = []
    error_files = []
    with mp.Pool(processes=8) as pool:
        results = pool.map(process_file, files)
        for path, changed, error in results:
            if error:
                error_files.append((path, error))
            elif changed:
                changed_files.append(path)
    print("\n" + "=" * 40)
    print("SUMMARY")
    print("-" * 40)
    if changed_files:
        print(f"\n✅ Modified {len(changed_files)} file(s):")
        for f in changed_files:
            p = Path(f).resolve()
            print(f"  - {p.relative_to(cwd)}")
    else:
        print("\n✅ No files were modified")
    if error_files:
        print(f"\n❌ Errors in {len(error_files)} file(s):")
        for f, err in error_files:
            p = Path(f).resolve()
            print(f"  - {p.relative_to(cwd)}: {err}")
    print(f"   Modified: {len(changed_files)}")
    print(f"   Errors: {len(error_files)}")


if __name__ == "__main__":
    raise SystemExit(main())
