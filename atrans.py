#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a resilient word-list translator CLI that maps an input text file to a JSON dictionary via the first usable translation backend (translate, deep_translator, or googletrans), with worker threads, retries, resume, and crash-safe saves.

## Goal
Read a file with one word per line, translate every word from a source to a target language, and store word -> translation in a JSON object file. Backends are tried in priority order with automatic fallback; failed words are appended to a side file and never enter the JSON; progress is saved periodically and on Ctrl+C, and a rerun resumes where it stopped. Termux CLI.

## Interface
Logging (configured at import): remove loguru's default sinks; add a rotating file sink translate_words.log (level DEBUG, rotation 10 MB, retention 5, utf-8, format with timestamp, level, and thread name) and a stderr sink (level ERROR, colored level plus message).
Constants: FALLBACK_ORDER = ("translate", "deep_translator", "googletrans"); MAX_RETRIES = 3; _BACKEND_FACTORIES maps each name to its factory.
BackendError(Exception) - raised when a backend cannot be imported or initialized.
Backend factories (each takes source, target, script_path and returns call(text) -> str):
- translate: import translate; when the module file equals script_path raise BackendError (a local translate.py shadows the package; the message tells the user to rename the script); pick attribute Translator or GoogleTranslator; upstream Translator is called as Translator(from_lang=source, to_lang=target).translate(text), fork-style GoogleTranslator as GoogleTranslator(source=source, target=target).translate(text).
- deep_translator: from deep_translator import GoogleTranslator; call GoogleTranslator(source=source, target=target).translate(text).
- googletrans: one shared googletrans.Translator() instance guarded by a threading.Lock (calls serialized); call translate(text, src=source, dest=target).text.
TranslatorWrapper(preferred, source, target, script_path): candidates are the preferred backend followed by the remaining FALLBACK_ORDER entries; each factory runs inside try/except BackendError (failures logged as warnings "Backend '{name}' unavailable: {err}"); the first success sets self.backend_name and self._call, printing a fallback notice when it is not the preferred one (warning-sign emoji prefix). If none work: print "Error: no usable translation backend found." plus one "  - {name}: {err}" line per candidate, then install hints (pip install translate, deep_translator, googletrans==4.0.0rc1) to stderr, and sys.exit(1). Method translate(self, text) delegates to _call.
Persistence helpers: load_progress(out_path) -> dict (empty dict when missing, unreadable, or corrupt JSON, with a warning log); save_output(out_path, data, lock) - json.dump with ensure_ascii=False, indent=2 to out_path plus a .tmp suffix, then os.replace (atomic); append_failed(failed_path, word, lock) - append one word per line under the lock.
parse_args() -> Namespace; main(); entry raise SystemExit(main()).
CLI: -i/--input default words.txt; -o/--output default words.json; --failed default failed.txt; -s/--source default fr; -t/--target default en; -b/--backend choices FALLBACK_ORDER default translate; -w/--workers int default 4; -d/--delay float default 0.3; --save-every int default 100; --no-continue store_true.

## Behavior & Invariants
main: missing input file prints "Error: Input file '{path}' not found." and sys.exit(1). Words are stripped non-empty lines. Unless --no-continue, load_progress seeds the results and pending is words not yet present ("Resuming: {n} words already translated." when resuming); nothing pending prints "Nothing to translate. Done." and returns. Print a status line (backend, workers, delay, save interval, retries) and "Words to translate: {n}".
Worker task (ThreadPoolExecutor with args.workers threads, futures consumed via as_completed): per attempt, up to MAX_RETRIES: sleep args.delay, call the backend; an empty result or one that casefolds equal to the input is a failure ("identity translation"); exceptions and failures log "Attempt {i}/{MAX_RETRIES} failed for '{word}': {err}"; between attempts sleep delay multiplied by (attempt + 1). All attempts failed -> log error, return (word, None); success prints "  -> '{word}' returned '{text}'" under the print lock and returns (word, text).
Main-loop bookkeeping: a counter lock increments completion; failures append to the failed file and print "[{n}/{total}] ✗ {word} (failed -> {failed_path})"; successes store into results and print "[{n}/{total}] ✓ {word} -> {text}". Every save_every-th completion calls save_output and prints a floppy-disk-emoji saved-progress line. On KeyboardInterrupt: save progress, print the interrupt and "Progress saved to {out}. Run again to resume." messages, sys.exit(0). Normal end: final save_output, "✅ Done! Translated {n} words total.", "Output: {path}", and when the failed file exists its non-empty line count ("Failed words ({n}): {path}").
Locks: separate locks for saving, counting, printing, and failed-append; the results dict is mutated only from the main thread.

