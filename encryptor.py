#!/data/data/com.termux/files/usr/bin/env python
# File: crypt.py
from __future__ import annotations
import argparse
from os import urandom
from pathlib import Path
import random
import string

from fastwalk import walk_files


AES_BLOCK_SIZE = 16  # bytes (was 128 in encryptor.py — only valid as bits)
KEY_FILE = "key"


def random_key(length: int = 32) -> str:
    return "".join(random.choice(string.ascii_letters + string.digits) for _ in range(length))


def encrypt_file(path: Path, key: str) -> None:
    from cryptography.hazmat.backends import default_backend
    from cryptography.hazmat.primitives import padding
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    iv = urandom(AES_BLOCK_SIZE)
    cipher = Cipher(algorithms.AES(key.encode()), modes.CBC(iv), backend=default_backend())
    encryptor = cipher.encryptor()
    padder = padding.PKCS7(128).padder()
    padded = padder.update(path.read_bytes()) + padder.finalize()
    encrypted = encryptor.update(padded) + encryptor.finalize()
    path.write_bytes(iv + encrypted)


def decrypt_file(path: Path, key: str) -> None:
    from cryptography.hazmat.backends import default_backend
    from cryptography.hazmat.primitives import padding
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    raw = path.read_bytes()
    iv, ciphertext = raw[:AES_BLOCK_SIZE], raw[AES_BLOCK_SIZE:]
    cipher = Cipher(algorithms.AES(key.encode()), modes.CBC(iv), backend=default_backend())
    decryptor = cipher.decryptor()
    padded = decryptor.update(ciphertext) + decryptor.finalize()
    unpadder = padding.PKCS7(128).unpadder()
    data = unpadder.update(padded) + unpadder.finalize()
    path.write_bytes(data)


def main() -> None:
    parser = argparse.ArgumentParser(description="Encrypt or decrypt files in the current directory tree.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("-e", "--encrypt", action="store_true", help="Encrypt all files")
    group.add_argument("-d", "--decrypt", action="store_true", help="Decrypt all files")
    parser.add_argument("--key", help="Decryption key (required with -d)")
    args = parser.parse_args()

    if args.encrypt:
        key = random_key()
        print(f"Encryption key: {key}")
        with Path(KEY_FILE).open("a", encoding="utf-8") as f:
            f.write(key + "\n")
        action = encrypt_file
    else:
        if not args.key:
            raise SystemExit("Error: --key is required when using -d/--decrypt.")
        key = args.key
        action = decrypt_file

    script_name = Path(__file__).name
    for path_str in walk_files("."):
        path = Path(path_str)
        if not path.is_file():
            continue
        if path.name in (KEY_FILE, script_name):
            continue
        print(f"Processing {path}...")
        action(path, key)


if __name__ == "__main__":
    raise SystemExit(main())
