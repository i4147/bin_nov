#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Hunspell spell checker CLI that scans a text file line by line across a process pool, reports misspellings with suggestions, and can autofix them in place.

## Goal
Termux/desktop CLI that detects and optionally corrects English misspellings in a text file via the hunspell bindings, with dictionary discovery across common locations including the Termux prefix.

## Interface
- process_line(line: str, autofix: bool = False) -> tuple: returns (updated_line, misspelled_count, fixed_count, suggestions dict). Words are runs of ASCII letters and apostrophes; surrounding apostrophes are stripped before the isalpha check; only alphabetic words are checked with HunSpell.spell. A misspelled word increments the counter and asks HunSpell.suggest; with autofix and at least one suggestion the first suggestion is applied, preserving Title case, UPPER case and any surrounding quotes, and the fixed counter increments; otherwise the word maps to its suggestion list, or ["No suggestions"] when the list is empty, and the word is left unchanged.
- process_file(path: str, autofix: bool = False, num_processes: int | None = None, dic_path: str = "/usr/share/hunspell/en_US.dic", aff_path: str = "/usr/share/hunspell/en_US.aff"): reads the file utf-8 (a missing file prints "Error: The file '<p>' was not found."; other read errors print a message; both return). Missing dictionary files print a multi-line error listing both paths and return. The worker count defaults to min(cpu_count, line count), floored at 1, with a Pool.starmap over (line, autofix) pairs. Totals and the merged suggestions dict are aggregated.
  - Autofix mode: the file is rewritten utf-8 only when at least one word was fixed, printing the fixed count, the count of unfixed misspellings, and up to ten no-suggestion words (plus a "... and N more" line). No misspellings prints "No misspelled words found to autofix."; misspellings without fixes print a message plus a word-to-first-five-suggestions listing.
  - Check mode: a clean file prints "No misspelled words found."; otherwise a count line, then each word in sorted order with its first five suggestions ("... (+N more)" when truncated, "No suggestions available" when empty) and the hint "Run with -a to autofix N word(s)."
- find_hunspell_dicts() -> list[tuple[str, str]]: scans /usr/share/hunspell/, /usr/share/myspell/, /usr/local/share/hunspell/ and /data/data/com.termux/files/usr/share/hunspell/ for .dic files that have a matching .aff.
- CLI (built inside the __main__ guard; there is no main function): positional file; -a/--autofix store_true; -p/--processes int default None; -d/--dictionary (.dic path); --affix (.aff path); --list-dicts store_true. --list-dicts prints "Available Hunspell dictionaries:" with "<lang>: <path>" lines (lang = dic basename minus .dic) and exits 0, or "No Hunspell dictionaries found in common locations.". Dictionary resolution: with both -d and --affix use both; with only -d derive the affix path by replacing the .dic suffix with .aff; with neither take the first discovered dictionary pair, else the en_US defaults. Then process_file runs with the resolved paths.

## Known Issues
The original process_line constructed its HunSpell object with hardcoded /usr/share/hunspell/en_US paths, so -d/--dictionary and --affix influenced only the existence check, never actual spellchecking; the fixed behavior must pass the resolved dictionary and affix paths down to the per-line worker so the selected dictionaries are really used.

