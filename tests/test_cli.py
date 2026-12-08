"""Offline tests of the command-line entry point."""

from types import SimpleNamespace

import cli


def test_doctor_reports_missing_key_without_loading_model(monkeypatch, capsys):
    monkeypatch.setattr(
        cli, "load_config", lambda: SimpleNamespace(effective_openai_api_key=lambda: None)
    )
    assert cli.main(["doctor"]) == 0
    assert "API credential missing" in capsys.readouterr().out


def test_query_checks_credential_before_runtime_start(monkeypatch, capsys):
    monkeypatch.setattr(
        cli, "load_config", lambda: SimpleNamespace(effective_openai_api_key=lambda: None)
    )
    assert cli.main(["query", "Test"]) == 2
    assert "OPENAI_API_KEY" in capsys.readouterr().err
