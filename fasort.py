#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement fasort.py, a CLI utility that sorts a plain-text list of Persian words in place using proper Persian alphabetical order.

## Interface
Shebang `#!/data/data/com.termux/files/usr/bin/env python`, `from __future__ import annotations`, stdlib sys only.

Functions:
- `persian_sort_key(word)` — returns a tuple of integer ranks, one per character. Internally: a normalization map folding variants to canonical letters (alef variants collapse to alef; teh marbuta and heh to heh; Arabic yeh and yeh-hamza to Farsi yeh; space maps to itself); an explicit custom order of the 32 canonical letters (alef, be, pe, te, sade-letters sequence through gaf, lam, mim, nun, vav, he, yeh) where rank is the index; characters absent from the custom order rank as len(custom_order). Unrecognized input characters pass through normalization unchanged then rank at the end.
- `sort_persian_dict(path)` — read the file as UTF-8, strip trailing newline characters from each line, sort with key (persian_sort_key(word), word) so equal ranks fall back to raw string order, rewrite the file as UTF-8 with one word per line each terminated by a newline, and print `Successfully sorted <N> words in '<path>'`. On FileNotFoundError print `Error: File '<path>' not found.` and exit 1; on any other exception print `Error: <e>` and exit 1.

## Behavior
Script mode: require exactly one argument, else print `Usage: python persian_sort.py <filename>` and exit 1; then sort_persian_dict with that path. The file is fully replaced; original line endings are normalized to newline.
"""

from __future__ import annotations
import sys


def persian_sort_key(word):
    persian_order = {
        "آ": "ا",
        "ا": "ا",
        "ب": "ب",
        "پ": "پ",
        "ت": "ت",
        "ث": "ث",
        "ج": "ج",
        "چ": "چ",
        "ح": "ح",
        "خ": "خ",
        "د": "د",
        "ذ": "ذ",
        "ر": "ر",
        "ز": "ز",
        "ژ": "ژ",
        "س": "س",
        "ش": "ش",
        "ص": "ص",
        "ض": "ض",
        "ط": "ط",
        "ظ": "ظ",
        "ع": "ع",
        "غ": "غ",
        "ف": "ف",
        "ق": "ق",
        "ک": "ک",
        "گ": "گ",
        "ل": "ل",
        "م": "م",
        "ن": "ن",
        "و": "و",
        "ه": "ه",
        "ة": "ه",
        "ی": "ی",
        "ي": "ی",
        "ئ": "ی",
        " ": " ",
    }
    custom_order = [
        "ا",
        "ب",
        "پ",
        "ت",
        "ث",
        "ج",
        "چ",
        "ح",
        "خ",
        "د",
        "ذ",
        "ر",
        "ز",
        "ژ",
        "س",
        "ش",
        "ص",
        "ض",
        "ط",
        "ظ",
        "ع",
        "غ",
        "ف",
        "ق",
        "ک",
        "گ",
        "ل",
        "م",
        "ن",
        "و",
        "ه",
        "ی",
    ]
    char_rank = {char: i for i, char in enumerate(custom_order)}
    sort_key = []
    for char in word:
        mapped_char = persian_order.get(char, char)
        rank = char_rank.get(mapped_char, len(custom_order))
        sort_key.append(rank)
    return tuple(sort_key)


def sort_persian_dict(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            lines = f.readlines()
        words = [line.rstrip("\n\r") for line in lines]
        sorted_words = sorted(words, key=lambda w: (persian_sort_key(w), w))
        with open(path, "w", encoding="utf-8") as f:
            f.writelines(word + "\n" for word in sorted_words)
        print(f"Successfully sorted {len(sorted_words)} words in '{path}'")
    except FileNotFoundError:
        print(f"Error: File '{path}' not found.")
        sys.exit(1)
    except Exception as e:
        print(f"Error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python persian_sort.py <filename>")
        sys.exit(1)
    path = sys.argv[1]
    sort_persian_dict(path)
