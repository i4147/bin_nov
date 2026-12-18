#!/data/data/com.termux/files/usr/bin/env python

# Listen for every key-down and key-up event. Terminal mode: we read raw
# bytes from stdin (termios/tty) and synthesize press/release pairs. Ctrl+
# letter combos are reconstructed from control bytes (0x01-0x1a), so the
# existing modifier-tracking state machine keeps working without an X server.
# On each "press" of a non-modifier, we log it. On each "release", we clear
# the key from the held-down set.

from __future__ import annotations
import atexit
import argparse
import logging
import os
import select
import sqlite3
import stat
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Iterable

try:
    import termios
    import tty
except ImportError:  # pragma: no cover - Windows
    termios = None
    tty = None

# ######### #### ######## ##########
# ######### User Settings ##########
# ######### #### ######## ##########

DEFAULT_SEND_LOGS_TO_SQLITE: bool = True
DEFAULT_SEND_COUNTS_TO_SQLITE: bool = True
DEFAULT_SEND_RAW_EVENTS_TO_SQLITE: bool = False
DEFAULT_SEND_TRIGRAM_COUNTS: bool = True
DEFAULT_SEND_ALL_EVENTS_TO_SQLITE: bool = True
DEFAULT_SEND_LOGS_TO_FILE: bool = True
DEFAULT_ECHO_KEYS_TO_STDOUT: bool = True
DEFAULT_DEBUG: bool = True
DEFAULT_LOG_PHYSICAL_KEYS: bool = True
DEFAULT_TIMESTAMP_FILE_LOGS: bool = True
DEFAULT_DISTINGUISH_MODIFIER_SIDES: bool = True

DEFAULT_BUCKET_MINUTES: int = 1000

DEFAULT_LOG_FILE_NAME: str = "/data/data/com.termux/files/home/tmp/keylogger.txt"
DEFAULT_SQLITE_FILE_NAME: str = "keylogger.db"
DEFAULT_ENABLE_SQLITE_WAL: bool = True

OWNER_ONLY_FILE_MODE: int = 0o600
SQLITE_COMMIT_EVERY_N_EVENTS: int = 50
SQLITE_COMMIT_EVERY_SECONDS: float = 5.0

BIGRAM_IDLE_RESET_SECONDS: float = 2.0

MINIMUM_SQLITE_VERSION_FOR_UPSERT: tuple[int, int, int] = (3, 24, 0)

# ######### ####### ##### ##########
# ######### Logging Setup ##########
# ######### ####### ##### ##########

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s.%(msecs)03d : %(levelname)-5s : %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)

# ######### ###### ######### ##########
# ######### Key / KeyCode #############
# ######### ###### ######### ##########


# Strings are used for the Key "enum" so str(key) -> "Key.ctrl" matches
# pynput's format, which key_to_str() already knows how to render.
class Key:
    alt = "Key.alt"
    alt_l = "Key.alt_l"
    alt_r = "Key.alt_r"
    cmd = "Key.cmd"
    cmd_l = "Key.cmd_l"
    cmd_r = "Key.cmd_r"
    ctrl = "Key.ctrl"
    ctrl_l = "Key.ctrl_l"
    ctrl_r = "Key.ctrl_r"
    shift = "Key.shift"
    shift_l = "Key.shift_l"
    shift_r = "Key.shift_r"

    up = "Key.up"
    down = "Key.down"
    left = "Key.left"
    right = "Key.right"
    home = "Key.home"
    end = "Key.end"
    page_up = "Key.page_up"
    page_down = "Key.page_down"
    insert = "Key.insert"
    delete = "Key.delete"
    backspace = "Key.backspace"
    tab = "Key.tab"
    enter = "Key.enter"
    esc = "Key.esc"
    space = "Key.space"
    caps_lock = "Key.caps_lock"
    f1 = "Key.f1"
    f2 = "Key.f2"
    f3 = "Key.f3"
    f4 = "Key.f4"
    f5 = "Key.f5"
    f6 = "Key.f6"
    f7 = "Key.f7"
    f8 = "Key.f8"
    f9 = "Key.f9"
    f10 = "Key.f10"
    f11 = "Key.f11"
    f12 = "Key.f12"


class KeyCode:
    __slots__ = ("char",)

    def __init__(self, char: str | None = None, vk: int | None = None) -> None:
        self.char = char

    @classmethod
    def from_char(cls, char: str) -> "KeyCode":
        return cls(char=char)

    def __str__(self) -> str:
        # pynput returns repr(char), e.g. "'a'". key_to_str() relies on this.
        return repr(self.char)

    def __repr__(self) -> str:
        return f"KeyCode(char={self.char!r})"

    def __eq__(self, other: object) -> bool:
        if isinstance(other, KeyCode):
            return self.char == other.char
        return False

    def __hash__(self) -> int:
        return hash((KeyCode, self.char))


