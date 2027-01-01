#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a typo auto-fixer CLI that scans a directory tree for text files, detects misspelled words against an NLTK dictionary plus Python keywords, proposes corrections from learned patterns, QWERTY-adjacency and fuzzy matching, previews or applies fixes with backups, and persists learned patterns to a JSON database.

## Goal
Clean prose and code-comment typos across a project: `autofix_typo.py [--write] [--interactive] [--dir DIR] [--db FILE] [--show-patterns]`. Default is preview-only (nothing is modified without --write). `main() -> None`; entry `raise SystemExit(main())` (exit status 0).

## Interface
Module data:
- `_RGLIB_SKIP_DIRS`: the standard heavy-dir skip set (.git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle).
- `COMMON_SUBSTITUTIONS`: dict mapping each digit to the QWERTY letter one row below it (0 to p, 1 to q, 2 to w, 3 to e, 4 to r, 5 to t, 6 to y, 7 to u, 8 to i, 9 to o) plus the pairs a to s, b to n, e to 3, y to 6, l to p, n to b, s to a, t to y, u to i, z to x.
- `QWERTY_ADJACENT`: dict mapping each lowercase letter key to a string of its keyboard-adjacent keys: q to w; w to qe; e to wr; r to et; t to ry; y to tu; u to yi; i to uo; o to ip; p to o; a to s; s to ad; d to sf; f to dg; g to fh; h to gj; j to hk; k to jl; l to k; z to x; x to zc; c to xv; v to cb; b to vn; n to bm; m to n.

Function `rglob(root, pattern="*", skip_dirs=None)` — os.scandir-based recursive fnmatch walker; skips symlinks (never followed) and skip_dirs (default the constant); unscannable dirs ignored; slashed patterns delegate to pathlib rglob.

Class `PatternLearner(learning_db_path: str = "typo_patterns.json")`:
- State: substitution_patterns starts as a copy of COMMON_SUBSTITUTIONS; learned_corrections dict, error_frequency (defaultdict int), context_rules list. `_load_learning_db` reads the JSON file when present (keys corrections, frequencies, context_rules), printing the loaded count to stderr; load errors print to stderr and are non-fatal.
- `save() -> None` — writes JSON with corrections, frequencies, context_rules, and last_updated ISO timestamp, indented; prints a confirmation to stderr.
- `apply_substitutions(word: str) -> str` — builds scored candidates: the learned correction (score 1.0); each single-position substitution of a character present in substitution_patterns (score 0.9); one all-positions substitution applying every applicable pattern (score 0.8 minus 0.1 per change); returns the highest-scoring candidate or the word unchanged.
- `learn_from_correction(wrong: str, correct: str) -> None` — no-op when identical; records the correction, increments the wrong word's frequency; for equal-length pairs counts each differing position as a pattern "x-arrow-y" (arrow is the rightwards arrow character), and once a pattern has been seen more than twice it is promoted into substitution_patterns (printed as learned to stderr); one-extra-letter and one-missing-letter cases count delete/insert patterns. Always saves the DB.

