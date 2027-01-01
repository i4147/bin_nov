#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement add-alias.py, a Termux CLI that adds one sorted alias to a zsh aliases file.

## Goal
Parse a "name=command" spec and rewrite the aliases file so all aliases stay sorted under fixed section headings. Default file: ~/.config/zsh.d/aliases.zsh. The whole file is regenerated, not appended.

## Interface
argparse with description about sorted aliases under "# misc" and "# A" through "# Z" headings and epilog 'Example: add-alias "h=cd ~"'. Positional spec (alias in name=command form). -f/--file (type Path) overrides the target file. -d/--dry-run (store_true) prints the proposed result without writing.
- parse_args() (no annotations) -> argparse.Namespace
- fail(message: str) -> int: logs via loguru logger.error and returns 1
- get_section(alias_name: str) -> str: uppercased first char when alphabetic, else "misc"
- build_file_contents(aliases: dict[str, Any]) -> str
- main() (no annotations) -> int
Module constants: ALIAS_RE matches lines starting alias followed by the name before the equals sign; NAME_RE accepts names without whitespace or equals; LETTERS is A through Z.

## Behavior & Invariants
- Validation, each failure a logged message and exit 1: spec must contain "="; name after strip must be non-empty, match NAME_RE, and command non-empty.
- The file's parent dirs are created if needed; read failures abort with exit 1.
- Existing file lines: alias definitions are recorded (duplicate alias names in the file abort unchanged); blank and comment lines are ignored; any other line aborts with the offending line shown and no changes made.
- Adding an existing alias name aborts. The new line is "alias name=" plus shlex.quote(command).
- Output layout: "# misc (numbers, symbols)" then sorted misc lines, then for each letter a blank line, "# <letter>", and that section's lines sorted by alias name; the result ends with a single trailing newline.
- Dry run logs the target path and writes the contents to stdout; otherwise the file is written (write failure logs and exits 1); success logs and returns 0.
- Under the main guard: KeyboardInterrupt exits 130 after an interruption log; any other exception is logged with a traceback and exits 1.

## Constraints
Termux shebang; no __future__ import; stdlib (argparse, pathlib, re, sys, typing, shlex) plus loguru.
"""

import argparse
from pathlib import Path
import re
import sys
from typing import Any

from loguru import logger


ALIAS_RE = re.compile(r"^\s*alias\s+(.+?)=")
NAME_RE = re.compile(r"^[^\s=]+$")
LETTERS: str = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def parse_args():

    parser = argparse.ArgumentParser(
        description=(
            "Add an alias to a zsh aliases file, keeping aliases sorted under # misc and # A through # Z headings."
        ),
        epilog='Example: add-alias "h=cd ~"',
    )
    parser.add_argument("spec", help='Alias in name=command form; quote the whole argument, e.g. "h=cd ~"')
    parser.add_argument("-f", "--file", type=Path, help="Aliases file to update (default: ~/.config/zsh.d/aliases.zsh)")
    parser.add_argument(
        "-d", "--dry-run", action="store_true", help="Show the proposed result without writing the file"
    )
    return parser.parse_args()


def fail(message: str) -> int:
    logger.error(message)
    return 1


def get_section(alias_name: str) -> str:
    first = alias_name[0]
    return first.upper() if first.isalpha() else "misc"


def build_file_contents(aliases: dict[str, Any]) -> str:
    groups = {"misc": []}
    groups.update({letter: [] for letter in LETTERS})

    for alias_name, alias_line in aliases.items():
        groups[get_section(alias_name)].append((alias_name, alias_line))

    output = ["# misc (numbers, symbols)"]
    output.extend(line for _, line in sorted(groups["misc"]))

    for letter in LETTERS:
        output.extend(["", f"# {letter}"])
        output.extend(line for _, line in sorted(groups[letter]))

    return "\n".join(output) + "\n"


def main():

    args = parse_args()

    if "=" not in args.spec:
        return fail('Invalid alias format. Use name=command, e.g. "h=cd ~".')

    name, command = args.spec.split("=", 1)
    name = name.strip()

    if not name or not NAME_RE.fullmatch(name):
        return fail(f"Invalid alias name: {name!r}. Names cannot contain spaces or '='.")

    if not command:
        return fail("The alias command cannot be empty.")

    path = args.file or (Path.home() / ".config/zsh.d/aliases.zsh")

    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    except OSError as exc:
        return fail(f"Cannot read or prepare {path}: {exc}")

    aliases = {}

    for line in lines:
        match = ALIAS_RE.match(line)

        if match:
            existing_name = match.group(1).strip()

            if existing_name in aliases:
                return fail(f"The file already contains duplicate aliases named {existing_name!r}; it was not changed.")

            aliases[existing_name] = line.strip()
        elif line.strip() and not line.lstrip().startswith("#"):
            return fail(f"Unexpected line in {path}; the file was not changed:\n{line}")

    if name in aliases:
        return fail(f"Alias {name!r} already exists in {path}; it was not changed.")

    # shlex.quote keeps commands containing spaces or shell characters intact.
    aliases[name] = f"alias {name}={__import__('shlex').quote(command)}"
    contents = build_file_contents(aliases)

    if args.dry_run:
        logger.info("Dry run: proposed contents for {}", path)
        sys.stdout.write(contents)
        return 0

    try:
        path.write_text(contents, encoding="utf-8")
    except OSError as exc:
        return fail(f"Cannot write {path}: {exc}")

    logger.success("Added alias {!r} to {}", name, path)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        logger.error("Interrupted; no further changes were made.")
        sys.exit(130)
    except Exception:
        logger.exception("Unexpected error")
        sys.exit(1)
