#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement a cryptography utility with AES-CBC file encryption/decryption subcommands, Morse code encode/decode, and a dictionary-based ZIP password cracker.

## Goal
Termux CLI (python crypto_text_tool.py). aes-encrypt / aes-decrypt transform exactly the named files (never a whole directory), morse converts text or files between text and Morse, zip-crack tests a wordlist against a password-protected zip with optional parallelism.

## Interface
argparse, default prog, description "AES files, Morse code, ZIP password tester."; subparsers dest command required, each setting handler; main returns int(handler(args)).
aes-encrypt/aes-decrypt (same arguments): files positional nargs "+" type Path; -k/--key default None; -I/--in-place store_true (overwrite inputs; default adds or drops the .enc suffix).
morse: mode positional choices encode,decode; text positional nargs "?" default "" (or use -i FILE); -i/--input type Path default None; -o/--output type Path default None.
zip-crack: zip_file positional type Path; -w/--wordlist type Path default wordlist.txt; -j/--workers type int default os.cpu_count() or 1; -b/--batch-size type int default DEFAULT_BATCH.
Constants: AES_BLOCK_SIZE = 16 (AES-CBC IV byte length); KEY_ALPHABET = ASCII letters plus digits; DEFAULT_BATCH = 2000; MORSE maps A-Z, digits and space (space becomes the slash word separator) to standard Morse; MORSE_REVERSE inverts it.
Functions: random_key(length: int = 32) -> str (secrets.choice over KEY_ALPHABET); aes_key_bytes(key: str) -> bytes; load_crypto() -> tuple[Any, Any, Any] returning (Cipher, algorithms, modes), the padding module, modes; aes_encrypt_blob(data: bytes, key: str) -> bytes; aes_decrypt_blob(blob: bytes, key: str) -> bytes; text_to_morse(text: str) -> str; morse_to_text(morse: str) -> str; cmd_aes/cmd_morse/cmd_zip_crack(args: argparse.Namespace) -> int; try_batch(job: tuple[Path, list[str]]) -> tuple[str | None, int]; wordlist_batches(path: Path, batch_size: int) -> Iterator[list[str]]; build_parser() -> argparse.ArgumentParser; main(argv: Sequence[str] | None = None) -> int.
Third-party contracts: cryptography.hazmat.primitives.ciphers (Cipher, algorithms.AES, modes.CBC) and padding.PKCS7; dh.atomic_write (bytes or text).

## Behavior and Invariants
Keys are the raw UTF-8 bytes of the passphrase; lengths other than 16, 24 or 32 raise SystemExit "Error: key must be 16, 24 or 32 bytes (got {n}); omit --key to generate one". Encrypting without -k generates a 32-character key, printing "Generated key (save it!): {key}" once.
Blob format: 16 random IV bytes (os.urandom) then AES-CBC ciphertext of PKCS7(128)-padded plaintext; decryption takes the first 16 bytes as IV and unpads, so wrong keys or corruption surface as ValueError.
cmd_aes: decrypting without a key prints "Error: --key is required for decryption." to stderr, return 2. A non-file named on the command line prints "skip (not a file): {path}" and continues. Outputs: encryption appends ".enc" to the suffix; decryption strips a trailing ".enc" or appends ".dec" otherwise; -I overwrites the input. Writes via atomic_write; success prints "{path} -> {output}"; failures print "failed: {path}: {exc}" to stderr, counted. Returns 1 when any file failed, else 0.
Morse: encoding upper-cases, maps known characters, joins codes with single spaces, passing unknowns through; decoding splits on spaces, drops empty tokens, maps codes back, passes unknowns through, strips the result. -i reads the file as UTF-8 replacing the text argument; -o writes via atomic_write and prints "Wrote {output}", else the result prints to stdout. Returns 0.
zip-crack: zip and wordlist must both exist (stderr "Error: zip file and wordlist must both exist.", return 1); warn when no member carries the encrypted flag bit. The wordlist is read UTF-8 errors ignored, stripped, blanks dropped, yielded in batch_size batches. try_batch opens the archive's first member with each candidate password and reads one byte; success returns (password, tested count); wrong-password failures (RuntimeError, BadZipFile, NotImplementedError, OSError) advance to the next candidate; an unreadable archive ends the batch. ProcessPoolExecutor with -j workers, one future per batch; results consumed as completed, counting tested passwords; on success remaining futures are cancelled, loop breaks. Reports "Tested {n:,} passwords in {elapsed:.1f}s ({rate:.0f}/s)"; success prints "SUCCESS: password is {found!r}", return 0, else "FAILED: password not in wordlist.", return 1.
try_batch and the batch iterator must be module-level for worker pickling.

## Known Issues
The original imported the cryptography primitives at module top level while load_crypto wrapped only a no-op try block, so the missing-dependency message never triggered (import-time traceback instead). The cryptography imports must live inside load_crypto so a missing package raises SystemExit "Missing optional dependency 'cryptography'. Install: pip install cryptography".

