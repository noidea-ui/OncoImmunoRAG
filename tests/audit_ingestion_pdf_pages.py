"""Audit synthetic physical pages, PDF labels and footer text via real parse_pdfs."""
from pathlib import Path
from tempfile import TemporaryDirectory

from pypdf import PdfReader
from ingestion.pdf_parser import parse_pdfs
from utils.config_loader import AppConfig


def fixture(path, *, long_text=False):
    lines = [
        ["Results", "VISIBLE-701", "Table 1. Synthetic OS record", "Heading", "ROW-ALPHA HR 0.50", "End record"],
        ["Results", "VISIBLE-702", "Table 1. Synthetic PFS continuation"],
        ["ROW-BETA HR 0.75", "PFS summary", "End record", "Figure 2. boundary", "VISIBLE-703"],
        ["Results", "VISIBLE-704", "Table 1. Synthetic PFS standalone", "Heading", "ROW-GAMMA HR 0.62", "End record"],
    ]
    if long_text:
        # Keep one Results paragraph far above the 1024-token chunk budget.
        # A single PDF text line prevents incidental newlines from avoiding the tokenizer.
        lines[2].append(" ".join(f"Synthetic observation number {i} is not evidence." for i in range(600)))
    objects = [
        "<< /Type /Catalog /Pages 2 0 R /PageLabels << /Nums [0 << /S /D /St 41 >>] >> >>",
        "<< /Type /Pages /Kids [4 0 R 6 0 R 8 0 R 10 0 R] /Count 4 >>",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    for i, page in enumerate(lines):
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {5 + 2*i} 0 R >>"
        )
        stream = "BT /F1 12 Tf 72 700 Td 16 TL " + " T* ".join(f"({line}) Tj" for line in page) + " ET"
        objects.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for i, body in enumerate(objects, 1):
        offsets.append(len(out))
        out.extend(f"{i} 0 obj\n{body}\nendobj\n".encode("ascii"))
    xref = len(out)
    out.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode())
    for offset in offsets[1:]:
        out.extend(f"{offset:010} 00000 n \n".encode())
    out.extend(f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    path.write_bytes(out)


def main():
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "audit.pdf"
        fixture(path)
        pdf = PdfReader(path)
        assert pdf.page_labels == ["41", "42", "43", "44"]
        for physical, page in enumerate(pdf.pages, 1):
            assert f"VISIBLE-70{physical}" in page.extract_text()
            print(f"fixture physical={physical} PDF-label={pdf.page_labels[physical-1]} printed=70{physical}")
        docs, chunks = parse_pdfs(files=[path], config=AppConfig("", "unused", 1024, 200))
    assert all(any(marker in d.text for d in docs) for marker in ("ROW-ALPHA", "ROW-BETA", "VISIBLE-702"))
    def page_labels(items):
        return [d.metadata.get("page_label") for d in items]
    prose = [d for d in chunks if d.metadata.get("section_type") != "table_summary"]
    tables = [d for d in chunks if d.metadata.get("section_type") == "table_summary"]
    print(f"reader_count={len(docs)} reader_page_labels={page_labels(docs)}")
    print(f"prose_count={len(prose)} prose_page_labels={page_labels(prose)}")
    assert page_labels(docs) == ["41", "42", "43", "44"]
    for marker, expected in (("ROW-ALPHA", "41"), ("VISIBLE-702", "42"), ("ROW-BETA", "43"), ("ROW-GAMMA", "44")):
        tagged = [d for d in prose if marker in d.text]
        assert tagged and set(page_labels(tagged)) == {expected}
        print(f"prose_marker={marker} labels={page_labels(tagged)}")
    for t in tables:
        print(f"table={t.metadata.get('table_label')} title={t.metadata.get('table_title')} "
              f"labels={page_labels([t])} alpha={'ROW-ALPHA' in t.text} beta={'ROW-BETA' in t.text} "
              f"meta_keys={sorted(t.metadata)}")
    assert any("ROW-ALPHA" in t.text and t.metadata.get("table_label") == "Table 1" for t in tables)
    assert any("ROW-GAMMA" in t.text and t.metadata.get("table_label") == "Table 1" for t in tables)
    assert sum(t.metadata.get("table_label") == "Table 1" for t in tables) == 2
    continuation = [t for t in tables if "Synthetic PFS continuation" in t.text]
    bleed = any("ROW-BETA" in t.text for t in continuation)
    assert not continuation and not any("ROW-BETA" in t.text for t in tables)
    print(f"table_repeat_count={len(tables)} cross_page_caption_row_link={bleed} "
          f"continuation_summaries={len(continuation)}")
    assert all("page_label" not in t.metadata for t in tables), "Review table provenance behavior change"


if __name__ == "__main__":
    main()
