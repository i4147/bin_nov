#!/data/data/com.termux/files/usr/bin/env python
import json
import re
from typing import Any

import numpy as np


# ==========================================
# CONFIGURATION
# ==========================================
# Update this path to where you installed Tesseract on Windows
# pytesseract.pytesseract.tesseract_cmd = r'C:\Program Files\Tesseract-OCR\tesseract.exe'

IMAGE_PATH: str = "dictionary_page.jpg"  # Change to your image name
OUTPUT_JSON: str = "en_fa.json"


def preprocess_image(image_path: str):
    """Loads, crops into two columns, and preprocesses the image."""

    import cv2

    img = cv2.imread(image_path)
    if img is None:
        raise ValueError("Image not found. Check the path.")

    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

    # Apply thresholding to get a clean black and white image
    _, thresh = cv2.threshold(gray, 150, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)

    # Split the image into two columns (Left and Right)
    height, width = thresh.shape
    mid = width // 2
    left_col = thresh[:, :mid]
    right_col = thresh[:, mid:]

    return left_col, right_col


def extract_text_from_columns(left_col: Any, right_col: Any) -> str:
    """Runs OCR on both columns and combines the text."""

    # OCR with both English and Persian languages
    # We use psm 6 (Assume a single uniform block of text)
    import pytesseract

    custom_config = r"--oem 3 --psm 6"

    left_text = pytesseract.image_to_string(left_col, lang="eng+fas", config=custom_config)
    right_text = pytesseract.image_to_string(right_col, lang="eng+fas", config=custom_config)

    return left_text + "\n" + right_text


def parse_dictionary_text(raw_text: str):
    """Parses the raw OCR text into a dictionary format."""

    # 1. Remove everything inside parentheses (pronunciations)
    cleaned_text = re.sub(r"\(.*?\)", "", raw_text)

    # 2. Split into lines
    lines = cleaned_text.split("\n")

    dictionary = {}
    current_word = None

    for line in lines:
        line = line.strip()
        if not line:
            continue

        # Regex to match English words at the start of the line,
        # optional parts of speech (n., va., a., ad.), and then Persian text
        # Matches: Start -> English letters/spaces/hyphens -> Optional POS -> The rest (Persian)
        match = re.match(r"^([A-Za-z\s\-]+?)(?:\s+[a-z]+\.)?\s+(.*)$", line)

        if match:
            eng_word = match.group(1).strip()
            fa_meaning_raw = match.group(2).strip()

            # Sometimes OCR catches just the English word on one line
            if not eng_word:
                continue

            current_word = eng_word
            # Split meanings by hyphen if they exist
            meanings = [m.strip() for m in re.split(r"[-–—]", fa_meaning_raw) if m.strip()]
            dictionary[current_word] = meanings

        else:
            # This line probably doesn't start with an English word.
            # It might be a continuation of the previous Persian definition.
            if current_word and re.search(r"[\u0600-\u06FF]", line):
                # Remove any stray English POS markers
                line = re.sub(r"^[a-z]+\.\s*", "", line)
                meanings = [m.strip() for m in re.split(r"[-–—]", line) if m.strip()]
                dictionary[current_word].extend(meanings)

    return dictionary


def main() -> None:

    print("Processing image...")
    left_col, right_col = preprocess_image(IMAGE_PATH)

    print("Extracting text (this might take a moment)...")
    raw_text = extract_text_from_columns(left_col, right_col)

    print("Parsing text...")
    dictionary = parse_dictionary_text(raw_text)

    # Remove empty entries
    dictionary = {k: v for k, v in dictionary.items() if v}

    print(f"Saving to {OUTPUT_JSON}...")
    with open(OUTPUT_JSON, "w", encoding="utf-8") as f:
        json.dump(dictionary, f, ensure_ascii=False, indent=2)

    print("Done!")
    print(f"Extracted {len(dictionary)} words.")


if __name__ == "__main__":
    raise SystemExit(main())
