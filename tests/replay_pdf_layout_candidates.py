"""Synthetic only: actual PDF/prose baseline and controlled layout sidecar."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from llama_index.core.schema import MetadataMode

from audit_ingestion_pdf_pages import fixture
from ingestion import pdf_parser as p
from utils.config_loader import AppConfig

BODY = "\nHeading    value\nHR    0.50\n95% CI    0.3 to 0.6\n"
def cap(n):
    return f"Table {n}. Synthetic OS" + BODY

def main():
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "audit.pdf"
        fixture(path)
        cfg = AppConfig("", "unused", 1024, 200)
        _, old = p.parse_pdfs(files=[path], config=cfg, preserve_pdf_page_provenance=True)
        args = dict(files=[path], config=cfg, preserve_pdf_page_provenance=True)
        # Native pypdf layout runs against actual fixture. It must not change baseline.
        _, native = p.parse_pdfs(**args, recover_layout_table_candidates=True)
        assert [x.text for x in native[:len(old)]] == [x.text for x in old]
        load = p._SnapshotPDFReader.load_data
        def inject(self, *a, **kw):
            docs = load(self, *a, **kw)
            data = [
                cap(1) + cap(9) + cap(11) + cap(11),
                "See Table 10 for OS." + BODY + "Table 12. OS discussion\nThis prose numbers 5 items.\nA second line has 10 items.\nAnd HR 0.5 in prose.\n"
                + "Table 13. Synthetic OS\n",
                BODY + cap(9),
                cap(1),
            ]
            self.layout_text = {d.id_: text for d, text in zip(docs, data)}
            return docs
        with patch.object(p._SnapshotPDFReader, "load_data", inject):
            _, new = p.parse_pdfs(**args, recover_layout_table_candidates=True)
        for mode in (MetadataMode.NONE, MetadataMode.EMBED, MetadataMode.LLM):
            assert [x.get_content(metadata_mode=mode) for x in new[:len(old)]] == [
                x.get_content(metadata_mode=mode) for x in old]
        assert [x.metadata["chunk_id"] for x in new] == list(range(len(new)))
        got = [(x.metadata["table_label"], x.metadata["pdf_physical_page"])
               for x in new[len(old):] if x.metadata["section_type"] == "layout_table_candidate"]
        assert got == [("Table 9", 1), ("Table 9", 3)], got
        try:
            p.parse_pdfs(files=[path], config=cfg, recover_layout_table_candidates=True)
        except ValueError:
            pass
        else:
            raise AssertionError("provenance required")
        print("Native layout baseline unchanged; controlled sidecar recovered 2 unique page anchors; 5 negatives excluded")

if __name__ == "__main__":
    main()
