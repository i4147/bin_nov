#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a CLI spell-checker that detects and optionally autofixes misspelled English words in a text file using multiprocessing and pyspellchecker.

## Goal

Scan a text file line by line for misspelled English words, report each misspelling with suggestions, and with the autofix flag rewrite the file in place with corrections applied while preserving capitalization and surrounding apostrophes. Termux/Android CLI; parallel across lines.

## Interface

- process_line(line: str, autofix: bool = False) -> tuple: returns (updated_line, misspelled_count, fixed_count). It constructs its own SpellChecker instance on each call (required so the function can be pickled to worker processes). Words are found with the regex pattern matching runs of ASCII letters and apostrophes. For each match: strip leading and trailing apostrophes; if what remains is not fully alphabetic the token is left alone; if its lowercase form is in the dictionary it is correct. Otherwise it counts as misspelled. With autofix: take spell.correction of the lowercase word; if there is no correction keep the original token (not counted as fixed); otherwise match case of the cleaned word (title-case words become capitalized, ALL-CAPS become uppercase, else lowercase correction) and re-attach any leading or trailing apostrophes, counting one fix. Without autofix: print "Misspelled: '{token}' | Suggestions: {comma-joined candidates}" (or "No suggestions" when candidates is empty/None) and return the original token unchanged.
- process_file(path: str, autofix: bool = False, num_processes: int | None = None) -> None: read the file as UTF-8 lines. Missing file prints "Error: The file '{path}' was not found." and returns; any other read error prints "Error reading file: {e}" and returns. num_processes None becomes min(cpu_count(), number of lines). Print "Processing {lines} lines using {processes} processes...", then distribute (line, autofix) pairs over a multiprocessing Pool via starmap; pool errors print "Error during multiprocessing: {e}" and return. Sum misspelled and fixed counts. With autofix and at least one fix: rewrite the file in place with the updated lines, print a blank line then "Autofixed {fixed} misspelled word(s) in '{path}'.", and if some misspellings were not fixed additionally print "({skipped} misspelled word(s) had no suggestions and were skipped.)"; write errors print "Error writing to file: {e}". With autofix but zero fixes: "No misspelled words found to autofix." when none were misspelled, else "Found misspelled words, but no automatic corrections were available.". Without autofix: "No misspelled words found." when clean, else a blank line then "Found {n} misspelled word(s). Run with -a to autofix."

CLI (argparse, default prog, description "Detect and optionally autofix misspelled words in a file using parallel processing."): positional file (help "Path to the text file to check"); -a/--autofix, action store_true (help "Automatically correct misspelled words in the file"); -p/--processes, type int, default None (help "Number of processes to use (defaults to CPU count)"). Entry point under the main guard parses args and calls process_file(args.file, args.autofix, args.processes).

## Behavior & Invariants

- Line count and line endings are preserved exactly (writelines of per-line results, original trailing newlines included).
- Checking is case-insensitive; only the dictionary decides correctness; corrections never change non-word characters or surrounding punctuation.
- All error paths print and return normally (exit status 0); the tool does not use exit codes to signal failure.

## Constraints

- Shebang: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations.
- Stdlib: argparse, re, multiprocessing (Pool, cpu_count). Third-party: pyspellchecker (imported as spellchecker: SpellChecker with membership test via `in` for dictionary lookup, .correction(word) returning the best correction or None, .candidates(word) returning a set of suggestions or None).
- SpellChecker must be instantiated inside the worker function, not at module import, to stay multiprocessing-safe.

## Known Issues

- With an empty file, num_processes becomes 0, Pool construction raises, and the tool reports "Error during multiprocessing" instead of treating an empty file as a no-op success. Correct intended behavior: an empty file is a no-op ending in "No misspelled words found to autofix." (or "No misspelled words found." in check mode).
"""

from __future__ import annotations
import argparse
import re


def process_line(line: str, autofix: bool = False) -> tuple:
    from spellchecker import SpellChecker

    spell = SpellChecker()
    misspelled_count = 0
    fixed_count = 0

    def check_and_replace(match):
        nonlocal misspelled_count, fixed_count
        word = match.group(0)
        clean_word = word.strip("'")
        if not clean_word.isalpha():
            return word
        if clean_word.lower() not in spell:
            misspelled_count += 1
            if autofix:
                correction = spell.correction(clean_word.lower())
                if not correction:
                    return word
                if clean_word.istitle():
                    corrected_word = correction.capitalize()
                elif clean_word.isupper():
                    corrected_word = correction.upper()
                else:
                    corrected_word = correction
                if word.startswith("'"):
                    corrected_word = "'" + corrected_word
                if word.endswith("'"):
                    corrected_word = corrected_word + "'"
                fixed_count += 1
                return corrected_word
            else:
                candidates = spell.candidates(clean_word.lower())
                suggestions = ", ".join(candidates) if candidates else "No suggestions"
                print(f"Misspelled: '{word}' | Suggestions: {suggestions}")
                return word
        return word

    updated_line = re.sub(r"[a-zA-Z']+", check_and_replace, line)
    return updated_line, misspelled_count, fixed_count


def process_file(path: str, autofix: bool = False, num_processes: int | None = None):
    from multiprocessing import Pool, cpu_count

    try:
        with open(path, "r", encoding="utf-8") as f:
            lines = f.readlines()
    except FileNotFoundError:
        print(f"Error: The file '{path}' was not found.")
        return
    except Exception as e:
        print(f"Error reading file: {e}")
        return
    if num_processes is None:
        num_processes = min(cpu_count(), len(lines))
    print(f"Processing {len(lines)} lines using {num_processes} processes...")
    args = [(line, autofix) for line in lines]
    try:
        with Pool(processes=num_processes) as pool:
            results = pool.starmap(process_line, args)
    except Exception as e:
        print(f"Error during multiprocessing: {e}")
        return
    updated_lines = []
    total_misspelled = 0
    total_fixed = 0
    for updated_line, misspelled, fixed in results:
        updated_lines.append(updated_line)
        total_misspelled += misspelled
        total_fixed += fixed
    if autofix:
        if total_fixed > 0:
            try:
                with open(path, "w", encoding="utf-8") as f:
                    f.writelines(updated_lines)
                print(f"\nAutofixed {total_fixed} misspelled word(s) in '{path}'.")
                if total_misspelled > total_fixed:
                    skipped = total_misspelled - total_fixed
                    print(f"({skipped} misspelled word(s) had no suggestions and were skipped.)")
            except Exception as e:
                print(f"Error writing to file: {e}")
        else:
            if total_misspelled == 0:
                print("No misspelled words found to autofix.")
            else:
                print("Found misspelled words, but no automatic corrections were available.")
    else:
        if total_misspelled == 0:
            print("No misspelled words found.")
        else:
            print(f"\nFound {total_misspelled} misspelled word(s). Run with -a to autofix.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Detect and optionally autofix misspelled words in a file using parallel processing."
    )
    parser.add_argument("file", help="Path to the text file to check")
    parser.add_argument(
        "-a", "--autofix", action="store_true", help="Automatically correct misspelled words in the file"
    )
    parser.add_argument(
        "-p", "--processes", type=int, default=None, help="Number of processes to use (defaults to CPU count)"
    )
    args = parser.parse_args()
    process_file(args.file, args.autofix, args.processes)
