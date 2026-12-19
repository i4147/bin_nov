#!/data/data/com.termux/files/usr/bin/env python
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Iterator

# Character replacement mapping
# Requested rules
# U+0626 -> U+06CC
# U+0622 -> U+0627
# U+0621 (Remove Hamza)
# U+0629 -> U+0647
# U+0643 -> U+06A9
# U+064A -> U+06CC
# Common extra Arabic/Persian variants not on standard keyboards
# Alef with Hamza above -> Alef
# Alef with Hamza below -> Alef
# Alef Wasla -> Alef
# Waw with Hamza above -> Waw
# Alef Maksura -> Farsi Yeh
# Pashto/Uyghur Yeh -> Farsi Yeh
# Pashto Yeh -> Farsi Yeh
# Heh with Yeh above -> Heh
# Ae -> Heh
# Heh Doachashmee -> Heh
# Kashida / Tatweel -> Remove
# Arabic/Extended-Arabic digits to Persian digits
CHAR_MAP = str.maketrans({
    "ئ": "ی",
    "آ": "ا",
    "ء": "",
    "ة": "ه",
    "ك": "ک",
    "ي": "ی",
    "أ": "ا",
    "إ": "ا",
    "ٱ": "ا",
    "ؤ": "و",
    "ى": "ی",
    "ې": "ی",
    "ۍ": "ی",
    "ۀ": "ه",
    "ە": "ه",
    "ھ": "ه",
    "ـ": "",
    "٠": "۰",
    "١": "۱",
    "٢": "۲",
    "٣": "۳",
    "٤": "۴",
    "٥": "۵",
    "٦": "۶",
    "٧": "۷",
    "٨": "۸",
    "٩": "۹",
})

# Regex to strip Arabic diacritics (Tashkeel) and invisible formatting characters
INVISIBLE_AND_DIACRITICS_RE = re.compile(r"[\u064B-\u065F\u0670\u200B-\u200F\u202A-\u202E\u2066-\u2069\uFEFF\u00AD]")


def normalize_text(text: str) -> str:
    return INVISIBLE_AND_DIACRITICS_RE.sub("", text.translate(CHAR_MAP))


def process_file(filepath: Path) -> str | None:
    try:
        original = filepath.read_text(encoding="utf-8")
    except (UnicodeDecodeError, PermissionError, OSError):
        return None

    normalized = normalize_text(original)

    if normalized != original:
        filepath.write_text(normalized, encoding="utf-8")
        return f"Updated: {filepath}"

    return None


def iter_files(targets: list[str]) -> Iterator[Path]:
    paths = [Path(t) for t in targets] if targets else [Path(".")]

    for path in paths:
        if path.is_file():
            yield path
        elif path.is_dir():
            for item in path.rglob("*"):
                # Skip hidden files and anything inside hidden directories (e.g., .git)
                if any(part.startswith(".") for part in item.relative_to(path).parts):
                    continue
                if item.is_file():
                    yield item
        else:
            print(f"Warning: '{path}' not found.", file=sys.stderr)


def main() -> None:

    files = list(iter_files(sys.argv[1:]))
    if not files:
        return

    # Distribute file processing across available CPU cores
    with ProcessPoolExecutor() as executor:
        for result in executor.map(process_file, files, chunksize=16):
            if result:
                print(result)


if __name__ == "__main__":
    raise SystemExit(main())
