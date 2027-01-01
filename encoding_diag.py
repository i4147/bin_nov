#!/data/data/com.termux/files/usr/bin/env python
# remove ced
# optimize for speed in termyx
# add mp

"""PROMPT: Implement a CLI encoding-detection diagnostic that pushes one file through multiple detector backends, prints a box-drawing comparison table, computes a normalized consensus vote, and always persists a JSON report.

## Goal

Given a single file path on Termux/Android, run every available detection backend over the same bytes, compare their answers, and persist the full structured report as JSON. Heavy detectors may or may not be installed on the device, so a missing backend must degrade to a "Not Installed" row and a failing backend to an "ERROR" row; neither may kill the run. Three output modes: full table with consensus (default), table only, and raw JSON.

## Interface

- format_row(backend: str, encoding: str, confidence: str) -> str: one row rendered as "║ {backend:<24} ║ {encoding:<18} ║ {confidence:<12} ║".
- normalize_encoding_name(name: str | None) -> str | None: None for falsy input; otherwise strip, lowercase, replace underscores with hyphens; anything equal to "utf-8"/"utf8" or starting with "utf-8" collapses to "utf-8"; otherwise return the cleaned name.
- BACKENDS: ordered list of (key, is_available callable, detector callable) with keys in exactly this order: stdlib_tokenize, chardet, charset_normalizer, cchardet, bs4_unicode_dammit, python_magic, compact_enc_det. Each detector has signature (file_path: Path, raw_bytes: bytes) -> dict with keys "encoding" (str or None) and "confidence" (float or None):
  - stdlib_tokenize: tokenize.detect_encoding fed readline of the file opened in binary mode; confidence 1.0.
  - chardet and cchardet: the "encoding" and "confidence" fields of detect(raw_bytes).
  - charset_normalizer: from_bytes(raw_bytes).best(); if no match, encoding None and confidence 0.0; otherwise confidence = round(1.0 - match.chaos, 4).
  - bs4_unicode_dammit: UnicodeDammit(raw_bytes).original_encoding; confidence None.
  - python_magic: magic.Magic(mime_encoding=True).from_file(str(file_path)); reads from the path, not the bytes; confidence None.
  - compact_enc_det: ced.default_detector.detect(raw_bytes); confidence None.
- build_report(file_path: Path) -> dict: reads all bytes once; returns {"target_file": str(path), "file_size_bytes": len(raw_bytes), "results": {...}}. For each backend in order: unavailable yields {"status": "Not Installed"}; a raised exception yields {"error": str(exception)}; otherwise the detector dict. Finally an informational entry results["unicodeit"] = {"status": "Skipped (LaTeX tool)"} is always appended.
- add_consensus(report: dict) -> tuple[str, float, bool]: collect every truthy "encoding" from all results entries, normalized; majority vote via Counter.most_common(1); percentage = votes / total valid predictions * 100; has_mismatch is True when more than one unique normalized name appeared. With no valid predictions: "unknown", 0.0, False. Stores report["consensus"] = {"calculated_majority", "agreement_percentage" (rounded to 2), "has_mismatch_conflict"} and returns the same triple.
- render_table(report: dict, file_path: Path, *, show_consensus: bool) -> None: prints "Target File: {file_path.name} ({size} bytes)", then a three-column table (column widths 26, 20, 14) using double-line box-drawing borders; then, when show_consensus is true and a consensus exists, a majority line (encoding uppercased, agreement percentage to one decimal), followed by either a mismatch warning line or a clean-consensus line, then a closing rule.
- main(argv: list[str] | None = None) -> int

## Behavior & Invariants

- Table rows: an entry with "error" shows "ERROR: " plus the first 10 characters of the message as the encoding cell and "N/A" as confidence; an entry with "status" shows that status text; a normal entry shows str(encoding) or "None" and the confidence formatted to 4 decimals when it is an int or float, else "N/A".
- CLI (argparse, description "Unified encoding detection tool (consolidates detect_encoding, getenc, showenc)."): positional file (type Path); -m/--mode with choices ("table", "table-lite", "json"), default "table"; -r/--report (type Path, default Path("encoding_report.json")).
- Validation: if the target is not an existing regular file, print "Error: File '{path}' does not exist." to stderr and return 1. If building the report raises, print "Critical Error: Could not read file bytes: {e}" to stderr and return 1.
- Consensus is computed only in "table" mode.
- The JSON report is persisted in every mode: JSON with indent=4, UTF-8, written atomically.
- json mode prints json.dumps(report, indent=2) followed by "[+] Diagnostic report written to: {report path resolved}". table and table-lite modes render the table (with and without the consensus block respectively) followed by "[+] Complete structural report logged to: {report path resolved}".
- Success returns 0; entry point is raise SystemExit(main()) under the __main__ guard.

## Constraints

- ; from __future__ import annotations first.
- Stdlib: argparse, collections.Counter, json, pathlib.Path, sys, tokenize, typing (Any, Callable).
- Third-party used: bs4.UnicodeDammit, cchardet, ced, chardet, charset_normalizer, and python-magic (imported as magic). These are pinned dependencies; use them only through the calls listed above.
- Read the file bytes once and share them across detectors (python_magic is the deliberate exception, reading from the path). One backend's failure must never affect the others or the report shape.
- Keep the BACKENDS registry pattern (key, availability guard, detector) so backends stay pluggable and ordered.

## Known Issues

- The source invoked atomic_write without importing or defining it, which is a guaranteed NameError at runtime. Intended behavior: write the report atomically (write to a temp file, then replace the target), matching the dh helper contract atomic_write(path, data, encoding="utf-8") or an equivalent local helper. The spec mandates that atomic write with these semantics.
- Optional third-party imports are written unconditionally at module level, so one missing library crashes the whole tool at import time; this contradicts the registry's availability guards. Fixed behavior: guard each optional import so a missing library produces a "Not Installed" backend row instead of an ImportError.
"""

