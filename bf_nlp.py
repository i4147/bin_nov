#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Split a text file with blingfire and print the word tokenization.

## Goal
CLI: python bf_nlp.py FILE. Reads the file, runs it through the blingfire sentence segmenter and word tokenizer, and prints the word output. The sentence pass is part of the pipeline but its result is not printed. Importing the module does nothing; all work happens under the main guard.

## Interface
No public functions; script contract only. Exactly one positional argument: argv[1] is the text file (missing argument raises IndexError). No flags. Output: the value returned by blingfire_compat.text_to_words, printed with print() (which appends one newline).

## Behavior
- fn = Path(sys.argv[1]); text = fn.read_text() using the default locale text encoding.
- sents = blingfire_compat.text_to_sentences(text): sentence-segmented text, computed but intentionally unused.
- words = blingfire_compat.text_to_words(text): the full text tokenized to words as a single string, words separated by single spaces (blingfire convention).
- print(words).
- A missing file raises an unhandled OSError traceback; no argument handling or validation exists.

## Constraints
- stdlib: pathlib, sys. Third-party: blingfire_compat exporting text_to_sentences(text) -> str and text_to_words(text) -> str, each taking the whole text and returning a string.
- shebang "#!/data/data/com.termux/files/usr/bin/env python"; "from __future__ import annotations".
"""

from __future__ import annotations
from pathlib import Path
import sys

from blingfire_compat import text_to_sentences, text_to_words


if __name__ == "__main__":
    fn = Path(sys.argv[1])
    text = fn.read_text()
    sents = text_to_sentences(text)
    words = text_to_words(text)
    print(words)
