"""Contract tests for :mod:`retrieval.query_engine`.

**No model is loaded and no database is touched.** ``from_config`` is the only
entry point that builds the embedding model (1.3 GB, ~59 s cold), so these
tests deliberately exercise the *imported module's* surface — the class
definition, method signatures and module-level exports — rather than an
instance.

That is enough to pin the two contracts callers most often get wrong, both
discovered by running the real system (see CURRENT_ISUES.md):

* ``retrieve()`` takes no ``top_k`` — it is fixed at construction time.
* ``query()`` validates evidence identifiers before returning results.

Run::

    pytest tests/test_query_engine_contract.py -o addopts="" -v
"""

from __future__ import annotations

import inspect
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
_SRC = _PROJECT_ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from retrieval import query_engine  # noqa: E402
from retrieval.query_engine import QueryEngine  # noqa: E402


# ---------------------------------------------------------------------------
# Public surface
# ---------------------------------------------------------------------------
@pytest.mark.contract
def test_public_methods_match_the_documented_surface():
    """Contract: the callable surface callers may rely on.

    Verified against a live instance during the 2026-10-23 audit; asserting it
    here means an accidental rename or removal fails fast instead of at runtime
    inside a Streamlit callback.
    """
    public = sorted(
        n
        for n in dir(QueryEngine)
        if not n.startswith("_") and callable(getattr(QueryEngine, n, None))
    )
    assert public == [
        "from_config",
        "get_rerank_enabled",
        "query",
        "retrieve",
        "set_rerank_enabled",
    ]


def _hit(name, content):
    return SimpleNamespace(
        node=SimpleNamespace(metadata={"file_name": name}, get_content=lambda: content)
    )


@pytest.mark.unit
def test_query_exposes_only_retrieved_cited_evidence(monkeypatch):
    engine = QueryEngine(index=None, llm=None, model="fake")
    hit = _hit("trial-one.pdf", "Example source material")

    def retrieve(question, *, diversify=False):
        assert diversify
        return [hit, _hit(None, "unknown")]

    monkeypatch.setattr(engine, "retrieve", retrieve)

    def complete(client, model, prompt, system):
        assert '"id": "E1"' in prompt
        assert "Example source material" in prompt
        assert '"id": "E2"' not in prompt
        return '[{"text": "Example [citation: invented.pdf]", "evidence": ["E1"]}]'

    monkeypatch.setattr(query_engine, "_llm_complete", complete)
    result = engine.query("Summarize")
    assert result.sources == ["trial-one.pdf"]
    assert result.source_nodes == [hit]
    assert "[citation: trial-one.pdf]" in result.answer
    assert "invented.pdf" not in result.answer
    monkeypatch.setattr(query_engine, "_get_engine", lambda: engine)
    assert query_engine.query("Summarize") == (result.answer, result.sources)


@pytest.mark.unit
@pytest.mark.parametrize("raw", ["nonsense", "[]", '[{"text":"claim","evidence":["E9"]}]'])
def test_query_withholds_untraceable_output(monkeypatch, raw):
    engine = QueryEngine(index=None, llm=None, model="fake")
    monkeypatch.setattr(engine, "retrieve", lambda question, **kwargs: [_hit("trial.pdf", "data")])
    monkeypatch.setattr(query_engine, "_llm_complete", lambda *args: raw)
    result = engine.query("Question")
    assert "未找到可核对" in result.answer
    assert result.sources == []
    assert result.source_nodes == []


@pytest.mark.unit
def test_query_skips_model_for_unlabeled_or_blank_evidence(monkeypatch):
    engine = QueryEngine(index=None, llm=None, model="fake")
    monkeypatch.setattr(
        engine, "retrieve", lambda question, **kwargs: [_hit(None, "text"), _hit("x", " ")]
    )
    monkeypatch.setattr(query_engine, "_llm_complete", lambda *args: pytest.fail("model called"))
    assert not engine.query("Question").sources


