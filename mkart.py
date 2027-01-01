#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement an interactive text-art generator that renders typed English or Arabic text as five-row block-character ASCII art.

## Goal
A small Termux REPL: the user types a line, the tool detects whether it is Arabic or Latin script, and prints the text as large banner art built from full-block characters (U+2588) and spaces, five rows per input line. Stdlib-only, no command-line arguments.

## Interface
Functions (module-level, dynamically typed):
- create_english_style_art(word) -> list[str]: returns exactly 5 output rows for a non-empty word, [] for an empty or falsy word.
- create_arabic_style_art(word) -> list[str]: same shape for Arabic input, [] when empty.
- detect_script(text) -> str: "arabic" as soon as any character is in the Arabic letter set (alef through ya including hamza forms: alef, ba, ta, tha, jim, ha, kha, dal, dhal, ra, zay, sin, shin, sad, dad, emphatic ta, za, ain, ghain, fa, qaf, kaf, lam, mim, nun, ha, waw, ya, plus hamza, alef-with-madda, alef-with-hamza-above, alef-with-hamza-below, teh-marbuta and alef-maksura), otherwise "english".
- main() -> REPL entry; guarded by if __name__ == "__main__": raise SystemExit(main()).

## Behavior & Invariants
Glyph model: each supported character maps to a list of 5 row strings (a 5-row bitmap; rows are mostly 5 characters wide, a few punctuation glyphs 4). Rendering concatenates, for each of the 5 rows, the corresponding row fragment of every character in order, with no separator between characters.
English glyph coverage (create_english_style_art): A-Z, a-z, digits 0-9, and the punctuation and symbols space period comma exclamation question hyphen underscore plus equals slash backslash colon semicolon parentheses brackets braces double-quote single-quote at hash dollar percent caret ampersand asterisk. A character present in the table is used directly; otherwise its uppercase form is tried (lowercase letters may fall back to capital glyphs); still-unknown characters render as 5 spaces.
Arabic coverage (create_arabic_style_art): the Arabic letters listed in detect_script plus space; no case fallback; unknown characters become 5 spaces.
REPL behavior: banner lines (title "Text Art Generator (English & Arabic)", a line of 40 equals signs, the prompt "Enter text to convert to art", an available-commands listing mentioning quit, clear, and both scripts). Loop: prompt "Enter text: " and strip the input. Case-insensitive quit, exit or q prints "Goodbye!" and exits the loop. The literal word clear runs the platform clear command via os.system (cls on Windows, clear elsewhere) and re-prompts. Empty input prints "Please enter some text." and re-prompts. Otherwise detect the script, render with the matching function, and print: a blank line, "{Arabic|English} Text Art:", a 40-equals line, each art row indented by two spaces, another 40-equals line, then a blank line.
No file I/O, no network, no arguments; the only import is os.

## Constraints
Stdlib only: os. No argparse - the tool is purely interactive. Keep the two separate glyph tables (English and Arabic) as data local to their functions, the 5-row rendering loop, and the uppercase-fallback rule for English. Shebang: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations required; main guarded.

