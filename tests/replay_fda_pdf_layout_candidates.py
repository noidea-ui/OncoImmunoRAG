"""Frozen engineering replay for table discovery, not evidence validation."""
from collections import Counter
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from llama_index.core.schema import MetadataMode
from pypdf import PdfReader

from ingestion import table_extractor as extractor
from ingestion.pdf_parser import parse_pdfs
from replay_fda_pdf_page_provenance import EXPECTED, WINDOWS, identity, obtain
from utils.config_loader import AppConfig


def key(metadata):
    return (metadata["pdf_physical_page"], " ".join(metadata["table_label"].casefold().split()))


def main():
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "locked-b.pdf"
        if not obtain(path):
            raise SystemExit(2)
        cfg = AppConfig("", "unused", 1024, 200)
        common = dict(files=[path], config=cfg, preserve_pdf_page_provenance=True)
        start = perf_counter()
        off_docs, off = parse_pdfs(**common)
        middle = perf_counter()
        on_docs, on = parse_pdfs(**common, recover_layout_table_candidates=True)
        end = perf_counter()
        prefix, additions = on[:len(off)], on[len(off):]
        off_tables = [c.metadata for c in off if c.metadata.get("section_type") == "table_summary"]
        new_tables = [c.metadata for c in additions]
        prior_keys, new_keys = Counter(map(key, off_tables)), Counter(map(key, new_tables))
        same = {mode.name: identity(off, mode) == identity(prefix, mode)
                for mode in (MetadataMode.NONE, MetadataMode.EMBED, MetadataMode.LLM)}
        same_meta = [c.metadata for c in off] == [c.metadata for c in prefix]
        reader = PdfReader(path)
        gate_columns = {}
        for label, page in WINDOWS:
            layout = reader.pages[page - 1].extract_text(extraction_mode="layout") or ""
            gate_columns[label] = [t.column_count for t in extractor._extract_from_text("locked.pdf", layout)
                                   if " ".join(t.label.casefold().split()) == label]
        print(json.dumps({
            "pages": [len(off_docs), len(on_docs)], "baseline_chunks": len(off),
            "baseline_tables": len(off_tables), "prefix_content_and_ids": same,
            "prefix_metadata_equal": same_meta,
            "new_unadjudicated_candidates": len(new_tables) - new_keys[(105, "table 66")],
            "new_candidates": len(new_tables), "new_unique_page_labels": len(new_keys),
            "baseline_collision_count": sum(count for k, count in new_keys.items() if k in prior_keys),
            "duplicate_new_keys": sum(count-1 for count in new_keys.values()),
            "windows": {label: {"page": page, "prior": prior_keys[(page, label)],
                               "new_candidate": new_keys[(page, label)],
                               "layout_rendered_column_counts": gate_columns[label]}
                        for label, page in WINDOWS},
            "single_off_then_on_seconds": [round(middle-start, 3), round(end-middle, 3)],
        }, sort_keys=True), flush=True)
        assert len(off_docs) == len(on_docs) == 192 and len(off) == 302 and len(off_tables) == 57
        assert same_meta and all(same.values())
        assert prior_keys[(104, "table 65")] == 1 and not new_keys[(104, "table 65")]
        assert prior_keys[(105, "table 66")] == 0
        assert not (prior_keys.keys() & new_keys.keys()) and len(new_keys) == len(new_tables)
        assert all(m["section_type"] == "layout_table_candidate" and m["pdf_sha256"] == EXPECTED
                   and 1 <= m["pdf_physical_page"] <= len(reader.pages) and m["column_count"] >= 2
                   for m in new_tables)


if __name__ == "__main__":
    main()