# Escape sequences mapped to Key names. Covers xterm/vt100 conventions.
ESCAPE_SEQUENCES: dict[bytes, str] = {
    b"\x1b[A": "up",
    b"\x1b[B": "down",
    b"\x1b[C": "right",
    b"\x1b[D": "left",
    b"\x1b[H": "home",
    b"\x1b[F": "end",
    b"\x1b[1~": "home",
    b"\x1b[7~": "home",
    b"\x1b[4~": "end",
    b"\x1b[8~": "end",
    b"\x1b[2~": "insert",
    b"\x1b[3~": "delete",
    b"\x1b[5~": "page_up",
    b"\x1b[6~": "page_down",
    b"\x1b[Z": "tab",  # shift+tab -> tab
    b"\x1bOP": "f1",
    b"\x1bOQ": "f2",
    b"\x1bOR": "f3",
    b"\x1bOS": "f4",
    b"\x1b[11~": "f1",
    b"\x1b[12~": "f2",
    b"\x1b[13~": "f3",
    b"\x1b[14~": "f4",
    b"\x1b[15~": "f5",
    b"\x1b[17~": "f6",
    b"\x1b[18~": "f7",
    b"\x1b[19~": "f8",
    b"\x1b[20~": "f9",
    b"\x1b[21~": "f10",
    b"\x1b[23~": "f11",
    b"\x1b[24~": "f12",
}


class TerminalListener:
    """
    Reads raw bytes from stdin and calls on_press/on_release with Key/KeyCode
    objects, mimicking pynput's Listener interface.

    Modifier tracking is reconstructed synthetically: a Ctrl+letter combo
    (byte 0x01-0x1a) is emitted as ctrl-down, letter-down, letter-up, ctrl-up,
    which drives the existing state machine exactly the way pynput would.
    """

    def __init__(self, on_press: Callable | None = None, on_release: Callable | None = None) -> None:
        self._on_press = on_press
        self._on_release = on_release
        self._stop = False

    def __enter__(self) -> "TerminalListener":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> bool:
        return False

    def join(self) -> None:
        if termios is None or tty is None:
            raise SystemExit(
                "terminal input mode requires termios/tty (Unix). On Windows, run under WSL or a POSIX subsystem."
            )
        if not sys.stdin.isatty():
            raise SystemExit(
                "stdin is not a TTY. This logger captures what you type into "
                "the terminal it runs in; run it from an interactive shell "
                "with no piped stdin."
            )

        fd = sys.stdin.fileno()
        old_settings = termios.tcgetattr(fd)
        try:
            tty.setraw(fd)
            self._loop()
        finally:
            termios.tcsetattr(fd, termios.TCSADRAIN, old_settings)
            # Move past any input echoed/accumulated so the shell prompt is clean.
            try:
                sys.stdout.write("\n")
                sys.stdout.flush()
            except Exception:
                pass

    # ------- internals -------

    def _emit_key(self, key: Any) -> None:
        if self._on_press:
            self._on_press(key)
        if self._on_release:
            self._on_release(key)

    def _emit_combo(self, modifier: str, key: Any) -> None:
        if self._on_press:
            self._on_press(modifier)
            self._on_press(key)
        if self._on_release:
            self._on_release(key)
            self._on_release(modifier)

    def _read_byte(self, timeout: float) -> bytes | None:
        fd = sys.stdin.fileno()
        r, _, _ = select.select([fd], [], [], timeout)
        if not r:
            return None
        try:
            return os.read(fd, 1)
        except OSError:
            return None

    def _decode_utf8(self, first: bytes) -> str:
        b0 = first[0]
        if b0 < 0x80:
            return first.decode("ascii")
        if (b0 & 0xE0) == 0xC0:
            extra = 1
        elif (b0 & 0xF0) == 0xE0:
            extra = 2
        elif (b0 & 0xF8) == 0xF0:
            extra = 3
        else:
            return first.decode("latin-1")
        buf = first
        for _ in range(extra):
            nb = self._read_byte(timeout=0.05)
            if nb is None:
                break
            buf += nb
        try:
            return buf.decode("utf-8")
        except UnicodeDecodeError:
            return buf.decode("latin-1")

    def _read_escape_sequence(self) -> bytes:
        # ESC alone (short timeout): report as ESC
        b2 = self._read_byte(timeout=0.05)
        if b2 is None:
            return b"\x1b"
        if b2 == b"[":
            # CSI sequence -- read until a completion byte (letter or '~')
            seq = b"[" + b""
            while True:
                b3 = self._read_byte(timeout=0.05)
                if b3 is None:
                    break
                seq += b3
                if b3.isalpha() or b3 == b"~":
                    break
            return b"\x1b" + seq
        if b2 == b"O":
            # SS3 sequence -- one more byte
            b3 = self._read_byte(timeout=0.05)
            return b"\x1bO" + (b3 if b3 else b"")
        # ESC + char = Alt + char
        return b"\x1b" + b2

    def _loop(self) -> None:
        while not self._stop:
            first = self._read_byte(timeout=0.1)
            if first is None:
                continue
            self._handle_bytes(first)

    def _handle_bytes(self, first: bytes) -> None:
        if first == b"\x1b":
            seq = self._read_escape_sequence()
            self._handle_escape(seq)
            return

        ch = self._decode_utf8(first)
        code = ord(ch[0]) if ch else 0

        # Control characters: 0x01-0x1a => Ctrl+A through Ctrl+Z
        if 1 <= code <= 26:
            letter = chr(ord("a") + code - 1)
            self._emit_combo(Key.ctrl, KeyCode.from_char(letter))
            if code == 3:  # Ctrl+C also exits
                self._stop = True
            return

        # Backspace (DEL or BS)
        if code in (8, 127):
            self._emit_key(Key.backspace)
            return

        if code == 9:
            self._emit_key(Key.tab)
            return
        if code in (10, 13):
            self._emit_key(Key.enter)
            return
        if code == 32:
            self._emit_key(Key.space)
            return

        # Normal printable character
        self._emit_key(KeyCode.from_char(ch))

    def _handle_escape(self, seq: bytes) -> None:
        if seq in ESCAPE_SEQUENCES:
            key_name = ESCAPE_SEQUENCES[seq]
            self._emit_key(getattr(Key, key_name))
            return

        # ESC + single printable char => Alt + char
        if len(seq) == 2 and seq[0] == 0x1B:
            try:
                ch = seq[1:2].decode("utf-8")
            except UnicodeDecodeError:
                return
            if ch.isprintable():
                self._emit_combo(Key.alt, KeyCode.from_char(ch))
                return

        if seq == b"\x1b":
            self._emit_key(Key.esc)
            return

        logging.debug(f"unhandled terminal escape sequence: {seq!r}")


