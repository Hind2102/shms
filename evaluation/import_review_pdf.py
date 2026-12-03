"""Convert completed fillable review PDFs to the frozen study's scoring CSVs.

Requires the optional pypdf package. No labels are guessed or inferred; incomplete
forms are rejected. The original returned PDFs remain the source records.
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from .independent_review import HAZARDS, RATERS

LABELS = {"Y": "yes", "N": "no", "U": "uncertain", "X": "not_assessable"}


def rows_from_fields(fields: dict, manifest: dict) -> list[dict]:
    rater = str(fields.get("reviewer_id", "")).strip().upper()
    if rater not in RATERS:
        raise ValueError("The reviewer must enter R1, R2 or R3 in their PDF")
    if str(fields.get("independent_review", "")).strip().upper() != "YES":
        raise ValueError("The reviewer must personally confirm independent review")
    rows = []
    for item in manifest["items"]:
        for hazard in HAZARDS:
            key = f"{item['id']}_{hazard}"
            label = str(fields.get(key, "")).strip().upper()
            if label not in LABELS:
                raise ValueError(f"Missing/invalid answer: {key}; return the form to the reviewer")
            rows.append(
                {
                    "study_id": manifest["study_id"],
                    "rater_id": rater,
                    "image_id": item["id"],
                    "hazard": hazard,
                    "label": LABELS[label],
                    "independent_review": "true",
                }
            )
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise SystemExit('Install the optional reader: python -m pip install "pypdf>=5,<7"') from exc
    reader = PdfReader(args.pdf)
    fields = {key: item.get("/V", "") for key, item in (reader.get_fields() or {}).items()}
    manifest = json.loads(args.manifest.read_text())
    text = "\n".join(page.extract_text() or "" for page in reader.pages)
    if manifest["study_id"] not in text:
        raise ValueError("The PDF does not identify this frozen study")
    rows = rows_from_fields(fields, manifest)
    # Exclusive create: never overwrite an existing human response export.
    with args.out.open("x", newline="", encoding="utf-8") as output:
        writer = csv.DictWriter(output, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"Exported {len(rows)} supplied answers to {args.out}")


if __name__ == "__main__":
    main()
