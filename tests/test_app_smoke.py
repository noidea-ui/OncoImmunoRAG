"""Smoke test of the actual Web entry point, without data or credentials."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

_APP = Path(__file__).resolve().parents[1] / "app.py"


@pytest.mark.integration
def test_app_renders_three_tabs_without_a_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """A clean checkout renders its navigation before any live calls."""
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    app = AppTest.from_file(str(_APP), default_timeout=30).run()

    assert not app.exception
    assert [tab.label for tab in app.tabs][:3] == [
        "📚 Tab 1 · 库内文献分级",
        "🔍 Tab 2 · PubMed 检索与分级",
        "📥 Tab 3 · 手动输入 / PDF",
    ]
    assert any("OPENAI_API_KEY" in element.value for element in app.error)


@pytest.mark.integration
def test_cross_paper_engine_initializes_only_after_explicit_query(monkeypatch):
    from types import SimpleNamespace

    from retrieval.query_engine import QueryEngine, QueryResult

    calls = []

    def fake_engine(cls, cfg):
        calls.append("initialized")
        return SimpleNamespace(
            set_rerank_enabled=lambda enabled: None,
            query=lambda question: QueryResult(f"Synthetic answer: {question}", ["study.pdf"], []),
        )

    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-key-not-sent")
    monkeypatch.setattr(QueryEngine, "from_config", classmethod(fake_engine))
    app = AppTest.from_file(str(_APP), default_timeout=30).run()
    assert not app.exception
    assert calls == []
    question = next(e for e in app.text_input if e.label == "跨论文问答")
    question.set_value("test question")
    app.button(key="legacy_global_qa").click().run()
    assert not app.exception
    assert calls == ["initialized"]
    messages = [e.value for e in app.markdown]
    errors = [e.value for e in app.error]
    assert any("Synthetic answer: test question" in message for message in messages), errors
