#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement fixparanthes.py, a CLI fixer that repairs unbalanced or JSON-bracket parentheses inside string values of a JSON file, validates the result, and rewrites the file with two-space indentation.

## Interface
Shebang `#!/data/data/com.termux/files/usr/bin/env python`, `from __future__ import annotations`, docstring describing usage `fixparanthes FILE.json`; stdlib json/pathlib/re/sys plus `from dh import atomic_write` — dh is a device-side helper lib; here use `atomic_write(path, text, encoding="utf-8")` to replace a file's contents atomically.

Constants: `STRING_RE` — compiled regex matching a double-quoted JSON string literal, allowing escaped quotes and backslash escapes.

Functions:
- `fix_content(content: str) -> str` — scan left to right. A backslash escape followed by an opening JSON bracket yields a left parenthesis; followed by a closing JSON bracket yields a right parenthesis; followed by a parenthesis character yields that parenthesis; other escapes pass both characters through unchanged. Unescaped opening JSON brackets become left parentheses, closing ones become right parentheses, everything else passes through. Then pad: surplus left parentheses append matching right ones at the end; surplus right parentheses prepend matching left ones at the start.
- `fix_literal(match: re.Match) -> str` — apply fix_content to the inner text of the matched string literal, re-wrapped in double quotes.
- `main() -> None`.

## Behavior
CLI: require exactly one argument else exit with `usage: <script name> <json-file>`; reject non-files with `not a file: <path>`. Read the file UTF-8, run STRING_RE.sub with fix_literal over the raw text (only string literals are touched, structure stays intact), then json.loads the fixed text; on JSONDecodeError exit with `still invalid JSON after fix: <e>`, a newline, a triple-dash separator, and the fixed text. On success atomic_write the parsed data back as JSON (ensure_ascii=False, indent 2, UTF-8) and print `fixed and updated: <path>`. Entry: under main guard `raise SystemExit(main())`.
"""

from __future__ import annotations
import json
from pathlib import Path
import re
import sys

from dh import atomic_write


STRING_RE = re.compile(r'"(?:[^"\\]|\\.)*"')


def fix_content(content: str) -> str:
    out = []
    i, n = 0, len(content)
    while i < n:
        c = content[i]
        if c == "\\" and i + 1 < n:
            nxt = content[i + 1]
            if nxt in "[{":
                out.append("(")
                i += 2
                continue
            if nxt in "]}":
                out.append(")")
                i += 2
                continue
            if nxt in "()":
                out.append(nxt)
                i += 2
                continue
            out.append(c)
            out.append(nxt)
            i += 2
            continue
        if c in "[{":
            out.append("(")
        elif c in "]}":
            out.append(")")
        else:
            out.append(c)
        i += 1
    s = "".join(out)
    opens = s.count("(")
    closes = s.count(")")
    if opens > closes:
        s += ")" * (opens - closes)
    elif closes > opens:
        s = "(" * (closes - opens) + s
    return s


def fix_literal(match: re.Match) -> str:
    raw = match.group(0)
    return '"' + fix_content(raw[1:-1]) + '"'


def main() -> None:

    if len(sys.argv) != 2:
        sys.exit(f"usage: {Path(sys.argv[0]).name} <json-file>")
    path = Path(sys.argv[1])
    if not path.is_file():
        sys.exit(f"not a file: {path}")
    text = path.read_text(encoding="utf-8")
    fixed_text = STRING_RE.sub(fix_literal, text)
    try:
        data = json.loads(fixed_text)
    except json.JSONDecodeError as e:
        sys.exit(f"still invalid JSON after fix: {e}\n---\n{fixed_text}")
    atomic_write(path, json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"fixed and updated: {path}")


if __name__ == "__main__":
    raise SystemExit(main())