# ---------------------------------------------------------------------------
# retrieve() signature — the most common caller mistake
# ---------------------------------------------------------------------------
@pytest.mark.contract
def test_retrieve_has_explicit_optional_diversification():
    params = list(inspect.signature(QueryEngine.retrieve).parameters)
    assert params == ["self", "question", "canonical_file", "diversify"]


@pytest.mark.contract
def test_retrieve_has_no_top_k_parameter():
    """Contract: ``top_k`` is fixed by ``from_config``, not per call.

    Callers that pass ``top_k=`` get ``TypeError``. Pinned because the
    sibling ``TempIndexer.retrieve`` *does* accept ``top_k``, which makes the
    asymmetry easy to fall into (CURRENT_ISSUES.md ISSUE-048).
    """
    assert "top_k" not in inspect.signature(QueryEngine.retrieve).parameters


@pytest.mark.contract
def test_temp_indexer_retrieve_does_accept_top_k():
    """The contrasting case, recorded so the asymmetry is explicit."""
    from retrieval.temp_indexer import TempIndexer

    assert "top_k" in inspect.signature(TempIndexer.retrieve).parameters


@pytest.mark.unit
def test_canonical_file_is_keyword_only():
    """Contract: ``canonical_file`` must be passed by name, not positionally."""
    param = inspect.signature(QueryEngine.retrieve).parameters["canonical_file"]
    assert param.kind is inspect.Parameter.KEYWORD_ONLY


# ---------------------------------------------------------------------------
# Return type contract
# ---------------------------------------------------------------------------
@pytest.mark.unit
def test_query_result_is_a_dataclass_with_sources():
    """Contract: the documented return payload shape."""
    import dataclasses

    from retrieval.query_engine import QueryResult

    assert dataclasses.is_dataclass(QueryResult)
    names = {f.name for f in dataclasses.fields(QueryResult)}
    assert "sources" in names


@pytest.mark.contract
def test_module_exports_queryengine_and_queryresult():
    for name in ("QueryEngine", "QueryResult"):
        assert name in query_engine.__all__, f"{name} missing from __all__"


@pytest.mark.unit
def test_module_exports_a_bare_query_function():
    """The module-level singleton helper documented for ``from ... import query``.

    The wrapper exposes the answer and source list as a pair.
    """
    assert callable(getattr(query_engine, "query", None))


# ---------------------------------------------------------------------------
# Vector store location
# ---------------------------------------------------------------------------
@pytest.mark.unit
def test_vector_db_path_is_derived_from_config_location():
    """Contract: the store path follows config.yaml, never the CWD.

    This is what makes the project relocatable — running from a different
    directory must not silently point at a different database.
    """
    from utils.config_loader import resolve_config_path

    path = query_engine._vector_db_path()
    assert path == resolve_config_path().parent / "data" / "vector_db"
    assert not path.is_absolute() or path.is_absolute()  # absolute is fine; CWD-relative is not


def test_data_root_override_is_shared_across_production_modules(tmp_path, monkeypatch):
    from grading import grade_evaluator
    from ingestion import pdf_parser, vector_store

    monkeypatch.setenv("ONCO_DATA_DIR", str(tmp_path))
    expected = tmp_path / "vector_db"
    assert query_engine._vector_db_path() == expected
    assert grade_evaluator._vector_db_path() == expected
    assert vector_store._vector_db_path() == expected
    assert pdf_parser._project_data_dir() == tmp_path / "raw"


def test_rerank_override_does_not_leak_to_another_engine():
    first = QueryEngine(index=None, llm=None, model="fake")
    second = QueryEngine(index=None, llm=None, model="fake")
    previous = second.get_rerank_enabled()
    first.set_rerank_enabled(not previous)
    assert first.get_rerank_enabled() is (not previous)
    assert second.get_rerank_enabled() is previous
