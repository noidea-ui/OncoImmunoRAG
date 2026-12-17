"""Whole-document FDA PDF open-development rerun, without loading reference answers."""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import logging
import math
import os
import re
import socket
import sys
from pathlib import Path
from typing import Any

from agent_pdf_benchmark import (
    MAX_PDF_BYTES, BenchmarkError, download, encode, result_records, sha256_file,
)

LEGACY_EXTRACTOR = "888e862128fa897ff4e9b529a47d606134a7647f"
REFERENCE_COMMITMENT = "1be8ea1ddf411d68bc4ba124c57fdb7887ea73642d658fa1369d4809a79ad300"
SOURCES = {
    "C": "https://www.accessdata.fda.gov/drugsatfda_docs/label/2025/761069s051lbl.pdf",
    "D": "https://www.accessdata.fda.gov/drugsatfda_docs/label/2026/761034s065lbl.pdf"
}
REPLAY_SHA256 = {
    "C": "cef5087bb399537da046a7f60a21b0252a38b0c7998038261258e8660509e2fa",
    "D": "d22f4826d0049d135b5e90dfe26aec0fddbc5c46258b0672b4f11011da02904c",
}
MAX_PAGES = 1000
MAX_CANDIDATES = 1000
MAX_OUTPUT_BYTES = 640 * 1024
CELL_FIELDS = {"document", "page", "table", "arm", "endpoint", "hr", "ci_low", "ci_high"}
SCOPE_FIELDS = {"assessment", "trial", "trial_id", "population", "comparison", "analysis_time"}
LABEL = re.compile(r"[A-Za-z0-9._:>-]{1,90}\Z")


def manifest(path: Path) -> dict[str, str]:
    if path.stat().st_size > 2048:
        raise BenchmarkError("held-out manifest outside size bound")
    content = json.loads(path.read_text(encoding="utf-8"))
    if content != {"schema": 1, "sources": SOURCES,
                   "reference_commitment_sha256": REFERENCE_COMMITMENT}:
        raise BenchmarkError("held-out manifest mismatch")
    return content["sources"]


def offline(host_net: str, revision: str) -> None:
    if (re.fullmatch(r"net:\[[0-9]+\]", host_net) is None
            or os.readlink("/proc/self/ns/net") == host_net
            or any(name != "lo" for _, name in socket.if_nameindex())):
        raise BenchmarkError("compute not isolated in a loopback-only namespace")
    if re.fullmatch(r"[a-f0-9]{40}", revision) is None:
        raise BenchmarkError("invalid run revision")


def candidate(row: object, source_id: str, page_num: int) -> dict[str, Any]:
    geometry_fields = CELL_FIELDS | SCOPE_FIELDS | {"bbox", "trial_id_source_page", "ci_level_pct"}
    if type(row) is not dict or set(row) != geometry_fields:
        raise BenchmarkError("geometry candidate schema mismatch")
    if type(row["page"]) is not int or row["page"] != page_num or row["document"] != source_id:
        raise BenchmarkError("geometry candidate source or page mismatch")
    for field in (CELL_FIELDS | SCOPE_FIELDS) - {"page"}:
        value = row[field]
        if value is not None and (type(value) is not str or LABEL.fullmatch(value) is None):
            raise BenchmarkError("geometry scalar label outside bounds")
    level = row["ci_level_pct"]
    if level is not None and (type(level) is not str
                              or re.fullmatch(r"[0-9]{1,2}(?:\.[0-9]{1,4})?", level) is None
                              or not 0 < float(level) < 100):
        raise BenchmarkError("geometry CI level outside bounds")
    registry_page = row["trial_id_source_page"]
    if row["trial_id"] is None:
        if registry_page is not None:
            raise BenchmarkError("registry locator without registration ID")
    elif type(registry_page) is not int or not max(1, page_num - 2) <= registry_page <= page_num:
        raise BenchmarkError("registry locator outside same-page or preceding-two-page context")
    box = row["bbox"]
    if (type(box) is not list or len(box) != 4
            or not all(type(x) in (float, int) and math.isfinite(x) and 0 <= x < 10000 for x in box)
            or not (box[0] < box[2] and box[1] < box[3])):
        raise BenchmarkError("geometry candidate bounds invalid")
    return row


