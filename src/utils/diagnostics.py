"""Safe runtime diagnostics for locally executed tools."""

from __future__ import annotations

import logging
import sys

_LOG = logging.getLogger("oncoimmunorag.runtime")


def public_error(stage: str, exc: BaseException) -> str:
    """Don't put raw request/response bodies, secrets or local paths in the UI."""
    kind = type(exc).__name__
    _LOG.warning("%s (%s)", stage, kind, extra={"onco_stage": stage, "onco_error_type": kind})
    return f"{stage}（{kind}）"


def configure_console() -> None:
    """Keep Unicode output printable when redirected to legacy terminals."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(errors="backslashreplace")
            except (OSError, ValueError):
                continue