# ######### ###### ######### ##########
# ######### Global Constants ##########
# ######### ###### ######### ##########

LOCKED_IN_GARBAGE_COLLECTION_LIMIT: int = 5

MODIFIER_KEYS: list[Any] = [
    Key.alt,
    Key.alt_r,
    Key.alt_l,
    Key.cmd,
    Key.cmd_r,
    Key.cmd_l,
    Key.ctrl,
    Key.ctrl_r,
    Key.ctrl_l,
    Key.shift,
    Key.shift_r,
    Key.shift_l,
]

IGNORED_KEYS: list[Any] = []

REMAP: dict[Any, Any] = {
    Key.alt_r: Key.alt,
    Key.alt_l: Key.alt,
    Key.ctrl_r: Key.ctrl,
    Key.ctrl_l: Key.ctrl,
    Key.cmd_r: Key.cmd,
    Key.cmd_l: Key.cmd,
    Key.shift_r: Key.shift,
    Key.shift_l: Key.shift,
}

SHIFTED_KEY_EQUIVALENTS: dict[str, str] = {
    "`": "~",
    "1": "!",
    "2": "@",
    "3": "#",
    "4": "$",
    "5": "%",
    "6": "^",
    "7": "&",
    "8": "*",
    "9": "(",
    "0": ")",
    "-": "_",
    "=": "+",
    "[": "{",
    "]": "}",
    "\\": "|",
    ";": ":",
    "'": '"',
    ",": "<",
    ".": ">",
    "/": "?",
}

KEY_COUNTS_AGG_TABLE_SQL: str = """
  CREATE TABLE IF NOT EXISTS key_counts_agg (
    bucket_utc TEXT NOT NULL,
    key_code TEXT NOT NULL,
    count INTEGER NOT NULL,
    PRIMARY KEY (bucket_utc, key_code)
  ) WITHOUT ROWID
"""

BIGRAM_COUNTS_AGG_TABLE_SQL: str = """
  CREATE TABLE IF NOT EXISTS bigram_counts_agg (
    bucket_utc TEXT NOT NULL,
    key1 TEXT NOT NULL,
    key2 TEXT NOT NULL,
    count INTEGER NOT NULL,
    PRIMARY KEY (bucket_utc, key1, key2)
  ) WITHOUT ROWID
"""

TRIGRAM_COUNTS_AGG_TABLE_SQL: str = """
  CREATE TABLE IF NOT EXISTS trigram_counts_agg (
    bucket_utc TEXT NOT NULL,
    key1 TEXT NOT NULL,
    key2 TEXT NOT NULL,
    key3 TEXT NOT NULL,
    count INTEGER NOT NULL,
    PRIMARY KEY (bucket_utc, key1, key2, key3)
  ) WITHOUT ROWID
"""

INSERT_KEY_COUNT_SQL: str = (
    "INSERT INTO key_counts_agg (bucket_utc, key_code, count) VALUES (?, ?, 1) "
    "ON CONFLICT(bucket_utc, key_code) DO UPDATE SET count = count + 1"
)

INSERT_BIGRAM_COUNT_SQL: str = (
    "INSERT INTO bigram_counts_agg (bucket_utc, key1, key2, count) "
    "VALUES (?, ?, ?, 1) "
    "ON CONFLICT(bucket_utc, key1, key2) DO UPDATE SET count = count + 1"
)

INSERT_TRIGRAM_COUNT_SQL: str = (
    "INSERT INTO trigram_counts_agg (bucket_utc, key1, key2, key3, count) "
    "VALUES (?, ?, ?, ?, 1) "
    "ON CONFLICT(bucket_utc, key1, key2, key3) DO UPDATE SET count = count + 1"
)

KEY_COUNTS_VIEW_SQL: str = """
  CREATE VIEW IF NOT EXISTS key_counts AS
  WITH frequencies AS (
      SELECT key_code, SUM(count) AS count,
          (SUM(count) * 1.0) / (SELECT SUM(count) FROM key_counts_agg)
              AS frequency
      FROM key_counts_agg
      GROUP BY key_code
  )
  SELECT *, SUM(frequency) OVER (
      ORDER BY frequency DESC ROWS UNBOUNDED PRECEDING
  ) AS cumulative_frequency
  FROM frequencies
  ORDER BY frequency DESC, key_code
"""

BIGRAM_COUNTS_VIEW_SQL: str = """
  CREATE VIEW IF NOT EXISTS bigram_counts AS
  WITH bigram_totals AS (
      SELECT key1 || ' ' || key2 AS bigram, SUM(count) AS count
      FROM bigram_counts_agg
      GROUP BY key1, key2
  )
  , bigram_frequencies AS (
      SELECT bigram, count,
          (1.0 * count) / (SELECT SUM(count) FROM bigram_totals) AS frequency
      FROM bigram_totals
  )
  SELECT *, SUM(frequency) OVER (
      ORDER BY frequency DESC ROWS UNBOUNDED PRECEDING
  ) AS cumulative_frequency
  FROM bigram_frequencies
  ORDER BY cumulative_frequency, count DESC, bigram
"""

