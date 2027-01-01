#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a self-contained terminal fuzzy finder library for Termux (an fzf-style interactive picker plus a non-interactive filter), with a raw-mode key reader, case-insensitive subsequence scoring, and ANSI-rendered match highlighting.

## Goal
Provides two ways to pick from a list: fzf(items, ...) runs a full-screen interactive fuzzy search with live filtering, scrolling, and optional multi-select; fzf_filter(query, items) scores a static list and returns ranked matches. A demo __main__ block turns it into a CLI: list items come from argv defaults or stdin when piped; --filter QUERY prints ranked matches; otherwise the interactive picker prints the selection.

## Interface
Functions (module-level; typing is loose, annotations per from __future__ import annotations):
- fuzzy_score(query, text) -> tuple[float, list[int]]: empty query returns (0, []). Greedy case-insensitive subsequence match left to right; a character that cannot be found returns (negative infinity, []). Score for a full match: ten points per matched character; consecutive-run bonuses of twenty times the current streak length for adjacent matches; fifteen bonus points when a match sits at position zero or right after any of the separators space, slash, dot, dash, underscore, backslash; ten for a camelCase boundary (uppercase after lowercase); five per character matching with identical case; minus two points per skipped character in each gap; minus half a point per character of the whole text. Returns the float score and the matched indices.
- render_match(text, positions, width, selected=False) -> str: ANSI line. Truncates to fit (keeping room for an ellipsis character appended to the cut). Selected lines are wrapped in reverse video (ESC [ 7 m); within them matched characters switch to bold white on magenta; unselected matched characters use bold yellow with reset afterward. The line is padded with spaces to roughly the requested width.
- get_terminal_size(): shutil.get_terminal_size, falling back to an 80x24 os.terminal_size on any error.
- read_key(): puts stdin in raw mode (termios/tty, TCSADRAIN restore in a finally), reads one byte and translates: ESC followed (within a 0.01 s select window) by bracket sequences UP DOWN RIGHT LEFT DELETE HOME END, any other bracket sequence consumed until a letter or tilde and returned as an ESC[... string, else ESC plus the bytes, else plain ESC on timeout; ENTER (CR or LF), TAB, BACKSPACE (0x7f), CTRL_C, CTRL_D, CTRL_U, CTRL_W, CTRL_K, CTRL_SLASH (0x1c), HOME (0x01), END (0x05); NUL and 0xe0 return None; other bytes decode as UTF-8 (undecodable gives None).
- clear_screen() (ESC [ 2 J then ESC [ H), move_cursor(row, col=0) (1-based CSI positioning), clear_line() (ESC [ 2 K plus carriage return); each writes and flushes immediately.
- fzf(items, prompt="> ", multi=False, preview=None, preview_window="right:50%") -> item, list of items, or None/empty list: interactive finder (see behavior). Hides the cursor at start and always restores it and clears the screen in a finally.
- fzf_filter(query, items) -> list: scores every item, drops non-matches, sorts by descending score with a stable sort, returns the items.

## Behavior & Invariants
- Matching: with an empty query all items match with score zero in original order; otherwise only positive-score subsequences are kept, sorted by score descending with original order as tie-break.
- Screen layout: viewport height is terminal rows minus two; the header shows matched/total counts, " [K selected] " in multi mode, and the hint "(Ctrl-C to cancel, Enter to select" plus ", Tab to multi-select" in multi, truncated to the terminal width and drawn in grey; each visible row gets a "[+] " or "[ ] " prefix in multi mode (cyan prefix when it is both the cursor row and multi-selected); remaining viewport rows are cleared; the bold prompt plus current query sit on the last row with the cursor column reflecting the in-query cursor position; the whole screen is redrawn after every key.
- Key handling: Ctrl-C, Ctrl-D, and plain ESC cancel (None, or empty list in multi); Enter selects (multi: toggles the current item and returns the selected items in original input order, or empty list when nothing remains selected); Tab toggles in multi; Up/Down move the selection clamped to the match list; Left/Right/Home/End (and Ctrl-A/Ctrl-E) move the query cursor; Backspace and Delete edit the query; Ctrl-U deletes from start to cursor, Ctrl-K from cursor to end, Ctrl-W deletes the word before the cursor; unhandled keys (including Ctrl-SLASH) are ignored; any printable single character inserts at the cursor and resets selection and scroll; editing the query resets the selected index and scroll offset to the top.
- Scrolling keeps the selected row visible; the selection index is clamped to the current match count.
- __main__ demo: items default to a fixed list of sample paths, replaced by stdin lines when stdin is not a TTY; --filter with an optional query prints fzf_filter results line by line; otherwise runs fzf (multi-select enabled by a --multi argument), printing each chosen item, or exiting with status 1 on cancel.

## Constraints
Stdlib only: os, select, shutil, sys, termios, tty. No argparse; no third-party imports. from __future__ import annotations required. Shebang: #!/data/data/com.termux/files/usr/bin/env python. Unix-terminal specifics (termios raw mode, ANSI CSI output) are part of the design and must be kept; the scoring formula, tie-break ordering, and exact key names (UP, DOWN, ENTER, CTRL_W, ESC[... and so on) are contract for other scripts that may import read_key. Entry under a __main__ guard.

## Spec Gaps
- fzf accepts preview and preview_window parameters but ignores them; keep the parameters (for API compatibility) without implementing preview rendering.
- A lone-word edge: the trailing-padding width in render_match can leave the line one column short; reproduce the arithmetic exactly (width minus visible length minus one, floored at zero).
"""

from __future__ import annotations
import os
import select
import shutil
import sys
import termios
import tty


def fuzzy_score(query, text):
    if not query:
        return (0, [])
    query_lower = query.lower()
    text_lower = text.lower()
    positions = []
    q_idx = 0
    t_idx = 0
    while q_idx < len(query) and t_idx < len(text):
        qc = query_lower[q_idx]
        found = False
        for i in range(t_idx, len(text)):
            if text_lower[i] == qc:
                positions.append(i)
                t_idx = i + 1
                q_idx += 1
                found = True
                break
        if not found:
            return (float("-inf"), [])
    if q_idx < len(query):
        return (float("-inf"), [])
    score = 0
    score += len(positions) * 10
    consecutive = 0
    for i in range(1, len(positions)):
        if positions[i] == positions[i - 1] + 1:
            consecutive += 1
            score += 20 * consecutive
        else:
            consecutive = 0
    separators = set(" /.-_\\")
    for pos in positions:
        if pos == 0 or text[pos - 1] in separators:
            score += 15
        elif pos > 0 and text[pos].isupper() and text[pos - 1].islower():
            score += 10
    for i, pos in enumerate(positions):
        if query[i] == text[pos]:
            score += 5
    for i in range(1, len(positions)):
        score -= (positions[i] - positions[i - 1] - 1) * 2
    score -= len(text) * 0.5
    return (score, positions)


def render_match(text, positions, width, selected=False):
    RESET = "\033[0m"
    SELECTED = "\033[7m"
    MATCH = "\033[1;33m"
    SELECTED_MATCH = "\033[1;37m\033[45m"
    display = text
    if len(display) > width - 3:
        display = display[: width - 4] + "…"
    result = []
    if selected:
        result.append(SELECTED)
    pos_set = set(positions)
    for i, ch in enumerate(display):
        if i in pos_set:
            if selected:
                result.append(SELECTED_MATCH)
                result.append(ch)
                result.append(SELECTED)
            else:
                result.append(MATCH)
                result.append(ch)
                result.append(RESET)
                if selected:
                    result.append(SELECTED)
        else:
            result.append(ch)
    if selected:
        result.append(RESET)
    visible_len = len(display)
    result.append(" " * max(0, width - visible_len - 1))
    return "".join(result)


def get_terminal_size():
    try:
        return shutil.get_terminal_size()
    except:
        return os.terminal_size((80, 24))


def read_key():
    fd = sys.stdin.fileno()
    old_settings = termios.tcgetattr(fd)
    try:
        tty.setraw(fd)
        ch = os.read(fd, 1)
        if ch == b"\x1b":
            if select.select([sys.stdin], [], [], 0.01)[0]:
                seq = os.read(fd, 2)
                if seq == b"[A":
                    return "UP"
                elif seq == b"[B":
                    return "DOWN"
                elif seq == b"[C":
                    return "RIGHT"
                elif seq == b"[D":
                    return "LEFT"
                elif seq == b"[3~":
                    return "DELETE"
                elif seq == b"[H":
                    return "HOME"
                elif seq == b"[F":
                    return "END"
                elif seq.startswith(b"["):
                    extra = b""
                    while True:
                        b = os.read(fd, 1)
                        extra += b
                        if b.isalpha() or b == b"~":
                            break
                    return f"ESC[{seq[1:].decode()}{extra.decode()}"
                return f"ESC{seq.decode()}"
            return "ESC"
        elif ch == b"\r" or ch == b"\n":
            return "ENTER"
        elif ch == b"\t":
            return "TAB"
        elif ch == b"\x7f":
            return "BACKSPACE"
        elif ch == b"\x03":
            return "CTRL_C"
        elif ch == b"\x04":
            return "CTRL_D"
        elif ch == b"\x15":
            return "CTRL_U"
        elif ch == b"\x17":
            return "CTRL_W"
        elif ch == b"\x01":
            return "HOME"
        elif ch == b"\x05":
            return "END"
        elif ch == b"\x0b":
            return "CTRL_K"
        elif ch == b"\x1c":
            return "CTRL_SLASH"
        elif ch == b"\x00" or ch == b"\xe0":
            return None
        else:
            try:
                return ch.decode("utf-8")
            except:
                return None
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old_settings)


def clear_screen():
    sys.stdout.write("\033[2J\033[H")
    sys.stdout.flush()


def move_cursor(row, col=0):
    sys.stdout.write(f"\033[{row + 1};{col + 1}H")
    sys.stdout.flush()


def clear_line():
    sys.stdout.write("\033[2K\r")
    sys.stdout.flush()


def fzf(items, prompt="> ", multi=False, preview=None, preview_window="right:50%"):
    items = list(items)
    if not items:
        return [] if multi else None
    sys.stdout.write("\033[?25l")
    sys.stdout.flush()
    query = ""
    cursor_pos = 0
    selected_idx = 0
    scroll_offset = 0
    selected_items = set()

    def get_matches(q):
        if not q:
            return [(item, 0, []) for item in items]
        scored = []
        for item in items:
            score, positions = fuzzy_score(q, item)
            if score > float("-inf"):
                scored.append((score, item, positions))
        scored.sort(key=lambda x: (-x[0], items.index(x[1])))
        return [(item, score, positions) for score, item, positions in scored]

    def redraw():
        cols, rows = get_terminal_size()
        height = rows - 2
        matches = get_matches(query)
        total = len(matches)
        nonlocal scroll_offset
        if selected_idx < scroll_offset:
            scroll_offset = selected_idx
        elif selected_idx >= scroll_offset + height:
            scroll_offset = selected_idx - height + 1
        scroll_offset = max(0, min(scroll_offset, max(0, total - height)))
        selected_idx = max(0, min(selected_idx, total - 1)) if total > 0 else 0
        clear_screen()
        header = f" {total}/{len(items)} "
        if multi:
            header += f" [{len(selected_items)} selected] "
        header += f"  (Ctrl-C to cancel, Enter to select"
        if multi:
            header += ", Tab to multi-select"
        header += ")"
        if len(header) > cols:
            header = header[: cols - 1]
        sys.stdout.write(f"\033[90m{header}\033[0m\n")
        visible = matches[scroll_offset : scroll_offset + height]
        for i, (item, _score, positions) in enumerate(visible):
            actual_idx = scroll_offset + i
            is_selected = actual_idx == selected_idx
            in_multi = item in selected_items
            prefix = ""
            if multi:
                prefix = "[+] " if in_multi else "[ ] "
            line_width = cols - len(prefix) - 1
            line = render_match(item, positions, line_width, selected=is_selected)
            if is_selected and multi and in_multi:
                sys.stdout.write(f"\033[36m{prefix}\033[0m{line}\n")
            else:
                sys.stdout.write(f"{prefix}{line}\n")
        drawn = len(visible)
        for _ in range(height - drawn):
            sys.stdout.write("\033[2K\n")
        sys.stdout.write(f"\033[{rows};1H")
        sys.stdout.write("\033[2K")
        display_query = query
        sys.stdout.write(f"\033[1m{prompt}\033[0m{display_query}")
        cursor_col = len(prompt) + cursor_pos + 1
        sys.stdout.write(f"\033[{rows};{cursor_col}H")
        sys.stdout.flush()

    try:
        while True:
            redraw()
            key = read_key()
            if key is None:
                continue
            matches = get_matches(query)
            if key == "CTRL_C" or key == "CTRL_D" or key == "ESC":
                return [] if multi else None
            elif key == "ENTER":
                if matches and selected_idx < len(matches):
                    item = matches[selected_idx][0]
                    if multi:
                        if item in selected_items:
                            selected_items.remove(item)
                        else:
                            selected_items.add(item)
                        if not selected_items:
                            return []
                        result = [it for it in items if it in selected_items]
                        return result
                    else:
                        return item
                return [] if multi else None
            elif key == "TAB" and multi:
                if matches and selected_idx < len(matches):
                    item = matches[selected_idx][0]
                    if item in selected_items:
                        selected_items.remove(item)
                    else:
                        selected_items.add(item)
            elif key == "UP":
                selected_idx = max(0, selected_idx - 1)
            elif key == "DOWN":
                selected_idx = min(len(matches) - 1, selected_idx + 1)
            elif key == "HOME" or key == "CTRL_A":
                cursor_pos = 0
            elif key == "END" or key == "CTRL_E":
                cursor_pos = len(query)
            elif key == "LEFT":
                cursor_pos = max(0, cursor_pos - 1)
            elif key == "RIGHT":
                cursor_pos = min(len(query), cursor_pos + 1)
            elif key == "BACKSPACE":
                if cursor_pos > 0:
                    query = query[: cursor_pos - 1] + query[cursor_pos:]
                    cursor_pos -= 1
                    selected_idx = 0
                    scroll_offset = 0
            elif key == "DELETE":
                if cursor_pos < len(query):
                    query = query[:cursor_pos] + query[cursor_pos + 1 :]
                    selected_idx = 0
            elif key == "CTRL_U":
                query = query[cursor_pos:]
                cursor_pos = 0
                selected_idx = 0
                scroll_offset = 0
            elif key == "CTRL_K":
                query = query[:cursor_pos]
                selected_idx = 0
            elif key == "CTRL_W":
                if cursor_pos > 0:
                    pos = cursor_pos - 1
                    while pos >= 0 and query[pos].isspace():
                        pos -= 1
                    while pos >= 0 and not query[pos].isspace():
                        pos -= 1
                    query = query[: pos + 1] + query[cursor_pos:]
                    cursor_pos = pos + 1
                    selected_idx = 0
                    scroll_offset = 0
            elif key == "CTRL_SLASH":
                pass
            elif len(key) == 1 and key.isprintable():
                query = query[:cursor_pos] + key + query[cursor_pos:]
                cursor_pos += 1
                selected_idx = 0
                scroll_offset = 0
    finally:
        sys.stdout.write("\033[?25h")
        sys.stdout.write("\033[2J\033[H")
        sys.stdout.flush()


def fzf_filter(query, items):
    results = []
    for item in items:
        score, positions = fuzzy_score(query, item)
        if score > float("-inf"):
            results.append((score, item, positions))
    results.sort(key=lambda x: -x[0])
    return [item for _, item, _ in results]


if __name__ == "__main__":
    test_items = [
        "src/components/Button.tsx",
        "src/components/Modal.tsx",
        "src/utils/helpers.ts",
        "src/utils/api.ts",
        "tests/Button.test.tsx",
        "tests/Modal.test.tsx",
        "package.json",
        "tsconfig.json",
        "README.md",
        ".gitignore",
        "src/styles/main.css",
        "src/styles/theme.css",
        "docker-compose.yml",
        "Dockerfile",
        "scripts/build.sh",
        "scripts/deploy.sh",
        "src/pages/Home.tsx",
        "src/pages/About.tsx",
        "src/pages/Contact.tsx",
        "src/hooks/useAuth.ts",
        "src/hooks/useFetch.ts",
        "src/types/index.ts",
        "src/context/AppContext.tsx",
    ]
    if not sys.stdin.isatty():
        piped_items = [line.rstrip("\n") for line in sys.stdin]
        if piped_items:
            test_items = piped_items
    if len(sys.argv) > 1 and sys.argv[1] == "--filter":
        query = sys.argv[2] if len(sys.argv) > 2 else ""
        results = fzf_filter(query, test_items)
        for r in results:
            print(r)
    else:
        result = fzf(test_items, multi="--multi" in sys.argv)
        if result is None:
            sys.exit(1)
        elif isinstance(result, list):
            for r in result:
                print(r)
        else:
            print(result)