## Constraints
Stdlib: argparse, collections.abc, itertools, os, pathlib, secrets, string, sys, time, typing, zipfile, concurrent.futures. Third-party: cryptography as above (imported lazily); dh.atomic_write. Shebang and annotations future import required.
"""

from __future__ import annotations
import argparse
from collections.abc import Iterator, Sequence
from itertools import islice
import os
from pathlib import Path
import secrets
import string
import sys
import time
from typing import TYPE_CHECKING, Any

from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from dh import atomic_write


AES_BLOCK_SIZE: int = 16
KEY_ALPHABET: str = string.ascii_letters + string.digits
DEFAULT_BATCH: int = 2000

MORSE: dict[str, str] = {
    "A": ".-",
    "B": "-...",
    "C": "-.-.",
    "D": "-..",
    "E": ".",
    "F": "..-.",
    "G": "--.",
    "H": "....",
    "I": "..",
    "J": ".---",
    "K": "-.-",
    "L": ".-..",
    "M": "--",
    "N": "-.",
    "O": "---",
    "P": ".--.",
    "Q": "--.-",
    "R": ".-.",
    "S": "...",
    "T": "-",
    "U": "..-",
    "V": "...-",
    "W": ".--",
    "X": "-..-",
    "Y": "-.--",
    "Z": "--..",
    "1": ".----",
    "2": "..---",
    "3": "...--",
    "4": "....-",
    "5": ".....",
    "6": "-....",
    "7": "--...",
    "8": "---..",
    "9": "----.",
    "0": "-----",
    " ": "/",
}
MORSE_REVERSE: dict[str, str] = {code: char for char, code in MORSE.items()}


# ------------------------------------------------------------------- AES
def random_key(length: int = 32) -> str:
    """Generate a random alphanumeric key (32 chars = AES-256)."""

    return "".join(secrets.choice(KEY_ALPHABET) for _ in range(length))


def aes_key_bytes(key: str) -> bytes:
    """Validate and encode an AES key string."""
    raw: bytes = key.encode()
    if len(raw) not in (16, 24, 32):
        msg = f"Error: key must be 16, 24 or 32 bytes (got {len(raw)}); omit --key to generate one"
        raise SystemExit(msg)
    return raw


def load_crypto() -> tuple[Any, Any, Any]:
    """Lazy-import (Cipher, padding-module, modes-module) helpers."""
    try:
        pass
    except ImportError:
        msg = "Missing optional dependency 'cryptography'. Install: pip install cryptography"
        raise SystemExit(msg) from None
    return (Cipher, algorithms, modes), padding, modes


def aes_encrypt_blob(data: bytes, key: str) -> bytes:
    """Return ``iv || AES-CBC(PKCS7(data))``."""

    (cipher_cls, algorithms, modes), padding, _ = load_crypto()
    iv: bytes = os.urandom(AES_BLOCK_SIZE)
    cipher = cipher_cls(algorithms.AES(aes_key_bytes(key)), modes.CBC(iv))
    padder = padding.PKCS7(128).padder()
    padded: bytes = padder.update(data) + padder.finalize()
    encryptor = cipher.encryptor()
    return iv + encryptor.update(padded) + encryptor.finalize()


def aes_decrypt_blob(blob: bytes, key: str) -> bytes:
    """Inverse of :func:`aes_encrypt_blob`."""
    (cipher_cls, algorithms, modes), padding, _ = load_crypto()
    iv, ciphertext = blob[:AES_BLOCK_SIZE], blob[AES_BLOCK_SIZE:]
    cipher = cipher_cls(algorithms.AES(aes_key_bytes(key)), modes.CBC(iv))
    decryptor = cipher.decryptor()
    padded: bytes = decryptor.update(ciphertext) + decryptor.finalize()
    unpadder = padding.PKCS7(128).unpadder()
    return unpadder.update(padded) + unpadder.finalize()


def cmd_aes(args: argparse.Namespace) -> int:
    """Encrypt or decrypt each named file (never the whole directory)."""

    key: str = args.key or (random_key() if args.command == "aes-encrypt" else "")
    if not key:
        print("Error: --key is required for decryption.", file=sys.stderr)
        return 2
    if args.key is None and args.command == "aes-encrypt":
        print(f"Generated key (save it!): {key}")
    failed: int = 0
    for path in args.files:
        if not path.is_file():
            print(f"skip (not a file): {path}")
            continue
        try:
            if args.command == "aes-encrypt":
                output: Path = path if args.in_place else path.with_suffix(path.suffix + ".enc")
                atomic_write(output, aes_encrypt_blob(path.read_bytes(), key))
            else:
                output = path if args.in_place else Path(str(path).removesuffix(".enc") or str(path) + ".dec")
                atomic_write(output, aes_decrypt_blob(path.read_bytes(), key))
            print(f"{path} -> {output}")
        except Exception as exc:  # ValueError from bad padding, OSError, ...
            print(f"failed: {path}: {exc}", file=sys.stderr)
            failed += 1
    return 1 if failed else 0


# ----------------------------------------------------------------- Morse
def text_to_morse(text: str) -> str:
    """Encode text as Morse (unknown characters pass through)."""
    return " ".join(MORSE.get(char, char) for char in text.upper())


def morse_to_text(morse: str) -> str:
    """Decode Morse (``/`` = space; unknown codes pass through)."""
    return "".join(MORSE_REVERSE.get(code, code) for code in morse.split(" ") if code).strip()


def cmd_morse(args: argparse.Namespace) -> int:
    """Run the ``morse`` subcommand."""

    source: str = args.text
    if args.input is not None:
        source = args.input.read_text(encoding="utf-8")
    result: str = text_to_morse(source) if args.mode == "encode" else morse_to_text(source)
    if args.output is not None:
        atomic_write(args.output, result, encoding="utf-8")
        print(f"Wrote {args.output}")
    else:
        print(result)
    return 0


# ------------------------------------------------------------- zip crack
def try_batch(job: tuple[Path, list[str]]) -> tuple[str | None, int]:
    """Test a batch of passwords against the first zip member."""

    import zipfile

    zip_path, passwords = job
    tested: int = 0
    try:
        with zipfile.ZipFile(zip_path) as archive:
            first: str = archive.filelist[0].filename
            for password in passwords:
                tested += 1
                try:
                    with archive.open(first, pwd=password.encode()) as handle:
                        handle.read(1)
                    return password, tested
                except (RuntimeError, zipfile.BadZipFile, NotImplementedError, OSError):
                    continue
    except OSError:
        pass
    return None, tested


def wordlist_batches(path: Path, batch_size: int) -> Iterator[list[str]]:
    """Yield non-empty stripped passwords in batches."""

    with path.open(encoding="utf-8", errors="ignore") as handle:
        while batch := [line.strip() for line in islice(handle, batch_size) if line.strip()]:
            yield batch


def cmd_zip_crack(args: argparse.Namespace) -> int:
    """Dictionary-attack a password-protected zip file."""

    from concurrent.futures import ProcessPoolExecutor, as_completed
    import zipfile

    if not args.zip_file.is_file() or not args.wordlist.is_file():
        print("Error: zip file and wordlist must both exist.", file=sys.stderr)
        return 1
    with zipfile.ZipFile(args.zip_file) as archive:
        if not any(info.flag_bits & 1 for info in archive.infolist()):
            print("Warning: zip does not look password-protected.")
    started: float = time.time()
    tested_total: int = 0
    found: str | None = None
    jobs: list[tuple[Path, list[str]]] = [(args.zip_file, b) for b in wordlist_batches(args.wordlist, args.batch_size)]
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(try_batch, job) for job in jobs]
        for future in as_completed(futures):
            password, tested = future.result()
            tested_total += tested
            if password is not None:
                found = password
                for other in futures:
                    other.cancel()
                break
    elapsed: float = time.time() - started
    print(f"Tested {tested_total:,} passwords in {elapsed:.1f}s ({tested_total / max(elapsed, 0.001):.0f}/s)")
    if found is not None:
        print(f"SUCCESS: password is {found!r}")
        return 0
    print("FAILED: password not in wordlist.")
    return 1


def build_parser() -> argparse.ArgumentParser:
    """Create the command-line parser."""

    parser = argparse.ArgumentParser(description="AES files, Morse code, ZIP password tester.")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("aes-encrypt", "aes-decrypt"):
        child = sub.add_parser(name, help=f"{name} files with AES-CBC")
        child.add_argument("files", nargs="+", type=Path, help="Files to process (explicit list)")
        child.add_argument("-k", "--key", default=None, help="16/24/32-byte key (generated for encrypt if omitted)")
        child.add_argument("-I", "--in-place", action="store_true", help="Overwrite inputs (default: add/drop .enc)")
        child.set_defaults(handler=cmd_aes)
    mo = sub.add_parser("morse", help="Encode/decode Morse code")
    mo.add_argument("mode", choices=("encode", "decode"))
    mo.add_argument("text", nargs="?", default="", help="Text/Morse string (or use -i FILE)")
    mo.add_argument("-i", "--input", type=Path, default=None, help="Read input from file")
    mo.add_argument("-o", "--output", type=Path, default=None, help="Write result to file")
    mo.set_defaults(handler=cmd_morse)
    zc = sub.add_parser("zip-crack", help="Test a wordlist against a zip password")
    zc.add_argument("zip_file", type=Path)
    zc.add_argument("-w", "--wordlist", type=Path, default=Path("wordlist.txt"))
    zc.add_argument("-j", "--workers", type=int, default=os.cpu_count() or 1)
    zc.add_argument("-b", "--batch-size", type=int, default=DEFAULT_BATCH)
    zc.set_defaults(handler=cmd_zip_crack)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point."""

    args: argparse.Namespace = build_parser().parse_args(argv)
    return int(args.handler(args))


if __name__ == "__main__":
    raise SystemExit(main())
