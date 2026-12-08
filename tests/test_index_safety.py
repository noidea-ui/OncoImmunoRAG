"""Exercise index rebuild safeguards with temporary directories only."""

import pytest

from ingestion import vector_store


@pytest.mark.unit
def test_existing_index_is_not_touched(tmp_path, monkeypatch):
    sentinel = tmp_path / "chroma.sqlite3"
    sentinel.write_bytes(b"existing data")
    monkeypatch.setattr(vector_store, "load_config", lambda: object())

    def unexpected_parse(**kwargs):
        pytest.fail("unexpected parse")

    monkeypatch.setattr(vector_store, "parse_pdfs", unexpected_parse)
    with pytest.raises(FileExistsError):
        vector_store.build_index(output=tmp_path)
    assert sentinel.read_bytes() == b"existing data"


@pytest.mark.unit
def test_no_input_does_not_create_output(tmp_path, monkeypatch):
    target = tmp_path / "new"
    monkeypatch.setattr(vector_store, "load_config", lambda: object())
    monkeypatch.setattr(vector_store, "parse_pdfs", lambda **kwargs: ([], []))
    with pytest.raises(RuntimeError, match="No chunked Documents"):
        vector_store.build_index(output=target)
    assert not target.exists()
