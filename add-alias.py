#!/data/data/com.termux/files/usr/bin/env python

"""Add a sorted alias to ~/.config/zsh.d/aliases.zsh."""

from pathlib import Path
import re
import sys

from loguru import logger
from typing import Any


ALIAS_RE = re.compile(r"^\s*alias\s+(.+?)=")
NAME_RE = re.compile(r"^[^\s=]+$")
LETTERS: str = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def parse_args():
    import argparse

    parser = argparse.ArgumentParser(
        description=(
            "Add an alias to a zsh aliases file, keeping aliases sorted under # misc and # A through # Z headings."
        ),
        epilog='Example: add-alias "h=cd ~"',
    )
    parser.add_argument(
        "spec",
        help='Alias in name=command form; quote the whole argument, e.g. "h=cd ~"',
    )
    parser.add_argument(
        "-f",
        "--file",
        type=Path,
        help="Aliases file to update (default: ~/.config/zsh.d/aliases.zsh)",
    )
    parser.add_argument(
        "-d",
        "--dry-run",
        action="store_true",
        help="Show the proposed result without writing the file",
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
    from pathlib import Path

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
        sys.exit(main())
    except KeyboardInterrupt:
        logger.error("Interrupted; no further changes were made.")
        sys.exit(130)
    except Exception:
        logger.exception("Unexpected error")
        sys.exit(1)
