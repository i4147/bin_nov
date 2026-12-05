#!/data/data/com.termux/files/usr/bin/env python
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import re
import sys

# Character replacement mapping
CHAR_MAP = str.maketrans(
    {
        # Requested rules
        "ئ": "ی",  # U+0626 -> U+06CC
        "آ": "ا",  # U+0622 -> U+0627
        "ء": "",  # U+0621 (Remove Hamza)
        "ة": "ه",  # U+0629 -> U+0647
        "ك": "ک",  # U+0643 -> U+06A9
        "ي": "ی",  # U+064A -> U+06CC
        # Common extra Arabic/Persian variants not on standard keyboards
        "أ": "ا",  # Alef with Hamza above -> Alef
        "إ": "ا",  # Alef with Hamza below -> Alef
        "ٱ": "ا",  # Alef Wasla -> Alef
        "ؤ": "و",  # Waw with Hamza above -> Waw
        "ى": "ی",  # Alef Maksura -> Farsi Yeh
        "ې": "ی",  # Pashto/Uyghur Yeh -> Farsi Yeh
        "ۍ": "ی",  # Pashto Yeh -> Farsi Yeh
        "ۀ": "ه",  # Heh with Yeh above -> Heh
        "ە": "ه",  # Ae -> Heh
        "ھ": "ه",  # Heh Doachashmee -> Heh
        "ـ": "",  # Kashida / Tatweel -> Remove
        # Arabic/Extended-Arabic digits to Persian digits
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
    }
)

# Regex to strip Arabic diacritics (Tashkeel) and invisible formatting characters
INVISIBLE_AND_DIACRITICS_RE = re.compile(
    r"[\u064B-\u065F\u0670\u200B-\u200F\u202A-\u202E\u2066-\u2069\uFEFF\u00AD]"
)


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


def iter_files(targets: list[str]):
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
    main()
