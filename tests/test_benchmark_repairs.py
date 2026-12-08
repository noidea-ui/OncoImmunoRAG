"""Check the 22-paper tooling with no PDFs, models or existing data."""

from types import SimpleNamespace

import pytest

from scripts import build_kb_22, run_search_ab_eval


def test_benchmark_builder_leaves_existing_index_intact(tmp_path):
    marker = tmp_path / "chroma.sqlite3"
    marker.write_bytes(b"kept")
    with pytest.raises(FileExistsError):
        build_kb_22.build_22_paper_db(output=tmp_path)
    assert marker.read_bytes() == b"kept"


def test_recall_counts_unique_papers_and_not_the_sixth_result():
    def hit(name):
        return SimpleNamespace(node=SimpleNamespace(metadata={"file_name": name}))

    q = run_search_ab_eval.Query("example", "test", ("a.pdf", "b.pdf"), "unknown")
    hits = [hit(name) for name in ("x", "a.pdf", "a.pdf", "x", "x", "b.pdf")]
    result = run_search_ab_eval._compute_metrics(q, hits, rerank_enabled=False)
    assert result.file_recall_at_5 == 0.5
    assert result.mrr == 0.5
    assert len(result.top5_files) == 5
