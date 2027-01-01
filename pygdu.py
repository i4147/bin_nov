#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement an interactive terminal disk-usage analyzer that scans a directory tree with a process pool and offers a raw-ANSI TUI navigated with arrow keys or hjkl.

## Goal
Scan the directory given as argv[1] (default ".") recursively, building a size-annotated tree, then render a full-screen list of the current node's children (size, proportional bar, status flag, name) with the selected row in reverse video. Descend with Right, l or Enter; go up with Left, h or Esc; move with Up, Down, k, j; quit with q or Ctrl-C. An invalid target directory exits 1.

## Interface
Constants: POOL_SIZE = 8; BAR_WIDTH = 10; SGR strings composed from the ESC control character followed by: RESET "[0m", BOLD "[1m", REVERSE "[7m", GREEN "[32m", YELLOW "[33m", MAGENTA "[35m", CYAN "[36m"; key sequences ESC followed by "[A", "[B", "[C", "[D" for up, down, right, left, and a bare-ESC constant.
FSItem dataclass: path: Path, name: str, is_dir: bool, size: int = 0, children: list (default empty), parent: FSItem | None = None, flag: str = " ".
Functions: _scan_recursive(path_str: str) -> FSItem; get_progress_bar(item_size: int, max_size: int) -> str; get_key() -> str; clear_screen() -> None; draw_interface(current_node: FSItem, selected_idx: int) -> None; main() -> int.
Class DiskAnalyzer: __init__(self, root_path: Path) -> None (stores the resolved path); scan(self) -> FSItem.

## Behavior & Invariants
- _scan_recursive: symlinks become size-0 file items flagged "@"; files stat their size (OSError gives size 0 and flag "!"); directories recurse over iterdir summing child sizes (OSError while listing gives flag "!"); a childless directory with no error flag gets "e"; children are sorted by size descending; an outer OSError yields a size-0 file item flagged "!".
- DiskAnalyzer.scan: root FSItem whose name is the resolved path string; top-level entries scanned by Pool(POOL_SIZE) apply_async calls (worker exceptions logged via loguru warning "Worker failed: {}"); results are attached with parent links, sizes summed, sorted descending. An unreadable root gets flag "!" and no children.
- get_progress_bar: max_size 0 gives ten spaces in brackets; otherwise the filled count is the size-to-max ratio times BAR_WIDTH clamped to range, rendered as an opening bracket, that many "#" characters, padding spaces, closing bracket.
- get_key: put stdin in raw mode (tty.setraw), read one character, and on ESC read two more (completing an escape sequence); restore the saved termios settings with TCSADRAIN in a finally block.
- draw_interface: header "Directory: {path}" in bold; one line per child with the size via dh.fsz in green, the bar in yellow, "[{flag}]" or three spaces in magenta, and the name with a trailing "/" for directories in cyan (default color for files); the selected line is rendered entirely in reverse video; the screen is cleared first (CSI 2J then cursor-home CSI H) and the lines are written joined with newlines.
- main: invalid target logs a loguru error and returns 1; then prints "Scanning {} targets efficiently... {resolved}" via print (the braces are literal text); loop as described; quitting clears the screen and returns 0. Descending requires a directory child that has children; going up locates the previous node in the parent's children list, defaulting the selection to 0 when not found. Enter arrives as the carriage-return control character; Ctrl-C arrives as the ETX control character (byte value 3) because the terminal is in raw mode.

## Constraints
Shebang; from __future__ import annotations; stdlib dataclasses, pathlib, sys, termios, tty, typing; dh.fsz; loguru imported lazily in scan and main. No argparse.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from pathlib import Path
import sys
import termios
import tty
from typing import Final

from dh import fsz


POOL_SIZE: Final[int] = 8
BAR_WIDTH: Final[int] = 10

RESET: Final[str] = "\x1b[0m"
BOLD: Final[str] = "\x1b[1m"
REVERSE: Final[str] = "\x1b[7m"
GREEN: Final[str] = "\x1b[32m"
YELLOW: Final[str] = "\x1b[33m"
MAGENTA: Final[str] = "\x1b[35m"
CYAN: Final[str] = "\x1b[36m"

KEY_UP: Final[str] = "\x1b[A"
KEY_DOWN: Final[str] = "\x1b[B"
KEY_RIGHT: Final[str] = "\x1b[C"
KEY_LEFT: Final[str] = "\x1b[D"
KEY_ESC: Final[str] = "\x1b"


@dataclass
class FSItem:
    path: Path
    name: str
    is_dir: bool
    size: int = 0
    children: list[FSItem] = field(default_factory=list)
    parent: FSItem | None = None
    flag: str = " "


