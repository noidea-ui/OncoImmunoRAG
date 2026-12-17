"""GitHub runner for a frozen PDF extraction pilot; never loads reference answers."""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import logging
import os
import re
import socket
import sys
import time
from pathlib import Path
from typing import Any
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

BASE = "888e862128fa897ff4e9b529a47d606134a7647f"
REFERENCE_COMMITMENT = "a0e1e2fd9b85709cfb7ec7d17d5a24f04ec057452e42821a2e51c475e5b7bb6b"
SOURCES = {
    "A": "https://www.accessdata.fda.gov/drugsatfda_docs/label/2024/125554s125lbl.pdf",
    "B": "https://www.accessdata.fda.gov/drugsatfda_docs/label/2026/761467s007lbl.pdf"
}
MAX_PDF_BYTES = 32 * 1024 * 1024
MAX_PER_RESULT = 500
MAX_OUTPUT_BYTES = 512 * 1024
NUMERIC_FIELDS = ("hr", "ci_low", "ci_high", "ci_level_pct")
LABEL_FIELDS = ("table", "trial_id", "trial_name", "population", "endpoint", "comparison",
                "analysis_time")
COORD_FIELDS = ("page", "line_start", "line_end", "column")
MODES = ("plain", "layout")


class BenchmarkError(ValueError):
    """Fixed diagnostic message; never carries PDF text or exception payloads."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        raise BenchmarkError("FDA source redirect refused")


def encode(record: dict[str, Any]) -> str:
    return json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(65536):
            digest.update(chunk)
    return digest.hexdigest()


def read_manifest(path: Path) -> dict[str, str]:
    if path.stat().st_size > 2048:
        raise BenchmarkError("source manifest too large")
    obj = json.loads(path.read_text(encoding="utf-8"))
    if obj != {"schema": 1, "sources": SOURCES}:
        raise BenchmarkError("source manifest differs from the two reviewed FDA URLs")
    return obj["sources"]


def download(directory: Path, manifest: dict[str, str]) -> None:
    for source_id, url in manifest.items():
        dest = directory / f"{source_id}.pdf"
        try:
            opener = build_opener(ProxyHandler({}), NoRedirect())
            req = Request(url, headers={"User-Agent": "OncoImmunoRAG-PDF-benchmark/1",
                                        "Accept": "application/pdf"})
            deadline = time.monotonic() + 45
            with opener.open(req, timeout=12) as response:
                if response.status != 200 or response.geturl() != url:
                    raise BenchmarkError("unexpected FDA response")
                if response.headers.get_content_type() != "application/pdf":
                    raise BenchmarkError("FDA response MIME is not application/pdf")
                length = response.headers.get("Content-Length")
                if length is not None and not 5 <= int(length) <= MAX_PDF_BYTES:
                    raise BenchmarkError("FDA Content-Length outside byte limit")
                magic = response.read(5)
                if magic != b"%PDF-":
                    raise BenchmarkError("response does not start with PDF magic")
                total = len(magic)
                with dest.open("xb") as stream:
                    stream.write(magic)
                    while chunk := response.read(65536):
                        total += len(chunk)
                        if total > MAX_PDF_BYTES or time.monotonic() > deadline:
                            raise BenchmarkError("FDA download exceeded limits")
                        stream.write(chunk)
                if length is not None and int(length) != total:
                    raise BenchmarkError("FDA download byte count mismatch")
        except Exception as error:
            dest.unlink(missing_ok=True)
            reason = str(error) if isinstance(error, BenchmarkError) else type(error).__name__
            status = getattr(error, "code", None)
            if type(status) is int:
                reason = f"{reason} status {status}"
            raise BenchmarkError(f"source {source_id} download failed: {reason}") from None
        print("FDA_INPUT " + encode({"source_id": source_id, "bytes": total,
                                      "sha256": sha256_file(dest)}), flush=True)


def bounded_int(value: object, minimum: int, maximum: int) -> bool:
    return type(value) is int and minimum <= value <= maximum


def safe_candidate(candidate: object, source_id: str, mode: str, pages: int) -> dict[str, Any]:
    fields = {*NUMERIC_FIELDS, *LABEL_FIELDS, *COORD_FIELDS, "source_locator"}
    if type(candidate) is not dict or set(candidate) != fields:
        raise BenchmarkError("candidate schema mismatch")
    for field in COORD_FIELDS:
        if not bounded_int(candidate[field], 1, pages if field == "page" else 999999):
            raise BenchmarkError("candidate coordinate outside bounds")
    if candidate["line_end"] < candidate["line_start"]:
        raise BenchmarkError("candidate reversed line bounds")
    for field in NUMERIC_FIELDS:
        value = candidate[field]
        if value is None and field != "hr":
            continue
        if type(value) is not str or re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{1,8})?", value) is None:
            raise BenchmarkError("candidate invalid numeric string")
    for field in LABEL_FIELDS:
        value = candidate[field]
        if value is not None and (type(value) is not str or not 1 <= len(value) <= 85
                                  or not value.isprintable()):
            raise BenchmarkError("candidate label outside bounds")
    page, first, last, column = (candidate[field] for field in COORD_FIELDS)
    if candidate["source_locator"] != f"{source_id}/{mode}/p{page}:l{first}-{last}:c{column}":
        raise BenchmarkError("candidate locator mismatch")
    return candidate


def result_records(obj: object, source_id: str, mode: str) -> list[dict[str, Any]]:
    fields = {"schema_version", "document_id", "extraction_mode", "candidates", "errors", "counts"}
    if (type(obj) is not dict or set(obj) != fields or obj["schema_version"] != 1
            or obj["document_id"] != source_id or obj["extraction_mode"] != mode):
        raise BenchmarkError("result schema mismatch")
    counts, candidates, errors = obj["counts"], obj["candidates"], obj["errors"]
    if (type(counts) is not dict
            or set(counts) != {"physical_pages", "nonempty_text_pages", "candidates", "errors"}
            or type(candidates) is not list or type(errors) is not list):
        raise BenchmarkError("mode summary schema mismatch")
    pages = counts["physical_pages"]
    if not bounded_int(pages, 1, 2000) or not bounded_int(counts["nonempty_text_pages"], 0, pages):
        raise BenchmarkError("page counts invalid or file unreadable")
    if len(candidates) > MAX_PER_RESULT:
        raise BenchmarkError("candidate limit exceeded; no sample or truncation")
    if counts["candidates"] != len(candidates) or counts["errors"] != len(errors):
        raise BenchmarkError("result counts do not match entries")
    if len(errors) > pages:
        raise BenchmarkError("page errors exceed page count")
    for error in errors:
        if (type(error) is not dict or set(error) != {"page", "code"}
                or error["code"] != "page_text_error" or not bounded_int(error["page"], 1, pages)):
            raise BenchmarkError("unapproved page error entry")
    records = [{"kind": "mode", "source_id": source_id, "mode": mode,
                "counts": counts, "errors": errors}]
    records += [{"kind": "candidate", "source_id": source_id, "mode": mode,
                 **safe_candidate(candidate, source_id, mode, pages)} for candidate in candidates]
    return records


def run(directory: Path, manifest: dict[str, str], host_net: str, head: str) -> None:
    actual_net = os.readlink("/proc/self/ns/net")
    if not re.fullmatch(r"net:\[[0-9]+\]", host_net) or actual_net == host_net:
        raise BenchmarkError("compute not moved to an isolated network namespace")
    if any(name != "lo" for _, name in socket.if_nameindex()):
        raise BenchmarkError("isolated compute has a non-loopback network interface")
    if re.fullmatch(r"[0-9a-f]{40}", head) is None:
        raise BenchmarkError("invalid run revision")
    records = [{"kind": "protocol", "schema": 1, "extractor_commit": BASE, "run_commit": head,
                "reference_commitment_sha256": REFERENCE_COMMITMENT, "network": "isolated",
                "dependency": "pypdf==6.14.2", "modes": list(MODES), "source_count": len(manifest)}]
    logging.disable(logging.CRITICAL)
    for source_id in manifest:
        pdf = directory / f"{source_id}.pdf"
        with pdf.open("rb") as stream:
            if stream.read(5) != b"%PDF-" or not 5 <= pdf.stat().st_size <= MAX_PDF_BYTES:
                raise BenchmarkError("isolated PDF input failed checks")
        records.append({"kind": "input", "source_id": source_id, "bytes": pdf.stat().st_size,
                        "sha256": sha256_file(pdf)})
        for mode in MODES:
            with open(os.devnull, "w", encoding="utf-8") as sink, (
                contextlib.redirect_stdout(sink)
            ), contextlib.redirect_stderr(sink):
                from pdf_hr_extract import extract_pdf

                obj = extract_pdf(pdf, source_id, mode)
            records.extend(result_records(obj, source_id, mode))
    lines = [encode(record) for record in records]
    body = ("\n".join(lines) + "\n").encode("utf-8")
    if len(body) > MAX_OUTPUT_BYTES:
        raise BenchmarkError("canonical output over the byte limit; no truncation")
    for line in lines:
        print("BENCHMARK_JSONL " + line)
    print("BENCHMARK_SHA256 " + hashlib.sha256(body).hexdigest())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("download", "run"))
    parser.add_argument("manifest", type=Path)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--host-net", default="")
    parser.add_argument("--head", default="")
    args = parser.parse_args()
    try:
        manifest = read_manifest(args.manifest)
        if args.phase == "download":
            download(args.directory, manifest)
        else:
            run(args.directory, manifest, args.host_net, args.head)
    except Exception as error:
        reason = str(error) if isinstance(error, BenchmarkError) else type(error).__name__
        print(f"PDF benchmark {args.phase} failed: {reason}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