GRID_STAGE_KEYS = (
    "grid_cells", "grid_rows", "header_arms", "endpoint_rows", "hr_labeled_rows",
    "hr_banded_rows", "ci_cells", "arm_bound_cells", "records",
)
PAGE_STAGE_KEYS = ("caption_count", "grid_count")


def geometry_stage(row: dict, source_id: str, page: int) -> dict[str, Any]:
    """Publish only validated stage counts and structural identifiers, never cell text."""
    if row["document"] != source_id or row["page"] != page:
        raise BenchmarkError("stage source or page mismatch")
    out = {"kind": "geometry_stage", "mode": "geometry", "source_id": source_id, "page": page}
    keys = PAGE_STAGE_KEYS
    if "table" in row:
        if (re.fullmatch(r"[0-9]{1,4}[A-Za-z]?", row["table"]) is None
                or row["header_mode"] not in {"none", "same_row", "split_row"}):
            raise BenchmarkError("invalid stage table or header mode")
        out["table"] = row["table"]
        out["header_mode"] = row["header_mode"]
        keys = GRID_STAGE_KEYS
    for key in keys:
        count = row[key]
        if type(count) is not int or not 0 <= count <= 10000:
            raise BenchmarkError("invalid stage count")
        out[key] = count
    return out


WORD_STAGE_COUNTERS = (
    "word_count", "row_count", "endpoint_inside_cells", "endpoint_outside_cells",
    "hr_inside_cells", "hr_outside_cells", "same_line_hr_ci", "observations_emitted",
)
WORD_STAGE_STATUSES = {
    "scanned", "invalid_boundary", "page_word_limit", "window_word_limit", "window_row_limit",
    "observation_limit",
}


def word_diagnostic(row: dict, source_id: str, page: int) -> dict[str, Any]:
    source = {"document", "page", "table"}
    if (row["document"] != source_id or row["page"] != page
            or re.fullmatch(r"[0-9]{1,4}[A-Za-z]?", row["table"]) is None):
        raise BenchmarkError("invalid word diagnostic source")
    base = {"source_id": source_id, "page": page, "table": row["table"]}
    if row.get("unassigned_observation") is True:
        scalar = ("hr", "ci_low", "ci_high")
        if (set(row) != source | {*scalar, "unassigned_observation", "has_preceding_explicit_band"}
                or row["has_preceding_explicit_band"] is not True
                or any(type(row[k]) is not str
                       or re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{1,8})?", row[k]) is None
                       for k in scalar)):
            raise BenchmarkError("invalid unassigned observation schema")
        return {"kind": "unassigned_hr_observation", **base,
                "assignment": "none", "geometry_candidate": False,
                "has_preceding_explicit_band": True, **{k: row[k] for k in scalar}}
    if (set(row) != source | set(WORD_STAGE_COUNTERS) | {"scan_status", "two_bands_confirmed"}
            or row["scan_status"] not in WORD_STAGE_STATUSES
            or type(row["two_bands_confirmed"]) is not bool
            or any(type(row[k]) is not int or not 0 <= row[k] <= 5000 for k in WORD_STAGE_COUNTERS)):
        raise BenchmarkError("invalid word scan stage schema")
    return {"kind": "word_geometry_stage", **base, "scan_status": row["scan_status"],
            "two_bands_confirmed": row["two_bands_confirmed"],
            **{k: row[k] for k in WORD_STAGE_COUNTERS}}


