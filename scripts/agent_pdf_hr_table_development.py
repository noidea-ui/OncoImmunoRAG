"""Score only the authorized open-development PDF windows in an isolated runner."""

from __future__ import annotations

import argparse
import contextlib
import json
import logging
import math
import os
import re
import socket
import sys
from pathlib import Path
from typing import Any

from agent_pdf_benchmark import MAX_PDF_BYTES, BenchmarkError, encode, sha256_file
from pdf_hr_table_extract import extract_window

CELL_KEYS = ("document", "page", "table", "arm", "endpoint", "hr", "ci_low", "ci_high")
SCOPE = ("assessment", "trial", "trial_id", "population", "comparison", "analysis_time")
LABEL_LIMIT = re.compile(r"[A-Za-z0-9._:>-]{1,90}\Z")


def same_fields(row: dict, reference: dict, fields: tuple[str, ...]) -> bool:
    return all(row.get(key) == reference.get(key) for key in fields)


def assess(
    candidates: list[dict[str, Any]], fixture: dict[str, Any]
) -> dict[str, Any]:
    positives = []
    used: set[int] = set()
    for ref in fixture["positives"]:
        matches = [i for i, row in enumerate(candidates) if same_fields(row, ref, CELL_KEYS)]
        found = candidates[matches[0]] if len(matches) == 1 else None
        if found is not None:
            used.add(matches[0])
        needed = tuple(k for k in SCOPE if k != "assessment" or ref["endpoint"] == "pfs")
        unconfirmed = [
            key for key in needed
            if found is None or ref.get(key) is None or found.get(key) != ref[key]
        ]
        reasons = []
        if not matches:
            reasons.append("no_exact_cell")
        elif len(matches) > 1:
            reasons.append("ambiguous_multiple_exact_cells")
        positives.append({
            "id": ref["id"], "exact_cell_count": len(matches), "cell_hit": found is not None,
            "observed_trial_id": found["trial_id"] if found is not None else None,
            "trial_id_source_page": found["trial_id_source_page"] if found is not None else None,
            "scored_scope_hit": found is not None and not (set(unconfirmed) - {"analysis_time"}),
            "full_scope_hit": found is not None and not unconfirmed, "unconfirmed": unconfirmed,
            "reasons": reasons, "endpoint_assessment_hit": (
                found is not None and found["assessment"] == ref["assessment"]
                if ref["assessment"] is not None else None
            ),
        })
    negatives = []
    targets = {ref["id"]: ref for ref in fixture["positives"]}
    for ref in fixture["negatives"]:
        keys = tuple(k for k in ref if k not in {"id", "target_id"})
        matches = [i for i, row in enumerate(candidates) if same_fields(row, ref, keys)]
        reasons = sorted({
            key for i in matches for key in ("page", "table", "trial", "population", "ci_low", "ci_high")
            if candidates[i].get(key) is not None and targets[ref["target_id"]].get(key) is not None
            and candidates[i][key] != targets[ref["target_id"]][key]
        })
        used.update(matches)
        negatives.append({
            "id": ref["id"], "source_candidates": len(matches),
            "decisions": ("observed_and_rejected" if matches and reasons else "not_observed_as_expected"),
            "rejection_fields": reasons,
        })
    return {
        "protocol": "open_development_reference_windows",
        "target_count": len(positives),
        "cell_hits": sum(row["cell_hit"] for row in positives),
        "scored_scope_hits_excluding_unreported_time": sum(row["scored_scope_hit"] for row in positives),
        "full_scope_hits": sum(row["full_scope_hit"] for row in positives),
        "positive_results": positives, "negative_results": negatives,
        "full_scope_requires_analysis_time": True,
        "negative_sources_observed_and_rejected": sum(
            row["decisions"] == "observed_and_rejected" for row in negatives
        ),
        "extraction_candidates": len(candidates),
        "extra_candidates_unadjudicated": len(candidates) - len(used),
        "earlier_frozen_baseline": {
            "run": fixture["baseline_run"], "exact_rows": fixture["baseline_exact"],
            "not_a_matched_window_comparison": True,
        },
    }


def check_candidate(row: dict) -> None:
    if set(row) != {*CELL_KEYS, *SCOPE, "bbox", "trial_id_source_page"}:
        raise BenchmarkError("candidate schema mismatch")
    for field in {*CELL_KEYS, *SCOPE} - {"page"}:
        item = row[field]
        if item is not None and (type(item) is not str or not LABEL_LIMIT.fullmatch(item)):
            raise BenchmarkError("unsafe candidate field")
    bounds = row["bbox"]
    if (type(row["page"]) is not int or not 1 <= row["page"] <= 9999
            or len(bounds) != 4 or not all(math.isfinite(x) and 0 <= x < 10000 for x in bounds)):
        raise BenchmarkError("invalid candidate coordinates")
    source_page = row["trial_id_source_page"]
    if row["trial_id"] is None:
        if source_page is not None:
            raise BenchmarkError("registry source page without identifier")
    elif (type(source_page) is not int or not max(1, row["page"] - 2) <= source_page <= row["page"]
            or not re.fullmatch(r"NCT[0-9]{8}", row["trial_id"])):
        raise BenchmarkError("invalid registry linkage provenance")


def run(directory: Path, manifest: Path, host_net: str, commit: str) -> None:
    actual = os.readlink("/proc/self/ns/net")
    if not re.fullmatch(r"net:\[\d+\]", host_net) or actual == host_net:
        raise BenchmarkError("network namespace not isolated")
    if any(name != "lo" for _, name in socket.if_nameindex()):
        raise BenchmarkError("isolated compute has non-loopback network")
    if not re.fullmatch(r"[a-f0-9]{40}", commit) or manifest.stat().st_size > 32768:
        raise BenchmarkError("invalid revision or manifest")
    fixture = json.loads(manifest.read_text())
    if fixture["schema"] != 1 or set(fixture["inputs"]) != {"A", "B"}:
        raise BenchmarkError("unexpected inputs")
    results, shapes = [], []
    logging.disable(logging.CRITICAL)
    for doc, obj in fixture["inputs"].items():
        path = directory / f"{doc}.pdf"
        if not 5 <= path.stat().st_size <= MAX_PDF_BYTES or sha256_file(path) != obj["sha256"]:
            raise BenchmarkError("FDA source bytes differ from benchmark")
        pages = tuple(obj["pages"])
        with open(os.devnull, "w", encoding="utf-8") as sink, contextlib.redirect_stdout(sink):
            with contextlib.redirect_stderr(sink):
                rows, diag = extract_window(path, doc, pages)
        results.extend(rows)
        shapes.extend(diag)
    if len(results) + len(shapes) > 500:
        raise BenchmarkError("bounded scalar output exceeded")
    for row in results:
        check_candidate(row)
    report = assess(results, fixture)
    payload = {
        "commit": commit, "network": "isolated", "dependency": "pdfplumber==0.11.9",
        "reference_commitment_sha256": fixture["reference_commitment_sha256"],
        "table_diagnostics": shapes, "candidates": results, "report": report,
    }
    packed = encode(payload)
    if len(packed.encode("utf-8")) > 256 * 1024:
        raise BenchmarkError("bounded result payload exceeded")
    print("TABLE_DEVELOPMENT_JSON " + packed)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--host-net", required=True)
    parser.add_argument("--head", required=True)
    args = parser.parse_args()
    try:
        run(args.directory, args.manifest, args.host_net, args.head)
    except Exception as error:
        reason = str(error) if isinstance(error, BenchmarkError) else type(error).__name__
        print(f"PDF table development failed: {reason}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