TRIGRAM_COUNTS_VIEW_SQL: str = """
  CREATE VIEW IF NOT EXISTS trigram_counts AS
  WITH trigram_totals AS (
      SELECT key1 || ' ' || key2 || ' ' || key3 AS trigram, SUM(count) AS count
      FROM trigram_counts_agg
      GROUP BY key1, key2, key3
  )
  , trigram_frequencies AS (
      SELECT trigram, count,
          (1.0 * count) / (SELECT SUM(count) FROM trigram_totals) AS frequency
      FROM trigram_totals
  )
  SELECT *, SUM(frequency) OVER (
      ORDER BY frequency DESC ROWS UNBOUNDED PRECEDING
  ) AS cumulative_frequency
  FROM trigram_frequencies
  ORDER BY cumulative_frequency, count DESC, trigram
"""


@dataclass
class Config:
    send_counts_to_sqlite: bool = DEFAULT_SEND_COUNTS_TO_SQLITE
    send_raw_events_to_sqlite: bool = DEFAULT_SEND_RAW_EVENTS_TO_SQLITE
    send_trigram_counts: bool = DEFAULT_SEND_TRIGRAM_COUNTS
    send_all_events_to_sqlite: bool = DEFAULT_SEND_ALL_EVENTS_TO_SQLITE
    send_logs_to_file: bool = DEFAULT_SEND_LOGS_TO_FILE
    timestamp_file_logs: bool = DEFAULT_TIMESTAMP_FILE_LOGS
    echo_keys_to_stdout: bool = DEFAULT_ECHO_KEYS_TO_STDOUT
    debug: bool = DEFAULT_DEBUG
    log_physical_keys: bool = DEFAULT_LOG_PHYSICAL_KEYS
    distinguish_modifier_sides: bool = DEFAULT_DISTINGUISH_MODIFIER_SIDES
    log_file_name: str = DEFAULT_LOG_FILE_NAME
    sqlite_file_name: str = DEFAULT_SQLITE_FILE_NAME
    enable_sqlite_wal: bool = DEFAULT_ENABLE_SQLITE_WAL
    bucket_interval_seconds: int = DEFAULT_BUCKET_MINUTES * 60

    @property
    def uses_sqlite(self) -> bool:
        return self.send_counts_to_sqlite or self.send_raw_events_to_sqlite or self.send_all_events_to_sqlite


def build_parser():
    parser = argparse.ArgumentParser(
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
        description=("Track your own key usage locally from the terminal. Captures what you type into this terminal."),
    )
    parser.add_argument(
        "--sqlite",
        dest="send_logs_to_sqlite",
        action="store_true",
        help="use the SQLite database (master switch for all DB sinks)",
    )
    parser.add_argument(
        "--no-sqlite", dest="send_logs_to_sqlite", action="store_false", help="disable the SQLite database entirely"
    )
    parser.add_argument(
        "--counts",
        dest="send_counts_to_sqlite",
        action="store_true",
        help="write aggregate key/bigram counts bucketed by time (default: follows --sqlite)",
    )
    parser.add_argument(
        "--no-counts", dest="send_counts_to_sqlite", action="store_false", help="disable the aggregate count tables"
    )
    parser.add_argument(
        "--raw-events",
        dest="send_raw_events_to_sqlite",
        action="store_true",
        help="also store exact per-keystroke rows in key_log (less private; off by default)",
    )
    parser.add_argument(
        "--no-raw-events",
        dest="send_raw_events_to_sqlite",
        action="store_false",
        help="disable the exact per-keystroke key_log table",
    )
    parser.add_argument(
        "--trigrams",
        dest="send_trigram_counts",
        action="store_true",
        help="also aggregate trigram counts (off by default; increases reconstruction risk)",
    )
    parser.add_argument(
        "--no-trigrams", dest="send_trigram_counts", action="store_false", help="disable trigram aggregation"
    )
    parser.add_argument(
        "--bucket-minutes",
        dest="bucket_minutes",
        type=int,
        default=DEFAULT_BUCKET_MINUTES,
        help="size in minutes of the aggregation time bucket",
    )
    parser.add_argument(
        "--file", dest="send_logs_to_file", action="store_true", help="write captured keys to a plaintext log file"
    )
    parser.add_argument(
        "--no-file", dest="send_logs_to_file", action="store_false", help="disable the plaintext log file"
    )
    parser.add_argument(
        "--full-events",
        dest="send_all_events_to_sqlite",
        action="store_true",
        help="record every key up/down event in the SQLite full_key_log table",
    )
    parser.add_argument(
        "--no-full-events",
        dest="send_all_events_to_sqlite",
        action="store_false",
        help="disable the SQLite full event log table",
    )
    parser.add_argument(
        "--file-timestamps", action="store_true", help="prepend UTC timestamps to plaintext log file entries"
    )
    parser.add_argument(
        "--no-file-timestamps",
        dest="file_timestamps",
        action="store_false",
        help="write plaintext log file entries without timestamps",
    )
    parser.add_argument(
        "--physical-keys",
        action="store_true",
        help="log the physical key plus modifiers instead of the resulting character",
    )
    parser.add_argument(
        "--modifier-sides", action="store_true", help="keep left/right modifier keys distinct instead of remapping them"
    )
    parser.add_argument("--debug", action="store_true", help="show internal debug logging without implying key echo")
    parser.add_argument("--stdout", action="store_true", help="echo captured keys to stdout while logging")
    parser.add_argument("--sqlite-file", default=DEFAULT_SQLITE_FILE_NAME, help="path to the SQLite database file")
    parser.add_argument("--log-file", default=DEFAULT_LOG_FILE_NAME, help="path to the plaintext log file")
    parser.add_argument(
        "--wal", dest="enable_sqlite_wal", action="store_true", help="enable SQLite write-ahead logging"
    )
    parser.add_argument(
        "--no-wal", dest="enable_sqlite_wal", action="store_false", help="disable SQLite write-ahead logging"
    )
    parser.set_defaults(
        send_logs_to_sqlite=DEFAULT_SEND_LOGS_TO_SQLITE,
        send_counts_to_sqlite=None,
        send_raw_events_to_sqlite=DEFAULT_SEND_RAW_EVENTS_TO_SQLITE,
        send_trigram_counts=DEFAULT_SEND_TRIGRAM_COUNTS,
        send_logs_to_file=DEFAULT_SEND_LOGS_TO_FILE,
        send_all_events_to_sqlite=DEFAULT_SEND_ALL_EVENTS_TO_SQLITE,
        file_timestamps=DEFAULT_TIMESTAMP_FILE_LOGS,
        enable_sqlite_wal=DEFAULT_ENABLE_SQLITE_WAL,
    )
    return parser


