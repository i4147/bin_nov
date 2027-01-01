#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Merge every pickled DataFrame in the current directory into one deduplicated JSON file.

## Goal
Scan the current directory (non-recursive, sorted glob "*.pkl"), load each pickle, keep only pandas DataFrames, concatenate them with ignore_index=True, drop duplicate rows, and write merged_deduped.json: a UTF-8 JSON array of row records.

## Interface
- load_pkl_file(filepath): opens the file in binary mode and pickle.loads it. Returns the DataFrame when the unpickled object is a pandas DataFrame; otherwise prints a warning naming the file and the unexpected type and returns None. Any exception prints "Error loading {filepath}: {e}" and returns None. On success prints "Loaded {filepath}: {rows} rows, {cols} columns". Never raises.
- main(): orchestrates the pipeline, returns None on every early exit. Entry: raise SystemExit(main()).

## Behavior & Invariants
- No .pkl files: prints "No .pkl files found in current directory." and returns.
- Before loading, prints the file count and one indented list line per file.
- If no DataFrame loaded, prints "No valid DataFrames loaded. Exiting." and writes nothing.
- Merge via pd.concat(dataframes, ignore_index=True); prints merged shape, the number of dropped duplicate rows (drop_duplicates), and the final shape.
- JSON conversion uses merged_df.to_json(orient="records", date_format="iso"), written with json.dump(..., ensure_ascii=False, indent=2, sort_keys=True); final line reports the record count and output filename.

## Constraints
Third-party: pandas (DataFrame, concat, to_json), imported inside functions. Stdlib: glob, json, os, pathlib, pickle. This module has NO from __future__ import annotations. Termux shebang required.

## Known Issues
Entry line double-wrapped main in SystemExit so the exit code was always 1; fixed entry exits 0 on the normal paths above.
"""

import glob
import json
import os
from pathlib import Path
import pickle


def load_pkl_file(filepath):
    import pandas as pd

    try:
        with open(filepath, "rb") as f:
            data = pickle.load(f)

        if not isinstance(data, pd.DataFrame):
            print(f"Warning: {filepath} does not contain a DataFrame (got {type(data)}). Skipping.")
            return None

        print(f"Loaded {filepath}: {len(data)} rows, {len(data.columns)} columns")
        return data
    except Exception as e:
        print(f"Error loading {filepath}: {e}")
        return None


def main():

    import pandas as pd

    pkl_files = sorted(glob.glob("*.pkl"))

    if not pkl_files:
        print("No .pkl files found in current directory.")
        return

    print(f"Found {len(pkl_files)} pickle file(s):\n")
    for f in pkl_files:
        print(f"  - {f}")
    print()

    dataframes = []
    for filepath in pkl_files:
        df = load_pkl_file(filepath)
        if df is not None:
            dataframes.append(df)

    if not dataframes:
        print("No valid DataFrames loaded. Exiting.")
        return

    print(f"\nMerging {len(dataframes)} DataFrames...")
    merged_df = pd.concat(dataframes, ignore_index=True)
    print(f"Merged shape: {merged_df.shape}")

    # Deduplicate
    initial_count = len(merged_df)
    merged_df = merged_df.drop_duplicates()
    final_count = len(merged_df)
    print(f"Dropped {initial_count - final_count} duplicate rows")
    print(f"Final shape: {merged_df.shape}")

    records = json.loads(merged_df.to_json(orient="records", date_format="iso"))

    output_file = "merged_deduped.json"
    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(records, f, ensure_ascii=False, indent=2, sort_keys=True)

    print(f"\n✓ Wrote {len(records)} records to {output_file}")


if __name__ == "__main__":
    raise SystemExit(main())
