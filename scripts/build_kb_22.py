"""Build the experimental 22-paper index without deleting prior data."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
_SRC = _PROJECT_ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

import chromadb  # noqa: E402
from llama_index.core import StorageContext, VectorStoreIndex  # noqa: E402
from llama_index.embeddings.huggingface import HuggingFaceEmbedding  # noqa: E402
from llama_index.vector_stores.chroma import ChromaVectorStore  # noqa: E402

from ingestion.pdf_parser import parse_pdfs  # noqa: E402
from ingestion.vector_store import require_empty_destination  # noqa: E402
from utils.config_loader import load_config  # noqa: E402
from utils.paths import data_path  # noqa: E402

_COLLECTION_NAME = "oncoimmuno_rag_22"
_DB_PATH = data_path("vector_db_22")


def collect_all_pdfs() -> list[Path]:
    sources = [
        data_path("raw"),
        _PROJECT_ROOT / "verification",
        _PROJECT_ROOT / "holdout",
    ]
    out: list[Path] = []
    for src in sources:
        if not src.is_dir():
            print(f"[skip] {src} not a directory", file=sys.stderr)
            continue
        for p in sorted(src.glob("*.pdf")):
            out.append(p)
    return out


def build_22_paper_db(*, output: Path = _DB_PATH) -> tuple[int, int]:
    require_empty_destination(output)
    pdfs = collect_all_pdfs()
    if not pdfs:
        raise FileNotFoundError("No PDFs were found in the benchmark inputs")
    cfg = load_config()
    print(f"[build_kb_22] {len(pdfs)} PDFs to ingest")
    _, chunks = parse_pdfs(files=pdfs, config=cfg)
    if not chunks:
        raise RuntimeError("No chunks were produced; no index was written")
    print(f"[build_kb_22] {len(chunks)} chunks parsed")

    # Coerce non-scalar metadata fields to strings so ChromaDB accepts them.
    # The parser emits some list/tuple metadata (e.g. ``contains_endpoints``
    # from the table extractor); Chroma only persists str/int/float/None.
    def _scrub(m):
        out: dict = {}
        for k, v in (m or {}).items():
            if v is None or isinstance(v, (str, int, float, bool)):
                if isinstance(v, bool):
                    out[k] = str(v)
                else:
                    out[k] = v
            elif isinstance(v, (list, tuple, set)):
                out[k] = ",".join(str(x) for x in v)
            else:
                out[k] = str(v)
        return out

    for ch in chunks:
        ch.metadata = _scrub(ch.metadata)
        # ``excluded_embed_metadata_keys`` is a list — also flatten
        if hasattr(ch, "excluded_embed_metadata_keys"):
            ee = ch.excluded_embed_metadata_keys
            if not isinstance(ee, (list, tuple)) or (
                ee and not all(isinstance(x, str) for x in ee)
            ):
                ch.excluded_embed_metadata_keys = list(ee) if ee else []
    print("[build_kb_22] metadata fields coerced to str/int/float/None")

    # Build embedder
    embed_model = HuggingFaceEmbedding(model_name=cfg.embedding_model)

    # ChromaDB persist
    client = chromadb.PersistentClient(path=str(output))
    collection = client.get_or_create_collection(_COLLECTION_NAME)
    vector_store = ChromaVectorStore(chroma_collection=collection)
    storage_context = StorageContext.from_defaults(vector_store=vector_store)

    print(f"[build_kb_22] Embedding {len(chunks)} chunks ... (this will take a few minutes)")
    VectorStoreIndex.from_documents(
        chunks,
        storage_context=storage_context,
        embed_model=embed_model,
        show_progress=True,
    )

    (output / "embedding-manifest.json").write_text(
        json.dumps({"embedding_model": cfg.embedding_model}, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    final_count = collection.count()
    print(f"[build_kb_22] Done: {final_count} chunks in {_COLLECTION_NAME}")
    return len(pdfs), len(chunks)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=_DB_PATH, help="New or empty directory")
    build_22_paper_db(output=parser.parse_args().output)