from __future__ import annotations
import argparse
from collections import Counter
import json
from pathlib import Path
import sys
import tokenize
from typing import Any, Callable

from dh import atomic_write

from bs4 import UnicodeDammit
import cchardet
import ced as _ced
import chardet
import charset_normalizer
import magic


def format_row(backend: str, encoding: str, confidence: str) -> str:
    return f"║ {backend:<24} ║ {encoding:<18} ║ {confidence:<12} ║"


def normalize_encoding_name(name: str | None) -> str | None:
    if not name:
        return None
    cleaned = name.strip().lower().replace("_", "-")
    if cleaned in ("utf-8", "utf8") or cleaned.startswith("utf-8"):
        return "utf-8"
    return cleaned


# --- Detection backends -----------------------------------------------------
def _detect_tokenize(file_path: Path, raw_bytes: bytes) -> dict:

    with open(file_path, "rb") as f:
        encoding, _ = tokenize.detect_encoding(f.readline)
    return {"encoding": encoding, "confidence": 1.0}


def _detect_chardet(file_path: Path, raw_bytes: bytes) -> dict:
    res = chardet.detect(raw_bytes)
    return {"encoding": res.get("encoding"), "confidence": res.get("confidence")}


def _detect_charset_normalizer(file_path: Path, raw_bytes: bytes) -> dict:
    match = charset_normalizer.from_bytes(raw_bytes).best()
    return {"encoding": match.encoding if match else None, "confidence": round(1.0 - match.chaos, 4) if match else 0.0}


def _detect_cchardet(file_path: Path, raw_bytes: bytes) -> dict:
    res = cchardet.detect(raw_bytes)
    return {"encoding": res.get("encoding"), "confidence": res.get("confidence")}


def _detect_unicode_dammit(file_path: Path, raw_bytes: bytes) -> dict:
    dammit = UnicodeDammit(raw_bytes)
    return {"encoding": dammit.original_encoding, "confidence": None}


def _detect_python_magic(file_path: Path, raw_bytes: bytes) -> dict:
    mime = magic.Magic(mime_encoding=True)
    return {"encoding": mime.from_file(str(file_path)), "confidence": None}


def _detect_ced(file_path: Path, raw_bytes: bytes) -> dict:
    return {"encoding": _ced.default_detector.detect(raw_bytes), "confidence": None}


# Registry: (report key, is_available callable, detector callable)
BACKENDS: list[tuple[str, Callable[[], bool], Callable[[Path, bytes], dict]]] = [
    ("stdlib_tokenize", lambda: True, _detect_tokenize),
    ("chardet", lambda: chardet is not None, _detect_chardet),
    ("charset_normalizer", lambda: charset_normalizer is not None, _detect_charset_normalizer),
    ("cchardet", lambda: cchardet is not None, _detect_cchardet),
    ("bs4_unicode_dammit", lambda: UnicodeDammit is not None, _detect_unicode_dammit),
    ("python_magic", lambda: magic is not None, _detect_python_magic),
    ("compact_enc_det", lambda: _ced is not None, _detect_ced),
]


# --- Core report builder ----------------------------------------------------
def build_report(file_path: Path) -> dict:
    raw_bytes = file_path.read_bytes()
    report = {"target_file": str(file_path), "file_size_bytes": len(raw_bytes), "results": {}}

    for key, available, detector in BACKENDS:
        if not available():
            report["results"][key] = {"status": "Not Installed"}
            continue
        try:
            report["results"][key] = detector(file_path, raw_bytes)
        except Exception as e:  # noqa: BLE001 — one backend must not kill the run
            report["results"][key] = {"error": str(e)}

    # Non-backend informational entry preserved from the originals
    report["results"]["unicodeit"] = {"status": "Skipped (LaTeX tool)"}
    return report