def parse_args(argv: list[str] | None = None) -> Config:
    parser = build_parser()
    args = parser.parse_args(argv)

    send_counts = args.send_counts_to_sqlite
    if send_counts is None:
        send_counts = args.send_logs_to_sqlite

    if args.bucket_minutes <= 0:
        parser.error("--bucket-minutes must be a positive integer")

    db_sinks_on = send_counts or args.send_raw_events_to_sqlite or args.send_all_events_to_sqlite
    if db_sinks_on and not args.send_logs_to_sqlite:
        parser.error("count/raw-event/full-event logging requires SQLite; remove --no-sqlite")

    if args.send_trigram_counts and not send_counts:
        parser.error("--trigrams requires count aggregation; enable counts")

    if not (db_sinks_on or args.send_logs_to_file or args.stdout):
        parser.error("no output sink enabled; enable counts, --raw-events, --full-events, --file, or --stdout")

    return Config(
        send_counts_to_sqlite=send_counts,
        send_raw_events_to_sqlite=args.send_raw_events_to_sqlite,
        send_trigram_counts=args.send_trigram_counts,
        send_all_events_to_sqlite=args.send_all_events_to_sqlite,
        send_logs_to_file=args.send_logs_to_file,
        timestamp_file_logs=args.file_timestamps,
        echo_keys_to_stdout=args.stdout,
        debug=args.debug,
        log_physical_keys=args.physical_keys,
        distinguish_modifier_sides=args.modifier_sides,
        log_file_name=args.log_file,
        sqlite_file_name=args.sqlite_file,
        enable_sqlite_wal=args.enable_sqlite_wal,
        bucket_interval_seconds=args.bucket_minutes * 60,
    )


def key_is_a_symbol(key: str) -> bool:
    return str(key)[0:4] != "Key."


def canonicalize_key(key: str, distinguish_modifier_sides: bool = False) -> str:
    if distinguish_modifier_sides:
        return key
    if key in REMAP:
        return REMAP[key]
    return key


def canonicalized_modifiers(modifiers_down: Iterable[Any]):
    return {canonicalize_key(modifier) for modifier in modifiers_down}


def key_to_str(key: str) -> str:
    s = str(key)
    if not key_is_a_symbol(key):
        s = f"<{s[4:]}>"
    else:
        s = s.encode("latin-1", "backslashreplace").decode("unicode-escape")
        s = s[1:-1]
    return s


def normalize_ctrl_character(key: str, modifiers_down: Any):
    if Key.ctrl not in canonicalized_modifiers(modifiers_down):
        return key

    key_str = key_to_str(key)
    if len(key_str) != 1:
        return key

    codepoint = ord(key_str)
    if codepoint < 1 or codepoint > 26:
        return key

    return KeyCode.from_char(chr(ord("a") + codepoint - 1))


def normalize_shifted_key_for_physical_logging(key: str, modifiers_down: Any):
    if Key.shift not in canonicalized_modifiers(modifiers_down):
        return key

    key_str = key_to_str(key)
    if len(key_str) != 1:
        return key

    if key_str.isalpha():
        return KeyCode.from_char(key_str.lower())

    for unshifted, shifted in SHIFTED_KEY_EQUIVALENTS.items():
        if key_str == shifted:
            return KeyCode.from_char(unshifted)

    return key


def format_logged_key(key: str, modifiers_down: Any, log_physical_keys: Any, distinguish_modifier_sides: bool = False):
    normalized_key = normalize_ctrl_character(canonicalize_key(key, distinguish_modifier_sides), modifiers_down)
    if log_physical_keys:
        normalized_key = normalize_shifted_key_for_physical_logging(normalized_key, modifiers_down)
    return key_to_str(normalized_key)


def equivalent_shifted_keys(key: str):
    key_str = key_to_str(key)
    if len(key_str) != 1:
        return set()

    equivalents = set()
    if key_str.isalpha():
        equivalents.add(key_str.swapcase())

    shifted_pair = SHIFTED_KEY_EQUIVALENTS.get(key_str)
    if shifted_pair is not None:
        equivalents.add(shifted_pair)

    for unshifted, shifted in SHIFTED_KEY_EQUIVALENTS.items():
        if key_str == shifted:
            equivalents.add(unshifted)

    return equivalents