## Spec Gaps
The exact per-glyph bitmaps (which cells of each 5-row grid are filled for every letter and symbol) are design data not fully specified here. The implementer must supply a coherent block-style glyph set covering every listed character such that all rows of a glyph have equal width (mostly 5, some punctuation 4) and the rendering rules above hold; any reasonable 5-row block font is acceptable provided coverage, fallback and output framing match.
"""

from __future__ import annotations
import os


def create_english_style_art(word):
    letter_art = {
        "A": [" ███ ", "█   █", "█████", "█   █", "█   █"],
        "B": ["████ ", "█   █", "████ ", "█   █", "████ "],
        "C": [" ████", "█    ", "█    ", "█    ", " ████"],
        "D": ["████ ", "█   █", "█   █", "█   █", "████ "],
        "E": ["█████", "█    ", "████ ", "█    ", "█████"],
        "F": ["█████", "█    ", "████ ", "█    ", "█    "],
        "G": [" ████", "█    ", "█  ██", "█   █", " ████"],
        "H": ["█   █", "█   █", "█████", "█   █", "█   █"],
        "I": ["█████", "  █  ", "  █  ", "  █  ", "█████"],
        "J": ["█████", "   █ ", "   █ ", "█  █ ", " ██  "],
        "K": ["█   █", "█  █ ", "███  ", "█  █ ", "█   █"],
        "L": ["█    ", "█    ", "█    ", "█    ", "█████"],
        "M": ["█   █", "██ ██", "█ █ █", "█   █", "█   █"],
        "N": ["█   █", "██  █", "█ █ █", "█  ██", "█   █"],
        "O": [" ███ ", "█   █", "█   █", "█   █", " ███ "],
        "P": ["████ ", "█   █", "████ ", "█    ", "█    "],
        "Q": [" ███ ", "█   █", "█   █", "█  ██", " ████"],
        "R": ["████ ", "█   █", "████ ", "█  █ ", "█   █"],
        "S": [" ████", "█    ", " ███ ", "    █", "████ "],
        "T": ["█████", "  █  ", "  █  ", "  █  ", "  █  "],
        "U": ["█   █", "█   █", "█   █", "█   █", " ███ "],
        "V": ["█   █", "█   █", "█   █", " █ █ ", "  █  "],
        "W": ["█   █", "█   █", "█ █ █", "██ ██", "█   █"],
        "X": ["█   █", " █ █ ", "  █  ", " █ █ ", "█   █"],
        "Y": ["█   █", " █ █ ", "  █  ", "  █  ", "  █  "],
        "Z": ["█████", "   █ ", "  █  ", " █   ", "█████"],
        "a": ["     ", " ███ ", "█  █ ", "█  █ ", " ███ "],
        "b": ["█    ", "█    ", "████ ", "█   █", "████ "],
        "c": ["     ", " ███ ", "█    ", "█    ", " ███ "],
        "d": ["   █ ", "   █ ", " ███ ", "█  █ ", " ███ "],
        "e": ["     ", " ███ ", "████ ", "█    ", " ███ "],
        "f": ["  ██ ", " █   ", "████ ", " █   ", " █   "],
        "g": ["     ", " ███ ", "█  █ ", " ███ ", "   █ "],
        "h": ["█    ", "█    ", "████ ", "█   █", "█   █"],
        "i": [" █   ", "     ", "██   ", " █   ", "████ "],
        "j": ["   █ ", "     ", "   █ ", "   █ ", "██   "],
        "k": ["█    ", "█  █ ", "███  ", "█  █ ", "█   █"],
        "l": ["██   ", " █   ", " █   ", " █   ", "████ "],
        "m": ["     ", "████ ", "█ █ █", "█ █ █", "█   █"],
        "n": ["     ", "████ ", "█   █", "█   █", "█   █"],
        "o": ["     ", " ███ ", "█   █", "█   █", " ███ "],
        "p": ["     ", "████ ", "█   █", "████ ", "█    "],
        "q": ["     ", " ███ ", "█  █ ", " ███ ", "   █ "],
        "r": ["     ", "████ ", "█    ", "█    ", "█    "],
        "s": ["     ", " ███ ", "██   ", "  ██ ", "███  "],
        "t": [" █   ", "████ ", " █   ", " █   ", "  ██ "],
        "u": ["     ", "█   █", "█   █", "█   █", " ███ "],
        "v": ["     ", "█   █", "█   █", " █ █ ", "  █  "],
        "w": ["     ", "█   █", "█ █ █", "█ █ █", " █ █ "],
        "x": ["     ", "█   █", " █ █ ", " █ █ ", "█   █"],
        "y": ["     ", "█   █", " █ █ ", "  █  ", "██   "],
        "z": ["     ", "████ ", "  █  ", " █   ", "████ "],
        "0": [" ███ ", "█  ██", "█ █ █", "██  █", " ███ "],
        "1": ["  █  ", " ██  ", "  █  ", "  █  ", "█████"],
        "2": [" ███ ", "█   █", "  ██ ", " █   ", "█████"],
        "3": ["████ ", "    █", " ███ ", "    █", "████ "],
        "4": ["█  █ ", "█  █ ", "█████", "   █ ", "   █ "],
        "5": ["█████", "█    ", "████ ", "    █", "████ "],
        "6": [" ███ ", "█    ", "████ ", "█   █", " ███ "],
        "7": ["█████", "   █ ", "  █  ", " █   ", "█    "],
        "8": [" ███ ", "█   █", " ███ ", "█   █", " ███ "],
        "9": [" ███ ", "█   █", " ████", "    █", " ███ "],
        " ": ["     ", "     ", "     ", "     ", "     "],
        ".": ["     ", "     ", "     ", " ██  ", " ██  "],
        ",": ["     ", "     ", "     ", " ██  ", "█    "],
        "!": [" ██  ", " ██  ", " ██  ", "     ", " ██  "],
        "?": [" ███ ", "█   █", "  ██ ", "     ", "  █  "],
        "-": ["     ", "     ", "████ ", "     ", "     "],
        "_": ["     ", "     ", "     ", "     ", "█████"],
        "+": ["     ", "  █  ", "█████", "  █  ", "     "],
        "=": ["     ", "████ ", "     ", "████ ", "     "],
        "/": ["    █", "   █ ", "  █  ", " █   ", "█    "],
        "\\": ["█    ", " █   ", "  █  ", "   █ ", "    █"],
        ":": ["     ", " ██  ", "     ", " ██  ", "     "],
        ";": ["     ", " ██  ", "     ", " ██  ", "█    "],
        "(": ["  █  ", " █   ", "█    ", " █   ", "  █  "],
        ")": ["  █  ", "   █ ", "    █", "   █ ", "  █  "],
        "[": [" ███ ", " █   ", " █   ", " █   ", " ███ "],
        "]": [" ███ ", "   █ ", "   █ ", "   █ ", " ███ "],
        "{": ["  ██ ", " █   ", "██   ", " █   ", "  ██ "],
        "}": [" ██  ", "   █ ", "   ██", "   █ ", " ██  "],
        '"': ["█ █ ", "█ █ ", "     ", "     ", "     "],
        "'": [" ██ ", " █  ", "█   ", "     ", "     "],
        "@": [" ███ ", "█   █", "█ ███", "█    ", " ███ "],
        "#": ["█ █ ", "█████", " █ █ ", "█████", "█ █ "],
        "$": ["  ███", " ██  ", "  ██ ", "   ██", "███  "],
        "%": ["██  █", "██ █ ", "  █  ", " █ ██", "█  ██"],
        "^": ["  █  ", " █ █ ", "█   █", "     ", "     "],
        "&": [" ██  ", "█  █ ", " ██  ", "█  █ ", " ███ "],
        "*": ["     ", "█ █ ", " █  ", "█ █ ", "     "],
    }
    if not word:
        return []
    chars = list(word)
    num_rows = 5
    art_lines = []
    for row in range(num_rows):
        line = ""
        for char in chars:
            if char in letter_art:
                line += letter_art[char][row]
            elif char.upper() in letter_art:
                line += letter_art[char.upper()][row]
            else:
                line += "     "
        art_lines.append(line)
    return art_lines


def create_arabic_style_art(word):
    letter_art = {
        "ا": ["  █  ", "  █  ", "  █  ", "  █  ", "█████"],
        "ب": ["█    ", "████ ", "█   █", "█   █", "████ "],
        "ت": ["  █  ", "████ ", "█   █", "█   █", "████ "],
        "ث": ["█ █ █", "████ ", "█   █", "█   █", "████ "],
        "ج": [" ███ ", "█    ", "█    ", "█   █", " ███ "],
        "ح": [" ███ ", "█    ", "████ ", "█   █", "█   █"],
        "خ": ["█ ███", " █   ", " ███ ", " █  █", " █  █"],
        "د": ["  ██ ", "  █  ", "  █  ", "  █  ", "████ "],
        "ذ": ["█ ██ ", "  █  ", "  █  ", "  █  ", "████ "],
        "ر": ["███  ", "  █  ", "  █  ", "  █  ", "  █  "],
        "ز": ["█ ██ ", "  █  ", "  █  ", "  █  ", "  █  "],
        "س": ["█████", "█    ", "████ ", "    █", "████ "],
        "ش": ["█ █ █", "████ ", "█    ", " ███ ", "    █"],
        "ص": ["████ ", "█   █", "████ ", "█   █", "████ "],
        "ض": ["█ ███", " █  █", " ███ ", " █  █", " ███ "],
        "ط": ["████ ", "  █  ", "  █  ", "  █  ", "████ "],
        "ظ": ["█ ██ ", " █   ", " █   ", " █   ", "████ "],
        "ع": [" ███ ", "█   █", "████ ", "█   █", " ███ "],
        "غ": ["█ ███", " █  █", " ███ ", " █  █", " ███ "],
        "ف": ["█   █", " █ █ ", "████ ", " █   ", " █   "],
        "ق": ["████ ", "█   █", "████ ", "█    ", "████ "],
        "ك": ["█   █", "█  █ ", "████ ", "█  █ ", "█   █"],
        "ل": ["█    ", "█    ", "█    ", "█    ", "█████"],
        "م": ["█   █", "██ ██", "█ █ █", "█   █", "█   █"],
        "ن": ["█   █", "██  █", "█ █ █", "█  ██", "█   █"],
        "ه": [" ███ ", "█   █", "█████", "█   █", "█   █"],
        "و": [" ███ ", "█   █", "█   █", "█   █", " ███ "],
        "ي": ["█   █", " █ █ ", "  █  ", "  █  ", "████ "],
        "ء": [" ██  ", "█  █ ", " ██  ", "     ", "     "],
        "آ": [" ██  ", "  █  ", "  █  ", "  █  ", "█████"],
        "أ": [" ██  ", "  █  ", "  █  ", "  █  ", "█████"],
        "إ": ["██   ", "  █  ", "  █  ", "  █  ", "█████"],
        "ة": [" ███ ", "█   █", "████ ", "█   █", " ███ "],
        "ى": ["  █  ", "     ", "  █  ", "  █  ", "████ "],
        " ": ["     ", "     ", "     ", "     ", "     "],
    }
    if not word:
        return []
    chars = list(word)
    num_rows = 5
    art_lines = []
    for row in range(num_rows):
        line = ""
        for char in chars:
            if char in letter_art:
                line += letter_art[char][row]
            else:
                line += "     "
        art_lines.append(line)
    return art_lines


def detect_script(text):
    arabic_chars = set("ابتثجحخدذرزسشصضطظعغفقكلمنهويءآأإةى")
    for char in text:
        if char in arabic_chars:
            return "arabic"
    return "english"


def main():
    print("Text Art Generator (English & Arabic)")
    print("=" * 40)
    print("Enter text to convert to art")
    print("Available commands:")
    print("  - Type 'quit' to exit")
    print("  - Type 'clear' to clear screen")
    print("  - Supports both English and Arabic text")
    print()
    while True:
        text = input("Enter text: ").strip()
        if text.lower() in ["quit", "exit", "q"]:
            print("Goodbye!")
            break
        elif text.lower() == "clear":
            os.system("cls" if os.name == "nt" else "clear")
            continue
        if not text:
            print("Please enter some text.")
            continue
        script = detect_script(text)
        if script == "arabic":
            art = create_arabic_style_art(text)
            script_name = "Arabic"
        else:
            art = create_english_style_art(text)
            script_name = "English"
        print(f"\n{script_name} Text Art:")
        print("=" * 40)
        for line in art:
            print(f"  {line}")
        print("=" * 40)
        print()


if __name__ == "__main__":
    raise SystemExit(main())
