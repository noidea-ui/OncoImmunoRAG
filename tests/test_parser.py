"""Preview test for :mod:`ingestion.pdf_parser`.

Loads only the **first** PDF under ``data/raw/`` (sorted alphabetically for
determinism), splits it with :class:`SentenceSplitter`, and prints a preview
of the first 2 chunks so a human can eyeball the output.

Run directly::

    python tests/test_parser.py

…or as a pytest case from the project root::

    pytest tests/test_parser.py -s

The pytest case uses a generated PDF; the direct preview uses local papers.
"""

from __future__ import annotations

import sys
from pathlib import Path

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

# Allow `python tests/test_parser.py` to resolve `ingestion` / `utils` packages
# without requiring an editable install. pytest already does this via
# `pythonpath = ["src"]` in pyproject.toml, but direct invocation needs help.
_PROJECT_ROOT = Path(__file__).resolve().parents[1]
_SRC = _PROJECT_ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

# Windows console often defaults to GBK; force UTF-8 with replacement so we
# don't crash on scientific symbols (e.g. U+077D) inside the PDF text.
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
except Exception:
    pass

from ingestion.pdf_parser import chunk_documents, load_pdfs  # noqa: E402
from utils.config_loader import load_config  # noqa: E402

_PREVIEW_CHARS = 400  # how much of each chunk to print


def _first_pdf() -> Path:
    """Return the first PDF in ``data/raw`` (alphabetical order)."""
    raw_dir = _PROJECT_ROOT / "data" / "raw"
    pdfs = sorted(raw_dir.glob("*.pdf"))
    if not pdfs:
        raise FileNotFoundError(f"No PDFs found in {raw_dir}")
    return pdfs[0]


def _preview(text: str, limit: int = _PREVIEW_CHARS) -> str:
    """Trim text and append an ellipsis if it was truncated."""
    text = text.strip()
    if len(text) <= limit:
        return text
    return text[:limit].rstrip() + " …"


def run_first_pdf_preview() -> None:
    """End-to-end smoke test: load → chunk → print first 2 chunk previews."""
    pdf = _first_pdf()
    print(f"First PDF: {pdf.name}")
    print(f"Path     : {pdf}")

    cfg = load_config()
    print(f"Config   : chunk_size={cfg.chunk_size}, chunk_overlap={cfg.chunk_overlap}")

    # `files=[pdf]` keeps this test scoped to a single document.
    file_docs = load_pdfs(files=[pdf])
    chunks = chunk_documents(file_docs, chunk_size=cfg.chunk_size, chunk_overlap=cfg.chunk_overlap)

    print(f"\nSource files : 1 ({pdf.name})")
    print(f"Chunks total : {len(chunks)}")
    print(f"Chunks shown : {min(2, len(chunks))}\n")

    for i, chunk in enumerate(chunks[:2]):
        meta = chunk.metadata or {}
        chunk_id = meta.get("chunk_id", i)
        page = meta.get("page_label") or meta.get("page_number", "?")
        print(f"--- chunk #{chunk_id} (page {page}) ---")
        print(_preview(chunk.text))
        print()


# ---- pytest entry point -----------------------------------------------
def _write_fixture_pdf(path: Path) -> None:
    """Create a one-page PDF with text and no external assets."""
    writer = PdfWriter()
    page = writer.add_blank_page(width=300, height=300)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): font}),
        }
    )
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 12 Tf 20 250 Td (Synthetic evidence fixture) Tj ET")
    page.replace_contents(stream)
    writer.write(path)


def test_pdf_chunks_are_non_empty(tmp_path: Path) -> None:
    """Real PDF extraction and chunking must work from a clean checkout."""
    pdf = tmp_path / "synthetic.pdf"
    _write_fixture_pdf(pdf)
    file_docs = load_pdfs(files=[pdf])
    chunks = chunk_documents(file_docs)
    assert len(chunks) >= 1, "expected at least one chunk"
    assert all(c.text.strip() for c in chunks), "chunks must not be empty"
    assert "Synthetic evidence fixture" in chunks[0].text
    # Sanity-check that the first 2 chunks have unique chunk_ids.
    ids = [c.metadata.get("chunk_id") for c in chunks[:2]]
    assert len(set(ids)) == len(ids), f"duplicate chunk_ids: {ids}"


# ---- direct invocation -------------------------------------------------
if __name__ == "__main__":
    run_first_pdf_preview()
