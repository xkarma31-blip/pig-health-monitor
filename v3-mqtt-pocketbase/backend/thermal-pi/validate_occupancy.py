#!/usr/bin/env python3
"""Read-only validator for thermal_occupancy.py against saved raw frames.

Usage:
  python3 validate_occupancy.py FRAMES_DIR FEATURES_CSV

It never writes to the frame archive. It prints counts and mismatch samples.
"""
from __future__ import annotations

import csv
import gzip
import sys
from pathlib import Path

from thermal_occupancy import analyze_frame, corrected_verdict


def main() -> int:
    if len(sys.argv) != 3:
        print("usage: validate_occupancy.py FRAMES_DIR FEATURES_CSV", file=sys.stderr)
        return 2
    frames = Path(sys.argv[1])
    features = Path(sys.argv[2])

    total = checked = count_mismatch = verdict_mismatch = 0
    samples: list[str] = []
    with features.open(newline="") as f:
        for row in csv.DictReader(f):
            total += 1
            path = frames / (row["file"] + ".csv.gz")
            if not path.is_file():
                continue
            with gzip.open(path, "rt") as g:
                pixels = [float(x) for line in csv.reader(g) for x in line]
            result = analyze_frame(pixels, float(row["ambient"]))
            verdict = corrected_verdict(result)
            checked += 1
            c_bad = result.animal_count != int(row["animals"])
            v_bad = verdict != row["corrected_verdict"]
            count_mismatch += int(c_bad)
            verdict_mismatch += int(v_bad)
            if c_bad or v_bad:
                if len(samples) < 5:
                    samples.append(
                        f'{row["file"]}: animals {result.animal_count} vs '
                        f'{row["animals"]}; verdict {verdict} vs '
                        f'{row["corrected_verdict"]}'
                    )

    print(f"reference_rows={total} frames_checked={checked} "
          f"count_mismatches={count_mismatch} verdict_mismatches={verdict_mismatch} "
          f"total_mismatches={count_mismatch + verdict_mismatch}")
    for s in samples:
        print("MISMATCH", s)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
