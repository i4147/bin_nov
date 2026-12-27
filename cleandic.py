#!/data/data/com.termux/files/usr/bin/env python
import json
import sys
from pathlib import Path
from collections import defaultdict


def main():
    if len(sys.argv) != 2:
        print(f"Usage: {sys.argv[0]} <dic.json>")
        sys.exit(1)

    json_path = Path(sys.argv[1])

    if not json_path.is_file():
        print(f"Error: file not found: {json_path}")
        sys.exit(1)

    with json_path.open("r", encoding="utf-8") as f:
        data = json.load(f)

    if isinstance(data, dict):
        items = list(data.items())
    elif isinstance(data, list):
        items = [(entry["orig"], entry["translated"]) for entry in data]
    else:
        print("Error: unsupported JSON structure (expected dict or list).")
        sys.exit(1)

    good = []
    failed = []
    good2 = defaultdict(list)
    for orig, translated in items:
        if orig == translated:
            failed.append(orig)
        else:
            good.append((orig, translated))
            good2[orig].append(translated)

    if isinstance(data, dict):
        good_data = dict(good)
    else:
        good_data = [{"orig": o, "translated": t} for o, t in good]

    with json_path.open("w", encoding="utf-8") as f:
        json.dump(good_data, f, ensure_ascii=False, indent=2)

    with open("unified.json", "w") as f:
        json.dump(good2, f, indent=2, ensure_ascii=False)
    print(f"Kept {len(good)} records in {json_path}")

    if not failed:
        print("No failed records — skipped creating failed.txt")
        return

    failed_path = json_path.with_name("failed.txt")

    if failed_path.exists():
        existing = failed_path.read_text(encoding="utf-8")
        with failed_path.open("a", encoding="utf-8") as f:
            if existing and not existing.endswith("\n"):
                f.write("\n")
            f.write("\n".join(failed))
            f.write("\n")
        print(f"Appended {len(failed)} failed records to {failed_path}")
    else:
        with failed_path.open("w", encoding="utf-8") as f:
            f.write("\n".join(failed))
            f.write("\n")
        print(f"Wrote {len(failed)} failed records to {failed_path}")


if __name__ == "__main__":
    raise SystemExit(main())
