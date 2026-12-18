"""Frozen engineering replay for public FDA snapshot B; no clinical scoring."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from urllib.request import HTTPRedirectHandler, Request, build_opener

from llama_index.core.schema import MetadataMode
from ingestion.pdf_parser import parse_pdfs
from utils.config_loader import AppConfig

URL = "https://www.accessdata.fda.gov/drugsatfda_docs/label/2026/761467s007lbl.pdf"
EXPECTED = "550f2e5e64792ec0cfd54b477014e22f1bd743d52034e164491927ae44f28c64"
WINDOWS = (("table 65", 104), ("table 66", 105))
LIMIT = 25 * 1024 * 1024

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

def obtain(path):
    if len(sys.argv) > 1:
        with open(sys.argv[1], "rb") as f:
            data = f.read(LIMIT + 1)
    else:
        req = Request(URL, headers={"User-Agent": "OncoEvidence-Research/1.0 (single public reproducibility fixture)"})
        print("fda_single_request_start", flush=True)
        try:
            with build_opener(NoRedirect()).open(req, timeout=30) as f:
                print("source_response", f.status, f.headers.get_content_type(), flush=True)
                data = f.read(LIMIT + 1)
        except Exception as exc:
            print("source_blocked", type(exc).__name__, getattr(exc, "code", None))
            return False
    error = ("oversize" if len(data) > LIMIT else "not_pdf" if not data.startswith(b"%PDF-")
             else "hash_mismatch" if sha256(data).hexdigest() != EXPECTED else None)
    if error:
        print("source_blocked", error, "sampled_bytes", len(data))
        return False
    path.write_bytes(data)
    print("locked_snapshot_verified", flush=True)
    return True

def identity(chunks, mode):
    data = [[x.metadata.get("chunk_id"), x.get_content(metadata_mode=mode)] for x in chunks]
    return sha256(json.dumps(data, ensure_ascii=False).encode()).hexdigest()

def summarize(chunks, trusted):
    ts = [x.metadata for x in chunks if x.metadata.get("section_type") == "table_summary"]
    if trusted:
        assert all(m.get("pdf_sha256") == EXPECTED and type(m.get("pdf_physical_page")) is int for m in ts)
    output = {"chunks": len(chunks), "tables": len(ts),
              "located": sum(type(m.get("pdf_physical_page")) is int for m in ts),
              "windows": {}}
    for label, page in WINDOWS:
        pool = [m for m in ts if str(m.get("table_label", "")).casefold().rstrip(".: ") == label]
        pages = [m.get("pdf_physical_page") for m in pool]
        hits = pages.count(page)
        status = ("unlocatable" if pool else "missing") if not trusted else (
            "located" if hits == 1 and len(pool) == 1 else "ambiguous" if hits >= 1
            else "elsewhere" if pool else "missing")
        output["windows"][label] = {"expected_page": page, "candidate_pages": pages,
                                     "status": status, "exact_location_candidates": hits}
    return output

def main():
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "locked-b.pdf"
        if not obtain(path):
            raise SystemExit(2)
        cfg = AppConfig("", "unused", 1024, 200)
        off_docs, off = parse_pdfs(files=[path], config=cfg)
        on_docs, on = parse_pdfs(files=[path], config=cfg, preserve_pdf_page_provenance=True)
        same = {mode.name: identity(off, mode) == identity(on, mode)
                for mode in (MetadataMode.NONE, MetadataMode.EMBED, MetadataMode.LLM)}
        print(json.dumps({"pages": [len(off_docs), len(on_docs)], "same_content_and_chunk_ids": same,
                          "off": summarize(off, False), "on": summarize(on, True)}, sort_keys=True))
        assert len(off_docs) == len(on_docs) and all(same.values()), "source/content drift"

if __name__ == "__main__":
    main()