## Constraints
Stdlib: argparse, json, os, sys, threading, time, concurrent.futures (imported inside main). Third-party: loguru; translate / deep_translator / googletrans are optional and imported ONLY inside their factories, so a missing library must surface as a BackendError fallback, never a crash. Keep the fallback chain, the atomic tmp-plus-os.replace saves, the resume-from-JSON behavior, and the retry-with-backoff scheme. Shebang: #!/data/data/com.termux/files/usr/bin/env python (this module has no from __future__ import); main guarded.

## Known Issues
Each factory contains a dead "try: pass / except ImportError" wrapper that can never fire; the intended behavior, specified above, is that an ImportError during the backend import is converted into BackendError so the fallback chain proceeds.
"""

import argparse
import json
import os
import sys
import threading
import time

from loguru import logger


logger.remove()
logger.add(
    "translate_words.log",
    level="DEBUG",
    rotation="10 MB",
    retention=5,
    encoding="utf-8",
    format="{time:YYYY-MM-DD HH:mm:ss.SSS} | {level:<8} | {thread.name} | {message}",
)
logger.add(sys.stderr, level="ERROR", format="<red>{level}</red>: {message}")

FALLBACK_ORDER = ("translate", "deep_translator", "googletrans")

MAX_RETRIES = 3


class BackendError(Exception):
    pass


def _make_translate(source, target, script_path):
    import translate

    try:
        pass
    except ImportError as e:
        raise BackendError(f"cannot import 'translate': {e}")

    mod_file = os.path.abspath(getattr(translate, "__file__", "") or "")
    if mod_file and mod_file == os.path.abspath(script_path):
        raise BackendError(
            "'translate' resolves to this script itself (rename the script to avoid shadowing the package)"
        )

    cls = getattr(translate, "Translator", None) or getattr(translate, "GoogleTranslator", None)
    if cls is None:
        raise BackendError("'translate' module exposes neither 'Translator' nor 'GoogleTranslator'")

    if cls.__name__ == "Translator":

        def call(text, cls=cls, source=source, target=target):
            return cls(from_lang=source, to_lang=target).translate(text)

    else:

        def call(text, cls=cls, source=source, target=target):
            return cls(source=source, target=target).translate(text)

    return call


def _make_deep_translator(source, target, _script_path):
    from deep_translator import GoogleTranslator

    try:
        pass
    except ImportError as e:
        raise BackendError(f"cannot import 'deep_translator': {e}")

    def call(text, cls=GoogleTranslator, source=source, target=target):

        return cls(source=source, target=target).translate(text)

    return call


def _make_googletrans(source, target, _script_path):
    from googletrans import Translator

    try:
        pass
    except ImportError as e:
        raise BackendError(f"cannot import 'googletrans': {e}")

    lock = threading.Lock()
    inst = Translator()

    def call(text, inst=inst, lock=lock, source=source, target=target):
        with lock:
            return inst.translate(text, src=source, dest=target).text

    return call


_BACKEND_FACTORIES = {
    "translate": _make_translate,
    "deep_translator": _make_deep_translator,
    "googletrans": _make_googletrans,
}


class TranslatorWrapper:
    def __init__(self, preferred, source, target, script_path):
        self.source = source
        self.target = target
        self.backend_name = None
        self._call = None

        candidates = [preferred] + [b for b in FALLBACK_ORDER if b != preferred]

        errors = []
        for name in candidates:
            factory = _BACKEND_FACTORIES.get(name)
            if factory is None:
                errors.append((name, "unknown backend"))
                continue
            try:
                self._call = factory(source, target, script_path)
            except BackendError as e:
                errors.append((name, str(e)))
                logger.warning("Backend '{}' unavailable: {}", name, e)
                continue

            self.backend_name = name
            if name != preferred:
                print(f"⚠️  Backend '{preferred}' unavailable — falling back to '{name}'.")
            logger.info("Using backend '{}'", name)
            return

        print("Error: no usable translation backend found.", file=sys.stderr)
        for name, err in errors:
            print(f"  - {name}: {err}", file=sys.stderr)
            logger.error("Backend '{}' failed: {}", name, err)
        print("\nInstall at least one of:", file=sys.stderr)
        print("  pip install translate", file=sys.stderr)
        print("  pip install deep_translator", file=sys.stderr)
        print("  pip install googletrans==4.0.0rc1", file=sys.stderr)
        sys.exit(1)

    def translate(self, text):
        return self._call(text)


def load_progress(out_path):
    if not os.path.exists(out_path):
        return {}
    try:
        with open(out_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            return data
    except (json.JSONDecodeError, IOError) as e:
        logger.warning("Could not read existing output file {}: {}", out_path, e)
    return {}


def save_output(out_path, data, lock):
    with lock:
        tmp_path = out_path + ".tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp_path, out_path)


def append_failed(failed_path, word, lock):
    with lock:
        with open(failed_path, "a", encoding="utf-8") as f:
            f.write(word + "\n")


def parse_args():
    parser = argparse.ArgumentParser(description="Translate a word list file line by line to JSON.")

    parser.add_argument(
        "-i", "--input", default="words.txt", help="Input file with one word per line (default: words.txt)"
    )
    parser.add_argument("-o", "--output", default="words.json", help="Output JSON file (default: words.json)")
    parser.add_argument(
        "--failed", default="failed.txt", help="File collecting words that failed all retries (default: failed.txt)"
    )

    parser.add_argument("-s", "--source", default="fr", help="Source language code (default: fr)")
    parser.add_argument("-t", "--target", default="en", help="Target language code (default: en)")

    parser.add_argument(
        "-b",
        "--backend",
        default="translate",
        choices=FALLBACK_ORDER,
        help="Preferred translation backend (default: translate); falls back automatically if unusable",
    )

    parser.add_argument("-w", "--workers", type=int, default=4, help="Number of concurrent worker threads (default: 4)")
    parser.add_argument(
        "-d", "--delay", type=float, default=0.3, help="Delay in seconds between requests per worker (default: 0.3)"
    )

    parser.add_argument("--save-every", type=int, default=100, help="Save the output file every N words (default: 100)")
    parser.add_argument(
        "--no-continue", action="store_true", help="Do not resume from a previous job; start from scratch"
    )
    return parser.parse_args()


def main():
    from concurrent.futures import ThreadPoolExecutor, as_completed

    args = parse_args()

    input_path = args.input
    out_path = args.output
    failed_path = args.failed

    if not os.path.exists(input_path):
        print(f"Error: Input file '{input_path}' not found.")
        sys.exit(1)

    with open(input_path, "r", encoding="utf-8") as f:
        words = [line.strip() for line in f if line.strip()]

    print(f"Loaded {len(words)} words from {input_path}")
    print(f"Source -> target: {args.source} -> {args.target}")

    results = {} if args.no_continue else load_progress(out_path)
    if results:
        print(f"Resuming: {len(results)} words already translated.")

    pending = [w for w in words if w not in results]

    if not pending:
        print("Nothing to translate. Done.")
        return

    translator = TranslatorWrapper(preferred=args.backend, source=args.source, target=args.target, script_path=__file__)
    print(
        f"Backend: {translator.backend_name} | "
        f"Workers: {args.workers} | Delay: {args.delay}s | "
        f"Save every: {args.save_every} | Retries: {MAX_RETRIES}"
    )
    print(f"Words to translate: {len(pending)}")

    save_lock = threading.Lock()
    counter_lock = threading.Lock()
    print_lock = threading.Lock()
    failed_lock = threading.Lock()
    completed_count = [0]
    total_pending = len(pending)

    def translate_word(word):
        for attempt in range(1, MAX_RETRIES + 1):
            try:
                time.sleep(args.delay)

                raw = translator.translate(word)
                text = "" if raw is None else str(raw).strip()

                if not text:
                    raise ValueError("empty translation")
                if text.casefold() == word.casefold():
                    raise ValueError(f"identity translation returned: {text!r}")

                with print_lock:
                    print(f"  → {word!r} returned {text!r}")
                return word, text

            except Exception as e:
                logger.warning("Attempt {}/{} failed for {!r}: {}", attempt, MAX_RETRIES, word, e)
                if attempt < MAX_RETRIES:
                    time.sleep(args.delay * (attempt + 1))

        logger.error("All {} attempts failed for {!r}", MAX_RETRIES, word)
        return word, None

    try:
        with ThreadPoolExecutor(max_workers=args.workers) as executor:
            futures = {executor.submit(translate_word, w): w for w in pending}

            for future in as_completed(futures):
                word, translation = future.result()

                with counter_lock:
                    completed_count[0] += 1
                    count = completed_count[0]

                if translation is None:
                    append_failed(failed_path, word, failed_lock)
                    with print_lock:
                        print(f"[{count}/{total_pending}] ✗ {word} (failed -> {failed_path})")
                else:
                    results[word] = translation
                    with print_lock:
                        print(f"[{count}/{total_pending}] ✓ {word} -> {translation}")

                if count % args.save_every == 0:
                    save_output(out_path, results, save_lock)
                    with print_lock:
                        print(f"  💾 Saved progress ({count}/{total_pending})")

    except KeyboardInterrupt:
        print("\n\n⚠️  Interrupted by user. Saving progress...")
        save_output(out_path, results, save_lock)
        print(f"Progress saved to {out_path}. Run again to resume.")
        logger.info("Interrupted by user; saved {} entries", len(results))
        sys.exit(0)

    save_output(out_path, results, save_lock)
    print(f"\n✅ Done! Translated {len(results)} words total.")
    print(f"Output: {out_path}")
    if os.path.exists(failed_path):
        with open(failed_path, "r", encoding="utf-8") as f:
            failed_count = sum(1 for _ in f if _.strip())
        print(f"Failed words ({failed_count}): {failed_path}")


if __name__ == "__main__":
    raise SystemExit(main())
