"""Opt-in physical page provenance replay against the current parser."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from llama_index.core.schema import MetadataMode

from audit_ingestion_pdf_pages import fixture, main as baseline
from ingestion.pdf_parser import parse_pdfs
from utils.config_loader import AppConfig


def check(path, expected_labels):
    cfg = AppConfig("", "unused", 1024, 200)
    _, old = parse_pdfs(files=[path], config=cfg)
    _, new = parse_pdfs(files=[path], config=cfg, preserve_pdf_page_provenance=True)
    for mode in (MetadataMode.NONE, MetadataMode.EMBED, MetadataMode.LLM):
        assert [x.get_content(metadata_mode=mode) for x in new] == [
            x.get_content(metadata_mode=mode) for x in old
        ], mode
    assert [x.metadata["chunk_id"] for x in new] == [x.metadata["chunk_id"] for x in old]
    assert all("pdf_physical_page" not in x.metadata for x in old)
    tables = [x for x in new if x.metadata.get("section_type") == "table_summary"]
    assert [x.metadata["table_label"] for x in tables] == ["Table 1", "Table 1"]
    assert [x.metadata["pdf_physical_page"] for x in tables] == [1, 4]
    assert [x.metadata["pdf_page_label"] for x in tables] == expected_labels
    digest = sha256(path.read_bytes()).hexdigest()
    assert {x.metadata["pdf_sha256"] for x in tables} == {digest}
    assert not any("ROW-BETA" in x.text for x in tables)
    print(f"physical pages 1,4, PDF labels {expected_labels}; OFF/ON content identical")
    return digest


if __name__ == "__main__":
    baseline()
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "audit.pdf"
        fixture(path)
        v1 = check(path, ["41", "44"])
        before = path.read_bytes()
        # Same-width substitution keeps PDF xref offsets valid, creating duplicate labels.
        path.write_bytes(before.replace(b"/S /D /St 41", b"/P (dup)    "))
        assert check(path, ["dup", "dup"]) != v1
