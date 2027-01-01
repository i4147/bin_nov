#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement an interactive tool that parses TOML/gitconfig-like config files, merges duplicate sections (prompting the user on conflicting values), sorts sections and keys, and rewrites the file in place.

## Goal
Read a config file made of bracketed section headers with key = value lines and comments. Duplicate section names are merged; conflicting key values are resolved by prompting (keep one value, or rename the whole duplicate section so both survive); output is written back to the same path with top-level keys first, named sections alphabetized, keys alphabetized, and comments plus indentation preserved.

## Interface
- SECTION_RE: matches a line whose first non-space token opens a bracketed section name containing no closing bracket, capturing the name and any trailing text after the bracket.
- KV_RE: captures the leading indent, the key (run of non-space characters before the first equals sign), and everything after the equals sign.
- split_value_comment(rest: str) -> tuple[str, str]: scan left to right tracking single/double quote state; the first unquoted # or ; splits into (value part right-stripped, comment from that character onward); no comment -> (rest.rstrip(), "").
- parse_file(path: str) -> list of section dicts with keys "name" (str, or None for the top-level pseudo-section before any header), "items" (list of dicts: key, value, comment, leading, indent), "comments" (full-line comment/blank strings preceding the header), "trailing" (text after the bracket on the header line).
- ask_section_action(section: str, num_conflicts: int) -> str: prints the section name, conflict count, and a two-option menu, then loops on input until the answer maps to "merge" (m or merge) or "rename" (r or rename).
- ask_conflict(section: str, key: str, v1: str, v2: str) -> str: prints both values as choices 1 and 2, loops until "first" or "second".
- merge_sections(sections) -> list; detect_indent(sections) -> str; write_file(path: str, sections, indent: str) -> None; main() -> None.