def _scan_recursive(path_str: str) -> FSItem:
    path = Path(path_str)
    try:
        if path.is_symlink():
            return FSItem(path=path, name=path.name, is_dir=False, size=0, flag="@")
        if path.is_file():
            try:
                return FSItem(path=path, name=path.name, is_dir=False, size=path.stat().st_size)
            except OSError:
                return FSItem(path=path, name=path.name, is_dir=False, size=0, flag="!")
        dir_item = FSItem(path=path, name=path.name, is_dir=True)
        try:
            for child in path.iterdir():
                child_item = _scan_recursive(str(child))
                child_item.parent = dir_item
                dir_item.children.append(child_item)
                dir_item.size += child_item.size
        except OSError:
            dir_item.flag = "!"
        if not dir_item.children and dir_item.flag == " ":
            dir_item.flag = "e"
        dir_item.children.sort(key=lambda x: x.size, reverse=True)
        return dir_item
    except OSError:
        return FSItem(path=path, name=path.name, is_dir=False, size=0, flag="!")


class DiskAnalyzer:
    def __init__(self, root_path: Path) -> None:
        self.root_path: Path = root_path.resolve()

    def scan(self) -> FSItem:
        from multiprocessing import Pool
        from loguru import logger

        root_item = FSItem(path=self.root_path, name=str(self.root_path), is_dir=True)
        try:
            top_level: list[Path] = list(self.root_path.iterdir())
        except OSError:
            root_item.flag = "!"
            return root_item

        results: list[FSItem] = []
        with Pool(processes=POOL_SIZE) as pool:
            async_results = [pool.apply_async(_scan_recursive, (str(p),)) for p in top_level]
            for ar in async_results:
                try:
                    results.append(ar.get())
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Worker failed: {}", exc)

        for child in results:
            child.parent = root_item
            root_item.children.append(child)
            root_item.size += child.size

        root_item.children.sort(key=lambda x: x.size, reverse=True)
        return root_item


def get_progress_bar(item_size: int, max_size: int) -> str:
    if max_size == 0:
        return f"[{' ' * BAR_WIDTH}]"
    ratio = item_size / max_size
    filled = int(ratio * BAR_WIDTH)
    filled = max(0, min(BAR_WIDTH, filled))
    return f"[{'#' * filled}{' ' * (BAR_WIDTH - filled)}]"


def get_key() -> str:
    fd = sys.stdin.fileno()
    old_settings = termios.tcgetattr(fd)
    try:
        tty.setraw(fd)
        ch = sys.stdin.read(1)
        if ch == KEY_ESC:
            ch += sys.stdin.read(2)
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old_settings)
    return ch


def clear_screen() -> None:
    sys.stdout.write("\x1b[2J\x1b[H")
    sys.stdout.flush()


def draw_interface(current_node: FSItem, selected_idx: int) -> None:
    lines: list[str] = []
    lines.append(f"{BOLD}Directory: {current_node.path}{RESET}\n")
    max_size = max((c.size for c in current_node.children), default=1)
    for idx, item in enumerate(current_node.children):
        size_str = fsz(item.size)
        bar_str = get_progress_bar(item.size, max_size)
        flag_str = f"[{item.flag}]" if item.flag != " " else "   "
        name_str = f"{item.name}/" if item.is_dir else item.name
        if idx == selected_idx:
            line = f"{REVERSE}{size_str}  {bar_str}  {flag_str}  {name_str}{RESET}"
        else:
            line = (
                f"{GREEN}{size_str}{RESET}  "
                f"{YELLOW}{bar_str}{RESET}  "
                f"{MAGENTA}{flag_str}{RESET}  "
                f"{(CYAN if item.is_dir else RESET)}{name_str}{RESET}"
            )
        lines.append(line)
    clear_screen()
    sys.stdout.write("\n".join(lines) + "\n")
    sys.stdout.flush()


def main() -> int:
    from loguru import logger

    target_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(".")
    if not target_dir.is_dir():
        logger.error("{} is not a valid directory.", target_dir)
        return 1

    print("Scanning {} targets efficiently...", target_dir.resolve())
    analyzer = DiskAnalyzer(target_dir)
    current_node: FSItem = analyzer.scan()
    selected_idx: int = 0

    while True:
        draw_interface(current_node, selected_idx)
        key = get_key()
        if key in ("q", "\x03"):
            clear_screen()
            break
        elif key in (KEY_UP, "k"):
            if selected_idx > 0:
                selected_idx -= 1
        elif key in (KEY_DOWN, "j"):
            if selected_idx < len(current_node.children) - 1:
                selected_idx += 1
        elif key in (KEY_RIGHT, "l", "\r"):
            if current_node.children:
                target = current_node.children[selected_idx]
                if target.is_dir and target.children:
                    current_node = target
                    selected_idx = 0
        elif key in (KEY_LEFT, "h", KEY_ESC):
            if current_node.parent is not None:
                old_node = current_node
                current_node = current_node.parent
                try:
                    selected_idx = current_node.children.index(old_node)
                except ValueError:
                    selected_idx = 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
