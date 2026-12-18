"""Opt-in structural page candidate, not table/cell/claim validation."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
from math import isfinite
from pathlib import Path
import re

import pdfplumber

MAX_BYTES = 25 * 1024 * 1024
# Reuse dot/pdf-hr-table-development/scripts/pdf_hr_table_extract.py's
# genre, physical line reading and -3..115pt geometry; unlike its nearest
# match, this path requires an unambiguous relation.
CAPTION = re.compile(r"^\s*Table\s+(\d{1,4}[A-Za-z]?)\s*:\s*\S", re.I)


def valid_box(box, page_box):
    x0, y0, x1, y1 = box
    lo_x, lo_y, hi_x, hi_y = page_box
    return (all(map(isfinite, (*box, *page_box)))
            and lo_x <= x0 < x1 <= hi_x and lo_y <= y0 < y1 <= hi_y)


def candidate(data, expected_sha, physical_page):
    if (not isinstance(expected_sha, str) or not re.fullmatch(r"[a-f0-9]{64}", expected_sha)
            or not isinstance(data, bytes) or len(data) > MAX_BYTES or not data.startswith(b"%PDF-")
            or sha256(data).hexdigest() != expected_sha):
        raise ValueError("invalid or unmatched PDF snapshot")
    if type(physical_page) is not int or physical_page < 1:
        raise ValueError("one positive physical page required")
    with pdfplumber.open(BytesIO(data), pages=[physical_page]) as pdf:
        if len(pdf.pages) != 1 or pdf.pages[0].page_number != physical_page:
            raise ValueError("physical page not found")
        page = pdf.pages[0]
        caps = [line for line in page.extract_text_lines(layout=False, return_chars=False)
                if CAPTION.match(line["text"])]
        grids = []
        for grid in page.find_tables():
            # Require actual cells in at least two rows and two columns;
            # do not extract or return data values.
            counts = [sum(cell is not None for cell in row.cells) for row in grid.rows]
            if sum(n >= 2 for n in counts) >= 2 and valid_box(grid.bbox, page.bbox):
                grids.append((grid.bbox, counts))
        pairs = [(cap_id, grid_id) for cap_id, cap in enumerate(caps)
                 for grid_id, (box, _) in enumerate(grids)
                 if -3 <= box[1] - cap["top"] <= 115
                 and min(box[2], cap["x1"]) > max(box[0], cap["x0"])]
        if len(pairs) != 1:
            return {"status": "ambiguous" if pairs else "no_candidate"}
        cap_id, grid_id = pairs[0]
        label = "Table " + CAPTION.match(caps[cap_id]["text"])[1].upper()
        box, counts = grids[grid_id]
        return {"status": "unverified_grid_candidate", "sha256": expected_sha,
                "physical_page": physical_page, "table_label": label, "box": [round(x, 2) for x in box],
                "rows": len(counts), "grid_cells": sum(counts)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", type=Path, required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--physical-page", type=int, required=True)
    args = parser.parse_args()
    try:
        with args.pdf.open("rb") as stream:
            data = stream.read(MAX_BYTES + 1)
        result = candidate(data, args.sha256, args.physical_page)
    except Exception:
        # Never leak parser text, filenames or source details into CLI logs.
        parser.exit(2, "Unverified PDF input or page could not be read.\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