## Behavior & Invariants
- Parsing: blank lines and full-line comments (starting with # or ;) accumulate in a pending buffer and attach to whatever comes next: a section header (becoming section comments) or a key line (becoming the item's leading lines). Unrecognized lines join pending too. A new header closes the current section, which is emitted whenever it has a name or any items or comments; the final section is emitted at end of file. Item values keep any inline comment separately via split_value_comment.
- Merging: sections are grouped by name preserving first-seen order; singletons pass through unchanged. A duplicated name starts merged as the first copy (items, comments, trailing). Each later copy is checked for keys that already exist with a different value; if any exist, ask_section_action is asked once. Rename: the duplicate keeps all its items under a fresh name base_1, base_2, ... (base is the section name, falling back to "section" for the top-level pseudo-section), skipping names already in use, and is appended after the merged section. Merge: conflicting keys are asked one by one with ask_conflict; choosing the second value replaces the stored item in its original position; keys new to the merge are appended in order.
- detect_indent returns the first non-empty item indent found anywhere, else four spaces.
- Writing: top-level sections first, then named sections sorted by name; items inside every section are sorted by key. A blank line precedes each named section except when nothing has been emitted yet. Each named section re-emits its comment lines, then the bracketed header plus trailing text, then per item the leading lines and "indent + key + ' = ' + value" with two spaces and the comment appended when present. Top-level items render the same way without a header. The output is the lines joined with newlines plus a final newline when non-empty.
- main: exactly one argument required, otherwise "Usage: {argv0} <config-file>" on stderr and exit 1; on success prints "Sorted and merged {path}".

## Constraints
- Shebang: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations required.
- Stdlib only: collections (OrderedDict), re, sys, typing (Any, Iterable).

## Known Issues
The original write_file signature annotated the indent parameter as int although a string of spaces is what detect_indent produces and what rendering requires; the contract is a string.
"""

from __future__ import annotations
from collections import OrderedDict
import re
import sys
from typing import TYPE_CHECKING, Any, Iterable


SECTION_RE = re.compile(r"^\s*\[([^\]]+)\]\s*(.*)$")
KV_RE = re.compile(r"^(\s*)([^=\s]+)\s*=\s*(.*)$")


# --------------------------------------------------------------------------
# Parsing
# --------------------------------------------------------------------------
def split_value_comment(rest: str):
    """Split 'value  # comment' into ('value', '# comment') respecting quotes."""
    in_quote = None
    for i, ch in enumerate(rest):
        if in_quote:
            if ch == in_quote:
                in_quote = None
        elif ch in ('"', "'"):
            in_quote = ch
        elif ch in ("#", ";"):
            return rest[:i].rstrip(), rest[i:]
    return rest.rstrip(), ""


def parse_file(path: str):
    with open(path) as f:
        lines = f.readlines()

    sections = []
    current = {"name": None, "items": [], "comments": [], "trailing": ""}
    pending = []

    for raw in lines:
        line = raw.rstrip("\n")
        m = SECTION_RE.match(line)
        if m:
            if current["items"] or current["name"] is not None or current["comments"]:
                sections.append(current)
            current = {"name": m.group(1).strip(), "items": [], "comments": pending, "trailing": m.group(2).strip()}
            pending = []
            continue
        if not line.strip():
            pending.append("")
            continue
        if line.lstrip().startswith(("#", ";")):
            pending.append(line)
            continue
        m = KV_RE.match(line)
        if m:
            indent, key, rest = m.groups()
            value, comment = split_value_comment(rest)
            current["items"].append({
                "key": key,
                "value": value,
                "comment": comment,
                "leading": pending,
                "indent": indent,
            })
            pending = []
            continue
        pending.append(line)

    if current["items"] or current["name"] is not None or current["comments"]:
        sections.append(current)

    return sections


# --------------------------------------------------------------------------
# User interaction
# --------------------------------------------------------------------------
def ask_section_action(section: str, num_conflicts: int) -> str:
    print()
    print(f"Section [{section}] appears multiple times with {num_conflicts} conflicting key(s).")
    print("  (m) Merge   - resolve conflicts per key")
    print("  (r) Rename  - keep this whole section under a new name")
    while True:
        c = input("Choose [m/r]: ").strip().lower()
        if c in ("m", "merge"):
            return "merge"
        if c in ("r", "rename"):
            return "rename"


def ask_conflict(section: str, key: str, v1: str, v2: str) -> str:
    print()
    print(f"  Conflict in [{section}] for '{key}':")
    print(f"    (1) {v1}")
    print(f"    (2) {v2}")
    while True:
        c = input("  Keep [1/2]: ").strip()
        if c == "1":
            return "first"
        if c == "2":
            return "second"


# --------------------------------------------------------------------------
# Merging
# --------------------------------------------------------------------------
def merge_sections(sections: Iterable[Any]):

    groups = OrderedDict()
    for sec in sections:
        groups.setdefault(sec["name"], []).append(sec)

    used_names = {s["name"] for s in sections if s["name"] is not None}
    result = []

    for name, secs in groups.items():
        if len(secs) == 1:
            result.append(secs[0])
            continue

        merged = {
            "name": name,
            "items": list(secs[0]["items"]),
            "comments": secs[0]["comments"],
            "trailing": secs[0].get("trailing", ""),
        }
        extras = []

        for idx in range(1, len(secs)):
            sec = secs[idx]
            merged_map = {it["key"]: it for it in merged["items"]}
            conflicts = [
                it for it in sec["items"] if it["key"] in merged_map and merged_map[it["key"]]["value"] != it["value"]
            ]

            if conflicts:
                action = ask_section_action(name or "(top-level)", len(conflicts))
                if action == "rename":
                    base = name or "section"
                    new_name = base + "_1"
                    n = 2
                    while new_name in used_names:
                        new_name = f"{base}_{n}"
                        n += 1
                    used_names.add(new_name)
                    extras.append({
                        "name": new_name,
                        "items": list(sec["items"]),
                        "comments": sec["comments"],
                        "trailing": sec.get("trailing", ""),
                    })
                    continue

            for it in sec["items"]:
                k = it["key"]
                if k in merged_map:
                    if merged_map[k]["value"] != it["value"]:
                        choice = ask_conflict(name or "(top-level)", k, merged_map[k]["value"], it["value"])
                        if choice == "second":
                            for j, m in enumerate(merged["items"]):
                                if m["key"] == k:
                                    merged["items"][j] = it
                                    break
                            merged_map[k] = it
                else:
                    merged["items"].append(it)
                    merged_map[k] = it

        result.append(merged)
        result.extend(extras)

    return result


# --------------------------------------------------------------------------
# Output
# --------------------------------------------------------------------------
def detect_indent(sections: Iterable[Any]):
    for sec in sections:
        for item in sec["items"]:
            if item.get("indent"):
                return item["indent"]
    return "    "


def write_file(path: str, sections: Iterable[Any], indent: int) -> None:
    toplevel = [s for s in sections if s["name"] is None]
    named = [s for s in sections if s["name"] is not None]

    named.sort(key=lambda s: s["name"])
    for sec in named:
        sec["items"].sort(key=lambda i: i["key"])
    for sec in toplevel:
        sec["items"].sort(key=lambda i: i["key"])

    out = []

    for sec in toplevel:
        for item in sec["items"]:
            for c in item.get("leading", []):
                out.append(c)
            line = f"{indent}{item['key']} = {item['value']}"
            if item["comment"]:
                line += "  " + item["comment"]
            out.append(line)

    first = not out
    for sec in named:
        if not first:
            out.append("")
        first = False
        for c in sec.get("comments", []):
            out.append(c)
        header = f"[{sec['name']}]"
        if sec.get("trailing"):
            header += " " + sec["trailing"]
        out.append(header)
        for item in sec["items"]:
            for c in item.get("leading", []):
                out.append(c)
            line = f"{indent}{item['key']} = {item['value']}"
            if item["comment"]:
                line += "  " + item["comment"]
            out.append(line)

    with open(path, "w") as f:
        f.write("\n".join(out))
        if out:
            f.write("\n")


# --------------------------------------------------------------------------
# Entry point
# --------------------------------------------------------------------------
def main() -> None:

    if len(sys.argv) != 2:
        print(f"Usage: {sys.argv[0]} <config-file>", file=sys.stderr)
        sys.exit(1)

    path = sys.argv[1]
    sections = parse_file(path)
    sections = merge_sections(sections)
    indent = detect_indent(sections)
    write_file(path, sections, indent)
    print(f"Sorted and merged {path}")


if __name__ == "__main__":
    raise SystemExit(main())
