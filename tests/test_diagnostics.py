"""Exercises a cp936 stream without relying on a Windows runner."""

from io import BytesIO, TextIOWrapper

from utils.diagnostics import configure_console, public_error


def test_legacy_console_can_print_unencodable_labels(monkeypatch):
    raw = BytesIO()
    out = TextIOWrapper(raw, encoding="cp936")
    with monkeypatch.context() as patch:
        patch.setattr("sys.stdout", out)
        patch.setattr("sys.stderr", out)
        configure_console()
        print("研究 📚", flush=True)
    assert "研究" in raw.getvalue().decode("cp936")
    assert b"\\U0001f4da" in raw.getvalue()


def test_failure_messages_do_not_include_raw_payload(caplog):
    assert public_error("检索失败", RuntimeError("private payload")) == "检索失败（RuntimeError）"
    assert caplog.records[-1].onco_stage == "检索失败"
    assert caplog.records[-1].onco_error_type == "RuntimeError"
    assert "private payload" not in caplog.text