def geometry(path: Path, source_id: str) -> list[dict[str, Any]]:
    import pdfplumber
    from pdf_hr_table_extract import page_tables

    rows: list[dict[str, Any]] = []
    stages: list[dict[str, Any]] = []
    text_pages = 0
    tables = 0
    with pdfplumber.open(path) as pdf:
        pages = pdf.pages
        total = len(pages)
        if not 1 <= total <= MAX_PAGES:
            raise BenchmarkError("held-out PDF outside page count bound")
        for idx, page in enumerate(pages):
            if page.chars:
                text_pages += 1
            near = pages[max(0, idx - 2):idx]
            found, diag = page_tables(page, near, source_id)
            for item in diag:
                if "scan_status" in item or "unassigned_observation" in item:
                    stages.append(word_diagnostic(item, source_id, idx + 1))
                elif "grid_cells" in item:
                    tables += 1
                    stages.append(geometry_stage(item, source_id, idx + 1))
                elif item["caption_count"] or item["grid_count"]:
                    stages.append(geometry_stage(item, source_id, idx + 1))
            if len(stages) > 2 * MAX_CANDIDATES:
                raise BenchmarkError("geometry stage count exceeded; no sample or truncation")
            for row in found:
                rows.append({"kind": "candidate", "mode": "geometry",
                             "source_id": source_id, **candidate(row, source_id, idx + 1)})
            if len(rows) > MAX_CANDIDATES:
                raise BenchmarkError("held-out candidate count exceeded; no sample or truncation")
            if idx >= 2:
                pages[idx - 2].close()
    return [{"kind": "mode", "source_id": source_id, "mode": "geometry",
             "counts": {"physical_pages": total, "scanned_pages": total,
                        "nonempty_text_pages": text_pages, "tables_with_caption": tables,
                        "candidates": len(rows), "errors": 0}}, *stages, *rows]


def legacy(path: Path, source_id: str) -> list[dict[str, Any]]:
    from pdf_hr_extract import extract_pdf

    out: list[dict[str, Any]] = []
    for mode in ("plain", "layout"):
        out.extend(result_records(extract_pdf(path, source_id, mode), source_id, mode))
    return out


def evaluate(phase: str, directory: Path, inputs: dict[str, str], host_net: str, head: str) -> None:
    offline(host_net, head)
    logging.disable(logging.CRITICAL)
    rows = [{
        "kind": "protocol", "schema": 3, "phase": "open_development", "method": phase,
        "extractor_commit": head if phase == "geometry" else LEGACY_EXTRACTOR,
        "workflow_commit": head, "reference_commitment_sha256": REFERENCE_COMMITMENT,
        "prior_blind_run": 50016069264, "network": "isolated",
        "geometry_ci_level_emitted": phase == "geometry", "selection": "every_physical_page",
        "source_ids": sorted(inputs),
        "word_observations_are_candidates": False,
        "dependency": "pdfplumber==0.11.9" if phase == "geometry" else "pypdf==6.14.2",
    }]
    for source_id in sorted(inputs):
        path = directory / f"{source_id}.pdf"
        with path.open("rb") as stream:
            if stream.read(5) != b"%PDF-" or not 5 <= path.stat().st_size <= MAX_PDF_BYTES:
                raise BenchmarkError("held-out PDF failed isolated input checks")
        digest = sha256_file(path)
        if digest != REPLAY_SHA256[source_id]:
            raise BenchmarkError("input bytes differ from the prior blind run")
        rows.append({"kind": "input", "source_id": source_id, "bytes": path.stat().st_size,
                     "sha256": digest})
        with open(os.devnull, "w", encoding="utf-8") as sink, contextlib.redirect_stdout(sink):
            with contextlib.redirect_stderr(sink):
                rows.extend((geometry if phase == "geometry" else legacy)(path, source_id))
    lines = [encode(row) for row in rows]
    body = ("\n".join(lines) + "\n").encode("utf-8")
    if len(body) > MAX_OUTPUT_BYTES:
        raise BenchmarkError("held-out output byte bound exceeded; no truncation")
    prefix = f"OPEN_DEVELOPMENT_{phase.upper()}"
    for line in lines:
        print(f"{prefix}_JSONL {line}")
    print(f"{prefix}_SHA256 {hashlib.sha256(body).hexdigest()}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("download", "geometry", "legacy"))
    parser.add_argument("manifest", type=Path)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--host-net", default="")
    parser.add_argument("--head", default="")
    args = parser.parse_args()
    try:
        inputs = manifest(args.manifest)
        if args.phase == "download":
            download(args.directory, inputs)
        else:
            evaluate(args.phase, args.directory, inputs, args.host_net, args.head)
    except Exception as error:
        reason = str(error) if isinstance(error, BenchmarkError) else type(error).__name__
        print(f"PDF held-out {args.phase} failed: {reason}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
