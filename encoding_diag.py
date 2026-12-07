#!/data/data/com.termux/files/usr/bin/env python
"""
encoding_diagnostics.py — Unified encoding detection tool.

Consolidates:
  - detect_encoding.py  (rich table + consensus analysis)
  - getenc.py           (JSON output to stdout + report file)
  - showenc.py          (rich table, no consensus analysis)

Usage:
    python encoding_diagnostics.py <path_to_file> [--mode MODE] [--report PATH]

Modes:
    table      Rich console table + consensus analysis (default; detect_encoding behavior)
    table-lite Rich console table only, no consensus (showenc behavior)
    json       Print full JSON report to stdout (getenc behavior)

Optional backends (each is used if installed):
    chardet, charset_normalizer, cchardet, bs4 (UnicodeDammit),
    python-magic, compact-encoding-detector (ced)
"""
from __future__ import annotations

import argparse
import json
import sys
import tokenize
from collections import Counter
from pathlib import Path
from typing import Any, Callable

# --- Optional backend imports (graceful degradation) ------------------------
try:
    import chardet
except ImportError:
    chardet: Any = None

try:
    import charset_normalizer
except ImportError:
    charset_normalizer: Any = None

try:
    import cchardet
except ImportError:
    cchardet: Any = None

try:
    from bs4 import UnicodeDammit
except ImportError:
    UnicodeDammit: Any = None

try:
    import magic
except ImportError:
    magic: Any = None

try:
    import ced as _ced
    ced: Any = _ced
except ImportError:
    ced: Any = None


# --- Helpers ----------------------------------------------------------------
def format_row(backend: str, encoding: str, confidence: str) -> str:
    return f"║ {backend:<24} ║ {encoding:<18} ║ {confidence:<12} ║"


def normalize_encoding_name(name: str | None) -> str | None:
    if not name:
        return None
    cleaned = name.strip().lower().replace("_", "-")
    if cleaned in ("utf-8", "utf8") or cleaned.startswith("utf-8"):
        return "utf-8"
    return cleaned


def atomic_write(path: Path, data: str, encoding: str = "utf-8") -> None:
    """Write atomically; falls back gracefully if dh.atomic_write is unavailable."""
    try:
        from dh import atomic_write as _dh_atomic_write
        _dh_atomic_write(path, data, encoding=encoding)
        return
    except ImportError:
        pass
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(data, encoding=encoding)
    tmp.replace(path)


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
    return {
        "encoding": match.encoding if match else None,
        "confidence": round(1.0 - match.chaos, 4) if match else 0.0,
    }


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
    return {"encoding": ced.default_detector.detect(raw_bytes), "confidence": None}


# Registry: (report key, is_available callable, detector callable)
BACKENDS: list[tuple[str, Callable[[], bool], Callable[[Path, bytes], dict]]] = [
    ("stdlib_tokenize",     lambda: True,                _detect_tokenize),
    ("chardet",             lambda: chardet is not None, _detect_chardet),
    ("charset_normalizer",  lambda: charset_normalizer is not None, _detect_charset_normalizer),
    ("cchardet",            lambda: cchardet is not None, _detect_cchardet),
    ("bs4_unicode_dammit",  lambda: UnicodeDammit is not None, _detect_unicode_dammit),
    ("python_magic",        lambda: magic is not None,   _detect_python_magic),
    ("compact_enc_det",     lambda: ced is not None,     _detect_ced),
]


# --- Core report builder ----------------------------------------------------
def build_report(file_path: Path) -> dict:
    raw_bytes = file_path.read_bytes()
    report = {
        "target_file": str(file_path),
        "file_size_bytes": len(raw_bytes),
        "results": {},
    }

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
        "--mode",
        choices=("table", "table-lite", "json"),
        default="table",
        help="Output mode: 'table' (default, with consensus), 'table-lite' (table only), "
             "or 'json' (raw JSON to stdout).",
    )
    parser.add_argument(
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