## Constraints
; from __future__ import annotations. Stdlib: argparse, glob, os, re, sys, multiprocessing. Third-party: hunspell (HunSpell(dic_path, aff_path); spell(word) -> bool; suggest(word) -> list[str]).
"""

from __future__ import annotations
import argparse
import glob
import os
import re
import sys


def process_line(line: str, autofix: bool = False) -> tuple:
    import hunspell

    h = hunspell.HunSpell("/usr/share/hunspell/en_US.dic", "/usr/share/hunspell/en_US.aff")
    misspelled_count = 0
    fixed_count = 0
    suggestions_dict = {}

    def check_and_replace(match):
        nonlocal misspelled_count, fixed_count
        word = match.group(0)
        clean_word = word.strip("'")
        if not clean_word.isalpha():
            return word
        if not h.spell(clean_word):
            misspelled_count += 1
            suggestions = h.suggest(clean_word)
            if autofix and suggestions:
                correction = suggestions[0]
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
                if suggestions:
                    suggestions_dict[word] = suggestions
                else:
                    suggestions_dict[word] = ["No suggestions"]
                return word
        return word

    updated_line = re.sub(r"[a-zA-Z']+", check_and_replace, line)
    return updated_line, misspelled_count, fixed_count, suggestions_dict


def process_file(
    path: str,
    autofix: bool = False,
    num_processes: int | None = None,
    dic_path: str = "/usr/share/hunspell/en_US.dic",
    aff_path: str = "/usr/share/hunspell/en_US.aff",
):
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

    if not os.path.exists(dic_path) or not os.path.exists(aff_path):
        print(f"Error: Hunspell dictionary files not found at:")
        print(f"  Dictionary: {dic_path}")
        print(f"  Affix file: {aff_path}")
        print("Please install hunspell dictionaries or specify correct paths.")
        return
    if num_processes is None:
        num_processes = min(cpu_count(), len(lines))
    num_processes = max(1, num_processes)
    print(f"Processing {len(lines)} lines using {num_processes} processes...")
    print(f"Using Hunspell dictionary: {dic_path}")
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
    all_suggestions = {}
    for updated_line, misspelled, fixed, suggestions in results:
        updated_lines.append(updated_line)
        total_misspelled += misspelled
        total_fixed += fixed
        all_suggestions.update(suggestions)
    if autofix:
        if total_fixed > 0:
            try:
                with open(path, "w", encoding="utf-8") as f:
                    f.writelines(updated_lines)
                print(f"\n✓ Autofixed {total_fixed} misspelled word(s) in '{path}'.")
                if total_misspelled > total_fixed:
                    skipped = total_misspelled - total_fixed
                    print(f"  ({skipped} misspelled word(s) had no suggestions and were skipped.)")
                    no_suggestion_words = [
                        word for word, suggs in all_suggestions.items() if suggs == ["No suggestions"]
                    ]
                    if no_suggestion_words:
                        print(f"\n  Words with no suggestions: {', '.join(no_suggestion_words[:10])}")
                        if len(no_suggestion_words) > 10:
                            print(f"  ... and {len(no_suggestion_words) - 10} more")
            except Exception as e:
                print(f"Error writing to file: {e}")
        else:
            if total_misspelled == 0:
                print("✓ No misspelled words found to autofix.")
            else:
                print("Found misspelled words, but no automatic corrections were available.")
                print("\nWords and their suggestions:")
                for word, suggs in all_suggestions.items():
                    if suggs != ["No suggestions"]:
                        print(f"  '{word}' → {', '.join(suggs[:5])}")
    else:
        if total_misspelled == 0:
            print("✓ No misspelled words found.")
        else:
            print(f"\n✗ Found {total_misspelled} misspelled word(s):\n")
            for word in sorted(all_suggestions.keys()):
                suggestions = all_suggestions[word]
                if suggestions == ["No suggestions"]:
                    print(f"  '{word}' → No suggestions available")
                else:
                    sugg_str = ", ".join(suggestions[:5])
                    if len(suggestions) > 5:
                        sugg_str += f", ... (+{len(suggestions) - 5} more)"
                    print(f"  '{word}' → {sugg_str}")
            print(f"\nRun with -a to autofix {total_misspelled} word(s).")


def find_hunspell_dicts():

    common_paths = [
        "/usr/share/hunspell/",
        "/usr/share/myspell/",
        "/usr/local/share/hunspell/",
        "/data/data/com.termux/files/usr/share/hunspell/",
    ]
    found_dicts = []
    for path in common_paths:
        if os.path.exists(path):
            dic_files = glob.glob(os.path.join(path, "*.dic"))
            for dic_file in dic_files:
                aff_file = dic_file.replace(".dic", ".aff")
                if os.path.exists(aff_file):
                    found_dicts.append((dic_file, aff_file))
    return found_dicts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Detect and optionally autofix misspelled words in a file using Hunspell with parallel processing.",
        epilog="Example: %(prog)s file.txt -a -p 4",
    )
    parser.add_argument("file", help="Path to the text file to check")
    parser.add_argument(
        "-a", "--autofix", action="store_true", help="Automatically correct misspelled words in the file"
    )
    parser.add_argument(
        "-p", "--processes", type=int, default=None, help="Number of processes to use (defaults to CPU count)"
    )
    parser.add_argument("-d", "--dictionary", help="Path to Hunspell dictionary file (.dic)")
    parser.add_argument("--affix", help="Path to Hunspell affix file (.aff)")
    parser.add_argument("--list-dicts", action="store_true", help="List available Hunspell dictionaries and exit")
    args = parser.parse_args()
    if args.list_dicts:
        dicts = find_hunspell_dicts()
        if dicts:
            print("Available Hunspell dictionaries:")
            for dic, _aff in dicts:
                lang = os.path.basename(dic).replace(".dic", "")
                print(f"  {lang}: {dic}")
        else:
            print("No Hunspell dictionaries found in common locations.")
        sys.exit(0)
    if args.dictionary and args.affix:
        dic_path = args.dictionary
        aff_path = args.affix
    elif args.dictionary:
        dic_path = args.dictionary
        aff_path = args.dictionary.replace(".dic", ".aff")
    else:
        dicts = find_hunspell_dicts()
        if dicts:
            dic_path, aff_path = dicts[0]
        else:
            dic_path = "/usr/share/hunspell/en_US.dic"
            aff_path = "/usr/share/hunspell/en_US.aff"
    process_file(args.file, args.autofix, args.processes, dic_path, aff_path)