def add_consensus(report: dict) -> tuple[str, float, bool]:

    valid_predictions: list[str] = []
    unique_normalized: set[str] = set()

    for data in report["results"].values():
        enc = data.get("encoding")
        if enc:
            norm = normalize_encoding_name(enc)
            if norm:
                valid_predictions.append(norm)
                unique_normalized.add(norm)

    if valid_predictions:
        counts = Counter(valid_predictions)
        consensus_encoding, vote_count = counts.most_common(1)[0]
        consensus_percentage = (vote_count / len(valid_predictions)) * 100
        has_mismatch = len(unique_normalized) > 1
    else:
        consensus_encoding = "unknown"
        consensus_percentage = 0.0
        has_mismatch = False

    report["consensus"] = {
        "calculated_majority": consensus_encoding,
        "agreement_percentage": round(consensus_percentage, 2),
        "has_mismatch_conflict": has_mismatch,
    }
    return consensus_encoding, consensus_percentage, has_mismatch


# --- Output renderers -------------------------------------------------------
def render_table(report: dict, file_path: Path, *, show_consensus: bool) -> None:
    print(f"\nTarget File: {file_path.name} ({report['file_size_bytes']} bytes)")
    print("╔" + "═" * 26 + "╦" + "═" * 20 + "╦" + "═" * 14 + "╗")
    print(format_row("Detection Backend", "Detected Encoding", "Confidence"))
    print("╠" + "═" * 26 + "╬" + "═" * 20 + "╬" + "═" * 14 + "╣")

    for backend_key, data in report["results"].items():
        if "error" in data:
            enc, conf = f"ERROR: {data['error'][:10]}", "N/A"
        elif "status" in data:
            enc, conf = data["status"], "N/A"
        else:
            enc = str(data.get("encoding") or "None")
            c_val = data.get("confidence")
            conf = f"{c_val:.4f}" if isinstance(c_val, (int, float)) else "N/A"
        print(format_row(backend_key, enc, conf))

    print("╚" + "═" * 26 + "╩" + "═" * 20 + "╩" + "═" * 14 + "╝")

    if show_consensus and "consensus" in report:
        c = report["consensus"]
        pct = c["agreement_percentage"]
        print(f"║ CONSENSUS MAJORITY : {c['calculated_majority'].upper()} ({pct:.1f}% agreement)")
        if c["has_mismatch_conflict"]:
            print("║ WARNING            : ⚠️ Mismatch detected! Backends disagree on exact format configuration.")
        else:
            print("║ INTEGRITY STATUS   : ✅ Clean consensus match. All active backends agree.")
        print("╚" + "═" * 64)


# --- Entry point ------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:

    parser = argparse.ArgumentParser(
        description="Unified encoding detection tool (consolidates detect_encoding, getenc, showenc)."
    )
    parser.add_argument("file", type=Path, help="Path to the file to inspect.")
    parser.add_argument(
        "-m",
        "--mode",
        choices=("table", "table-lite", "json"),
        default="table",
        help="Output mode: 'table' (default, with consensus), 'table-lite' (table only), "
        "or 'json' (raw JSON to stdout).",
    )
    parser.add_argument(
        "-r",
        "--report",
        type=Path,
        default=Path("encoding_report.json"),
        help="Where to write the JSON report (default: encoding_report.json).",
    )
    args = parser.parse_args(argv)

    file_path: Path = args.file
    if not file_path.is_file():
        print(f"Error: File '{file_path}' does not exist.", file=sys.stderr)
        return 1

    try:
        report = build_report(file_path)
    except Exception as e:  # noqa: BLE001
        print(f"Critical Error: Could not read file bytes: {e}", file=sys.stderr)
        return 1

    if args.mode == "table":
        add_consensus(report)

    # Persist report (all modes write it, matching original behavior)
    atomic_write(args.report, json.dumps(report, indent=4), encoding="utf-8")

    if args.mode == "json":
        print(json.dumps(report, indent=2))
        print(f"\n[+] Diagnostic report written to: {args.report.resolve()}")
    elif args.mode == "table-lite":
        render_table(report, file_path, show_consensus=False)
        print(f"[+] Complete structural report logged to: {args.report.resolve()}")
    else:  # table
        render_table(report, file_path, show_consensus=True)
        print(f"[+] Complete structural report logged to: {args.report.resolve()}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