Class `TypoFixerWithLearning(preview: bool = True, learning_db: str = "typo_patterns.json")`:
- State: preview flag, PatternLearner, changes_made and files_processed counters, interactive_mode flag (default False), valid_words set seeded from the NLTK words corpus (downloading it on first use) and dh.PY_KEYWORDS; corpus failure falls back to a small set of common English words with a warning, never fatal.
- `is_valid_word(word: str) -> bool` — words shorter than 3 are valid; ALL-CAPS words of length 2 to 5 (acronyms) are valid; otherwise lowercase membership in valid_words.
- `suggest_correction(word: str, context: str = "") -> str | None` — order: valid words return None; learner.apply_substitutions result when it is itself a valid word; each single-character QWERTY-adjacent replacement that is a valid word; an entry from learned_corrections; difflib get_close_matches against valid_words with cutoff 0.75, one match, preserving a leading capital letter; None otherwise.
- `interactive_fix(word: str, line: str) -> str` — prints the unknown word and its line, shows the suggestion on stderr, then prompts with choices y(es)/n(o)/e(dit)/l(earn): y applies and learns the suggestion (or asks for a manual correction when none exists), e always asks for a manual correction, l marks the word as valid (recording it as its own correction), n leaves the word unchanged.
- `fix_file(path: Path) -> bool` — read UTF-8 lines (read failure prints and returns False); per line replace every word matching a pattern of word-boundary-delimited ASCII letter runs optionally joined by single hyphens or apostrophes into further letter runs, skipping words of two or fewer characters and all-caps words; unknown words get suggest_correction, counted as changes, with a preview line printed to stderr, or interactive_fix in interactive mode. With changes and not preview: copy the original to a .bak sibling (copy2) then rewrite the file and report the count; in preview mode report "Would fix". Updates changes_made; returns whether anything changed.
- `process_directory(cwd: str) -> None` — for each extension in {md, py, toml, json, html, css, js, txt} (with a leading dot) walk the directory with rglob pattern star-ext and fix each file, printing a processing header per file and counting it; then print a summary: files processed, active pattern count, learned correction count; save the learning DB when any changes were made.

CLI (argparse, description "Auto-fix typos with pattern learning"): `--write` store_true (actually apply fixes); `--interactive` store_true (learn from each fix); `--dir` str default "." (directory to process); `--db` str default "typo_patterns.json" (learning database file); `--show-patterns` store_true (print learned corrections sorted with their frequencies, then substitution patterns tagged default or learned, and exit without processing).

## Behavior and Invariants
- Preview by default: without --write no file is ever modified; all diagnostics go to stderr.
- Applied fixes always leave a .bak backup of the original next to the file before rewriting.
- Learning is cumulative: the JSON DB persists across runs and promotes repeatedly observed character substitutions into automatic rules.
- File processing failures (unreadable files) are reported and skipped; one bad file never aborts the run.

## Constraints
- Stdlib: argparse, collections (defaultdict), datetime, difflib (get_close_matches), fnmatch (fnmatchcase), json, os, pathlib, re, shutil, sys.
- External `dh` (device-side helper lib): `PY_KEYWORDS` — a collection of Python keywords added to the valid-word set. Third-party `nltk` — only nltk.data.find / nltk.download("words", quiet=True) and nltk.corpus.words.words(), lazily imported, with a graceful fallback when unavailable. Both pinned.
- Style: shebang `#!/data/data/com.termux/files/usr/bin/env python`; `from __future__ import annotations`.