def bucket_label(dt: str, interval_seconds: int = 600):
    epoch = int(dt.replace(tzinfo=timezone.utc).timestamp())
    floored = epoch - (epoch % interval_seconds)
    return datetime.fromtimestamp(floored, timezone.utc).replace(tzinfo=None).isoformat()


class KeyLoggerApp:
    def __init__(self, config: Config) -> None:
        self.config = config
        self.keys_currently_down: list[Any] = []
        self.pending_sqlite_writes = 0
        self.last_sqlite_commit_time = None
        self.db_connection = None
        self.db_cursor = None
        self._close_registered = False
        self.previous_logged_entry = None
        self.previous_logged_monotonic = None
        self.previous_logged_bucket = None
        self.second_previous_logged_entry = None

    def get_file_mode(self, path: str):
        return stat.S_IMODE(os.stat(path).st_mode)

    def ensure_owner_only_permissions(self, path: str) -> None:
        if not os.path.exists(path):
            return
        current_mode = self.get_file_mode(path)
        if current_mode != OWNER_ONLY_FILE_MODE:
            logging.warning(
                f"tightening file permissions for {path}: {oct(current_mode)} -> {oct(OWNER_ONLY_FILE_MODE)}"
            )
            os.chmod(path, OWNER_ONLY_FILE_MODE)

    def ensure_sqlite_files_are_owner_only(self) -> None:
        for path in [
            self.config.sqlite_file_name,
            f"{self.config.sqlite_file_name}-journal",
            f"{self.config.sqlite_file_name}-wal",
            f"{self.config.sqlite_file_name}-shm",
        ]:
            self.ensure_owner_only_permissions(path)

    def open_owner_only_log_file(self, path: str):
        fd = os.open(path, os.O_APPEND | os.O_CREAT | os.O_WRONLY, OWNER_ONLY_FILE_MODE)
        self.ensure_owner_only_permissions(path)
        return os.fdopen(fd, "a")

    def commit_sqlite_if_needed(self, force: bool = False) -> None:
        if not self.config.uses_sqlite or self.pending_sqlite_writes == 0:
            return
        elapsed_since_last_commit = time.monotonic() - self.last_sqlite_commit_time
        should_commit = force
        should_commit = should_commit or (self.pending_sqlite_writes >= SQLITE_COMMIT_EVERY_N_EVENTS)
        should_commit = should_commit or (elapsed_since_last_commit >= SQLITE_COMMIT_EVERY_SECONDS)
        if not should_commit:
            return
        self.db_connection.commit()
        self.ensure_sqlite_files_are_owner_only()
        logging.debug(f"committed SQLite writes: {self.pending_sqlite_writes} pending rows flushed")
        self.pending_sqlite_writes = 0
        self.last_sqlite_commit_time = time.monotonic()

    def note_pending_sqlite_write(self) -> None:
        self.pending_sqlite_writes += 1
        self.commit_sqlite_if_needed()

    def close_sqlite_connection(self) -> None:
        if self.db_connection is None:
            return
        self.commit_sqlite_if_needed(force=True)
        self.db_connection.close()
        self.db_connection = None
        self.db_cursor = None

    def reconcile_shift_mismatch(self, key: str) -> bool:
        for equivalent_key_str in equivalent_shifted_keys(key):
            equivalent_key = KeyCode.from_char(equivalent_key_str)
            if equivalent_key in self.keys_currently_down:
                self.keys_currently_down.remove(equivalent_key)
                logging.debug(
                    "reconciled shifted key mismatch: "
                    f"{key_to_str(equivalent_key)} cleared by {key_to_str(key)} up event"
                )
                return True
        return False

    def prepare_sqlite_file(self) -> None:
        if not os.path.exists(self.config.sqlite_file_name):
            with self.open_owner_only_log_file(self.config.sqlite_file_name):
                pass

    def open_sqlite_connection(self) -> None:
        self.db_connection = sqlite3.connect(
            self.config.sqlite_file_name,
            check_same_thread=False,
        )
        self.ensure_sqlite_files_are_owner_only()
        self.db_cursor = self.db_connection.cursor()
        self.pending_sqlite_writes = 0
        self.last_sqlite_commit_time = time.monotonic()
        if not self._close_registered:
            atexit.register(self.close_sqlite_connection)
            self._close_registered = True
        logging.debug("SQLite connection and cursor created")

    def configure_sqlite_journal_mode(self) -> None:
        if not self.config.enable_sqlite_wal:
            return
        self.db_cursor.execute("PRAGMA journal_mode=WAL")
        self.ensure_sqlite_files_are_owner_only()
        logging.info("SQLite WAL mode enabled")

    def create_sqlite_tables(self) -> None:
        if self.config.send_counts_to_sqlite:
            self.db_cursor.execute(KEY_COUNTS_AGG_TABLE_SQL)
            self.db_cursor.execute(BIGRAM_COUNTS_AGG_TABLE_SQL)
            if self.config.send_trigram_counts:
                self.db_cursor.execute(TRIGRAM_COUNTS_AGG_TABLE_SQL)
        if self.config.send_raw_events_to_sqlite:
            self.db_cursor.execute("""
              CREATE TABLE IF NOT EXISTS key_log
              (time_utc TEXT, key_code TEXT)
            """)
        if self.config.send_all_events_to_sqlite:
            self.db_cursor.execute("""
              CREATE TABLE IF NOT EXISTS full_key_log
              (time_utc TEXT, key_code TEXT, event_type TEXT)
            """)

    def sqlite_table_exists(self, name: str) -> bool:
        self.db_cursor.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,))
        return self.db_cursor.fetchone() is not None

    def warn_about_legacy_sensitive_tables(self) -> None:
        legacy_tables = (
            (
                "key_log",
                self.config.send_raw_events_to_sqlite,
                "exact per-keystroke rows; the exact typed sequence is recoverable",
            ),
            ("full_key_log", self.config.send_all_events_to_sqlite, "exact key up/down events with timestamps"),
            (
                "trigram_counts_agg",
                self.config.send_trigram_counts,
                "trigram counts, a higher reconstruction risk than the default bigrams",
            ),
        )
        for name, intentional, what_it_leaks in legacy_tables:
            if intentional or not self.sqlite_table_exists(name):
                continue
            logging.warning(
                f"legacy '{name}' table ({what_it_leaks}) found in "
                f"{self.config.sqlite_file_name}; it is not migrated and stays on "
                f'disk. Run "DROP TABLE {name};" against the file to remove it.'
            )

    def create_sqlite_views(self) -> None:
        if not self.config.send_counts_to_sqlite:
            return
        self.db_cursor.execute("DROP VIEW IF EXISTS key_counts")
        self.db_cursor.execute(KEY_COUNTS_VIEW_SQL)
        self.db_cursor.execute("DROP VIEW IF EXISTS bigram_counts")
        self.db_cursor.execute(BIGRAM_COUNTS_VIEW_SQL)
        self.db_cursor.execute("DROP VIEW IF EXISTS trigram_counts")
        if self.config.send_trigram_counts:
            self.db_cursor.execute(TRIGRAM_COUNTS_VIEW_SQL)

    def finish_sqlite_setup(self) -> None:
        self.db_connection.commit()
        self.ensure_sqlite_files_are_owner_only()
        self.last_sqlite_commit_time = time.monotonic()
        logging.info(f"SQLite database set up: {self.config.sqlite_file_name}")

    def setup_sqlite_database(self) -> None:
        if self.config.send_counts_to_sqlite and sqlite3.sqlite_version_info < MINIMUM_SQLITE_VERSION_FOR_UPSERT:
            raise SystemExit(
                f"SQLite {sqlite3.sqlite_version} is too old for count aggregation; "
                "need >= 3.24.0 for UPSERT. Upgrade Python/SQLite, or run with "
                "--no-counts --raw-events for the exact-sequence log instead."
            )
        self.prepare_sqlite_file()
        self.open_sqlite_connection()
        self.warn_about_legacy_sensitive_tables()
        self.configure_sqlite_journal_mode()
        self.create_sqlite_tables()
        self.create_sqlite_views()
        self.finish_sqlite_setup()

    def log(self, key: Any) -> None:
        modifiers_down = [
            canonicalize_key(k, self.config.distinguish_modifier_sides)
            for k in self.keys_currently_down
            if k in MODIFIER_KEYS
        ]
        modifiers_down = list(dict.fromkeys(modifiers_down))
        if (
            not self.config.log_physical_keys
            and list(set([Key.shift if k in [Key.shift, Key.shift_l, Key.shift_r] else k for k in modifiers_down]))
            == [Key.shift]
            and key_is_a_symbol(key)
        ):
            modifiers_down = []
        log_entry = " + ".join(
            sorted([key_to_str(k) for k in modifiers_down])
            + [
                format_logged_key(
                    key, modifiers_down, self.config.log_physical_keys, self.config.distinguish_modifier_sides
                )
            ]
        )
        if self.config.echo_keys_to_stdout:
            logging.info(f"key: {log_entry}")

        now_dt = datetime.now(timezone.utc)
        timestamp_utc = now_dt.replace(tzinfo=None).isoformat()

        if self.config.send_counts_to_sqlite:
            bucket = bucket_label(now_dt, self.config.bucket_interval_seconds)
            self.record_unigram_count(bucket, log_entry)
            self.update_ngram_chain(bucket, log_entry, time.monotonic())

        if self.config.send_raw_events_to_sqlite:
            row_values = (timestamp_utc, log_entry)
            self.db_cursor.execute("INSERT INTO key_log VALUES (?, ?)", row_values)
            self.note_pending_sqlite_write()
            logging.debug(f"logged to SQLite:key_log {row_values}")

        if self.config.send_logs_to_file:
            with self.open_owner_only_log_file(self.config.log_file_name) as log_file:
                file_entry = log_entry
                if self.config.timestamp_file_logs:
                    file_entry = f"{timestamp_utc},{log_entry}"
                log_file.write(f"{file_entry}\n")
                logging.debug(f"logged to file: {log_entry}")

    def record_unigram_count(self, bucket: Any, key_str: str) -> None:
        self.db_cursor.execute(INSERT_KEY_COUNT_SQL, (bucket, key_str))
        self.note_pending_sqlite_write()

    def record_bigram_count(self, bucket: Any, key1: Any, key2: Any) -> None:
        self.db_cursor.execute(INSERT_BIGRAM_COUNT_SQL, (bucket, key1, key2))
        self.note_pending_sqlite_write()

    def record_trigram_count(self, bucket: Any, key1: Any, key2: Any, key3: Any) -> None:
        self.db_cursor.execute(INSERT_TRIGRAM_COUNT_SQL, (bucket, key1, key2, key3))
        self.note_pending_sqlite_write()

    def update_ngram_chain(self, bucket: Any, log_entry: str, now_monotonic: Any) -> None:
        current_is_plain = " + " not in log_entry
        bigram_emitted = False
        if (
            current_is_plain
            and self.previous_logged_entry is not None
            and (now_monotonic - self.previous_logged_monotonic) <= BIGRAM_IDLE_RESET_SECONDS
            and bucket == self.previous_logged_bucket
        ):
            self.record_bigram_count(bucket, self.previous_logged_entry, log_entry)
            bigram_emitted = True
            if self.config.send_trigram_counts and self.second_previous_logged_entry is not None:
                self.record_trigram_count(
                    bucket, self.second_previous_logged_entry, self.previous_logged_entry, log_entry
                )

        if current_is_plain:
            self.second_previous_logged_entry = self.previous_logged_entry if bigram_emitted else None
            self.previous_logged_entry = log_entry
            self.previous_logged_monotonic = now_monotonic
            self.previous_logged_bucket = bucket
        else:
            self.second_previous_logged_entry = None
            self.previous_logged_entry = None
            self.previous_logged_monotonic = None
            self.previous_logged_bucket = None

    def full_log(self, key: Any, event: Any) -> None:
        if self.config.send_all_events_to_sqlite:
            row_values = (
                datetime.now(timezone.utc).replace(tzinfo=None).isoformat(),
                key_to_str(canonicalize_key(key, self.config.distinguish_modifier_sides)),
                event,
            )
            self.db_cursor.execute("INSERT INTO full_key_log VALUES (?, ?, ?)", row_values)
            self.note_pending_sqlite_write()
            logging.debug(f"logged to SQLite:full_key_log {row_values}")

    def key_down(self, key: Any) -> None:
        if self.config.send_all_events_to_sqlite:
            self.full_log(key, "DOWN")
        if key in self.keys_currently_down:
            return
        self.keys_currently_down.append(key)
        logging.debug(f"key down : {key_to_str(key)} : {[key_to_str(k) for k in self.keys_currently_down]}")
        if key not in MODIFIER_KEYS:
            self.log(key)

    def key_up(self, key: Any) -> None:
        if self.config.send_all_events_to_sqlite:
            self.full_log(key, "UP")
        try:
            self.keys_currently_down.remove(key)
        except ValueError:
            if self.reconcile_shift_mismatch(key):
                pass
            else:
                logging.warning(f"{key_to_str(key)} up event without a paired down event")
            if len(self.keys_currently_down) >= LOCKED_IN_GARBAGE_COLLECTION_LIMIT:
                logging.debug("key-down count is above locked-in limit")
                number_of_modifiers_down = len([k for k in self.keys_currently_down if k in MODIFIER_KEYS])
                if number_of_modifiers_down == 0:
                    logging.debug(f"clearing locked-in keys-down: {[key_to_str(k) for k in self.keys_currently_down]}")
                    self.keys_currently_down = []
        logging.debug(f"key up  : {key_to_str(key)} : {[key_to_str(k) for k in self.keys_currently_down]}")

    def preprocess(self, key: Any, handler: Callable[..., Any]):
        canonical_key = canonicalize_key(key, self.config.distinguish_modifier_sides)
        if canonical_key != key:
            logging.debug(f"remapped key {key_to_str(key)} -> {key_to_str(canonical_key)}")
        if canonical_key in IGNORED_KEYS:
            logging.debug(f"ignoring key: {key_to_str(canonical_key)}")
            return
        return handler(key)

    def run(self) -> None:
        if self.config.debug:
            logging.getLogger().setLevel(logging.DEBUG)

        logging.info("getting set up")
        logging.info(
            "effective config: "
            f"counts={'on' if self.config.send_counts_to_sqlite else 'off'}, "
            f"bucket_minutes={self.config.bucket_interval_seconds // 60}, "
            f"trigrams={'on' if self.config.send_trigram_counts else 'off'}, "
            f"raw_events={'on' if self.config.send_raw_events_to_sqlite else 'off'}, "
            f"full_events={'on' if self.config.send_all_events_to_sqlite else 'off'}, "
            f"file={'on' if self.config.send_logs_to_file else 'off'}, "
            f"file_timestamps={'on' if self.config.timestamp_file_logs else 'off'}, "
            f"debug={'on' if self.config.debug else 'off'}, "
            f"physical_keys={'on' if self.config.log_physical_keys else 'off'}, "
            f"modifier_sides={'on' if self.config.distinguish_modifier_sides else 'off'}, "
            f"stdout={'on' if self.config.echo_keys_to_stdout else 'off'}, "
            f"wal={'on' if self.config.enable_sqlite_wal else 'off'}"
        )
        logging.info(f"output paths: sqlite={self.config.sqlite_file_name}, file={self.config.log_file_name}")
        if self.config.uses_sqlite:
            self.setup_sqlite_database()

        with TerminalListener(
            on_press=(lambda key: self.preprocess(key, self.key_down)),
            on_release=(lambda key: self.preprocess(key, self.key_up)),
        ) as listener:
            logging.info("starting to listen for terminal input (Ctrl+C to exit)")
            listener.join()


def main(argv: list[str] | None = None) -> None:
    config = parse_args(argv)
    app = KeyLoggerApp(config)
    app.run()


if __name__ == "__main__":
    raise SystemExit(main())