## Known Issues
- The original interactive_fix called learn_from_correction with three arguments (word, suggestion, line) although the method accepts two, causing a TypeError whenever a suggestion was accepted interactively. The fixed contract takes two arguments (wrong, correct); context lines are not stored.
"""

from __future__ import annotations
import argparse
from collections import defaultdict
from datetime import datetime
from difflib import get_close_matches
from fnmatch import fnmatchcase
import json
import os
from pathlib import Path
import re
import shutil
import sys

from dh import PY_KEYWORDS


_RGLIB_SKIP_DIRS = {
    ".git",
    ".hg",
    ".svn",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".tox",
    ".nox",
    ".venv",
    "venv",
    "env",
    ".env",
    "node_modules",
    "site-packages",
    "dist",
    "build",
    "target",
    ".idea",
    ".vscode",
    ".cache",
    "__pypackages__",
    ".gradle",
}


def rglob(root, pattern="*", skip_dirs=None):
    """Path.rglob replacement built on os.scandir.

    Recursively matches `pattern` (fnmatch syntax) below `root`, skipping
    symlinked files and directories and common heavy directories (.git,
    __pycache__, node_modules, venvs, caches, ...). Never follows symlinks.
    """
    if skip_dirs is None:
        skip_dirs = _RGLIB_SKIP_DIRS
    root = Path(root)
    if "/" in pattern:
        # slashed patterns: delegate to pathlib (rare; equivalent semantics)
        return root.rglob(pattern)
    out = []

    def _walk(base):
        try:
            with os.scandir(base) as it:
                entries = list(it)
        except OSError:
            return
        for entry in entries:
            if entry.is_symlink():
                continue
            if entry.is_dir(follow_symlinks=False) and entry.name not in skip_dirs:
                _walk(entry.path)
            if fnmatchcase(entry.name, pattern):
                out.append(Path(entry.path))

    _walk(str(root))
    return out


COMMON_SUBSTITUTIONS = {
    "0": "p",
    "1": "q",
    "2": "w",
    "3": "e",
    "4": "r",
    "5": "t",
    "6": "y",
    "7": "u",
    "8": "i",
    "9": "o",
    "a": "s",
    "b": "n",
    "e": "3",
    "y": "6",
    "l": "p",
    "n": "b",
    "s": "a",
    "t": "y",
    "u": "i",
    "z": "x",
}
QWERTY_ADJACENT = {
    "q": "w",
    "w": "qe",
    "e": "wr",
    "r": "et",
    "t": "ry",
    "y": "tu",
    "u": "yi",
    "i": "uo",
    "o": "ip",
    "p": "o",
    "a": "s",
    "s": "ad",
    "d": "sf",
    "f": "dg",
    "g": "fh",
    "h": "gj",
    "j": "hk",
    "k": "jl",
    "l": "k",
    "z": "x",
    "x": "zc",
    "c": "xv",
    "v": "cb",
    "b": "vn",
    "n": "bm",
    "m": "n",
}


class PatternLearner:
    def __init__(self, learning_db_path: str = "typo_patterns.json") -> None:
        self.learning_db_path = learning_db_path
        self.substitution_patterns = dict(COMMON_SUBSTITUTIONS)
        self.learned_corrections = {}
        self.error_frequency = defaultdict(int)
        self.context_rules = []
        self._load_learning_db()

    def _load_learning_db(self) -> None:
        if Path(self.learning_db_path).exists():
            try:
                with open(self.learning_db_path) as f:
                    data = json.load(f)
                    self.learned_corrections = data.get("corrections", {})
                    self.error_frequency.update(data.get("frequencies", {}))
                    self.context_rules = data.get("context_rules", [])
                print(f"Loaded {len(self.learned_corrections)} learned corrections", file=sys.stderr)
            except Exception as e:
                print(f"Error loading learning DB: {e}", file=sys.stderr)

    def save(self) -> None:
        data = {
            "corrections": self.learned_corrections,
            "frequencies": dict(self.error_frequency),
            "context_rules": self.context_rules,
            "last_updated": datetime.now().isoformat(),
        }
        with open(self.learning_db_path, "w") as f:
            json.dump(data, f, indent=2)
        print(f"Saved learning patterns to {self.learning_db_path}", file=sys.stderr)

    def apply_substitutions(self, word: str) -> str:
        candidates = []
        if word in self.learned_corrections:
            candidates.append((self.learned_corrections[word], 1.0))
        for i, char in enumerate(word):
            if char in self.substitution_patterns:
                corrected = word[:i] + self.substitution_patterns[char] + word[i + 1 :]
                candidates.append((corrected, 0.9))
        multi_corrected = word
        multi_changes = 0
        for i, char in enumerate(word):
            if char in self.substitution_patterns:
                multi_corrected = multi_corrected[:i] + self.substitution_patterns[char] + multi_corrected[i + 1 :]
                multi_changes += 1
        if multi_changes > 0 and multi_corrected != word:
            candidates.append((multi_corrected, 0.8 - multi_changes * 0.1))
        if candidates:
            candidates.sort(key=lambda x: x[1], reverse=True)
            return candidates[0][0]
        return word

    def learn_from_correction(self, wrong: str, correct: str) -> None:
        if wrong == correct:
            return
        self.learned_corrections[wrong] = correct
        self.error_frequency[wrong] += 1
        if len(wrong) == len(correct):
            for w_char, c_char in zip(wrong, correct, strict=False):
                if w_char != c_char:
                    pattern = f"{w_char}→{c_char}"
                    self.error_frequency[pattern] += 1
                    if self.error_frequency[pattern] > 2:
                        self.substitution_patterns[w_char] = c_char
                        print(f"  Learned pattern: '{w_char}' → '{c_char}'", file=sys.stderr)
        elif len(wrong) == len(correct) + 1:
            for i in range(len(wrong)):
                if wrong[:i] + wrong[i + 1 :] == correct:
                    pattern = f"delete '{wrong[i]}'"
                    self.error_frequency[pattern] += 1
        elif len(wrong) == len(correct) - 1:
            for i in range(len(correct)):
                if correct[:i] + correct[i + 1 :] == wrong:
                    pattern = f"insert '{correct[i]}'"
                    self.error_frequency[pattern] += 1
        self.save()


class TypoFixerWithLearning:
    def __init__(self, preview: bool = True, learning_db: str = "typo_patterns.json") -> None:
        self.preview = preview
        self.learner = PatternLearner(learning_db)
        self.changes_made = 0
        self.files_processed = 0
        self.interactive_mode = False
        self.valid_words = set()
        self._load_word_list()
        self.valid_words.update(PY_KEYWORDS)

    def _load_word_list(self) -> None:
        import nltk
        from nltk.corpus import words

        try:
            try:
                nltk.data.find("corpora/words.zip")
            except LookupError:
                nltk.download("words", quiet=True)
            self.valid_words.update(w.lower() for w in words.words())
            print(f"Loaded {len(self.valid_words)} dictionary words", file=sys.stderr)
        except:
            print("Warning: Could not load NLTK words", file=sys.stderr)
            common = {
                "the",
                "be",
                "to",
                "of",
                "and",
                "a",
                "in",
                "that",
                "have",
                "i",
                "it",
                "for",
                "not",
                "on",
                "with",
                "he",
                "as",
                "you",
                "do",
                "at",
            }
            self.valid_words.update(common)

    def is_valid_word(self, word: str) -> bool:
        if len(word) < 3:
            return True
        if word.isupper() and 2 <= len(word) <= 5:
            return True
        return word.lower() in self.valid_words

    def suggest_correction(self, word: str, context: str = "") -> str | None:
        if self.is_valid_word(word):
            return None
        pattern_corrected = self.learner.apply_substitutions(word)
        if pattern_corrected != word and self.is_valid_word(pattern_corrected):
            return pattern_corrected
        for i, char in enumerate(word):
            if char in QWERTY_ADJACENT:
                for replacement in QWERTY_ADJACENT[char]:
                    corrected = word[:i] + replacement + word[i + 1 :]
                    if self.is_valid_word(corrected):
                        return corrected
        if word in self.learner.learned_corrections:
            return self.learner.learned_corrections[word]
        try:
            matches = get_close_matches(word.lower(), self.valid_words, n=1, cutoff=0.75)
            if matches:
                if word[0].isupper():
                    return matches[0].capitalize()
                return matches[0]
        except:
            pass
        return None

    def interactive_fix(self, word: str, line: str) -> str:
        print(f"\nUnknown word: '{word}'")
        print(f"Context: {line.strip()}")
        suggestion = self.suggest_correction(word)
        if suggestion:
            print(f"Suggested: '{suggestion}'", file=sys.stderr)
        while True:
            choice = input(f"Fix '{word}'? [y(es)/n(o)/e(dit)/l(earn)]: ").lower()
            if choice == "y" and suggestion:
                self.learner.learn_from_correction(word, suggestion, line)
                return suggestion
            elif (choice == "y" and not suggestion) or choice == "e":
                manual = input("Enter correction: ")
                self.learner.learn_from_correction(word, manual, line)
                return manual
            elif choice == "l":
                print(f"Learning '{word}' as valid word")
                self.valid_words.add(word.lower())
                self.learner.learned_corrections[word] = word
                return word
            elif choice == "n":
                return word

    def fix_file(self, path: Path) -> bool:
        try:
            with open(path, encoding="utf-8") as f:
                lines = f.readlines()
        except Exception as e:
            print(f"  Error reading {path}: {e}", file=sys.stderr)
            return False
        fixed_lines = []
        changes = 0
        word_pattern = re.compile(r"\b([a-zA-Z]+(?:[-\'][a-zA-Z]+)*)\b")
        for line_num, line in enumerate(lines, 1):
            fixed_line = line

            def replace_word(match):
                nonlocal changes
                word = match.group(1)
                if len(word) <= 2 or word.isupper():
                    return word
                if not self.is_valid_word(word):
                    correction = self.suggest_correction(word, line)
                    if correction:
                        changes += 1
                        if self.preview:
                            print(f"  Line {line_num}: '{word}' → '{correction}'", file=sys.stderr)
                        return correction
                    elif self.interactive_mode:
                        correction = self.interactive_fix(word, line)
                        if correction != word:
                            changes += 1
                        return correction
                return word

            fixed_line = word_pattern.sub(replace_word, line)
            fixed_lines.append(fixed_line)
        if changes > 0 and not self.preview:
            backup = path.with_suffix(path.suffix + ".bak")
            shutil.copy2(path, backup)
            with open(path, "w", encoding="utf-8") as f:
                f.writelines(fixed_lines)
            print(f"  Fixed {changes} typo(s) in {path}", file=sys.stderr)
        elif changes > 0 and self.preview:
            print(f"  Would fix {changes} typo(s) in {path}", file=sys.stderr)
        self.changes_made += changes
        return changes > 0

    def process_directory(self, cwd: str) -> None:
        root_path = Path(cwd)
        extensions = {".md", ".py", ".toml", ".json", ".html", ".css", ".js", ".txt"}
        for ext in extensions:
            for path in rglob(root_path, f"*{ext}"):
                if path.is_file():
                    self.files_processed += 1
                    print(f"\nProcessing: {path}", file=sys.stderr)
                    self.fix_file(path)
        print(f"\nSummary: Processed {self.files_processed} files", file=sys.stderr)
        print(f"Active patterns: {len(self.learner.substitution_patterns)}", file=sys.stderr)
        print(f"Learned corrections: {len(self.learner.learned_corrections)}", file=sys.stderr)
        if self.changes_made > 0:
            self.learner.save()


def main() -> None:
    parser = argparse.ArgumentParser(description="Auto-fix typos with pattern learning")
    parser.add_argument("--write", action="store_true", help="Actually apply fixes")
    parser.add_argument("--interactive", action="store_true", help="Interactive mode (learn from each fix)")
    parser.add_argument("--dir", type=str, default=".", help="Directory to process")
    parser.add_argument("--db", type=str, default="typo_patterns.json", help="Learning database file")
    parser.add_argument("--show-patterns", action="store_true", help="Show learned patterns and exit")
    args = parser.parse_args()
    if args.show_patterns:
        learner = PatternLearner(args.db)
        print(f"\nLearned Corrections ({len(learner.learned_corrections)}):")
        for wrong, correct in sorted(learner.learned_corrections.items()):
            print(f"  {wrong} → {correct} (seen {learner.error_frequency[wrong]} times)")
        print(f"\nActive Substitution Patterns ({len(learner.substitution_patterns)}):")
        for wrong, correct in sorted(learner.substitution_patterns.items()):
            if wrong in COMMON_SUBSTITUTIONS:
                print(f"  {wrong} → {correct} (default)")
            else:
                print(f"  {wrong} → {correct} (learned)")
        return
    fixer = TypoFixerWithLearning(preview=not args.write, learning_db=args.db)
    fixer.interactive_mode = args.interactive
    fixer.process_directory(args.dir)


if __name__ == "__main__":
    raise SystemExit(main())
