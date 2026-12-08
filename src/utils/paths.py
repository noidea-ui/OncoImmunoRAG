"""Shared writable data paths; never redirect the source tree."""

from __future__ import annotations

import os
from pathlib import Path

from utils.config_loader import resolve_config_path


def data_root() -> Path:
    """Return the configured data directory, relative to the repo if needed."""
    root = resolve_config_path().parent
    configured = os.environ.get("ONCO_DATA_DIR", "").strip()
    if not configured:
        return root / "data"
    override = Path(configured).expanduser()
    return override if override.is_absolute() else root / override


def data_path(*parts: str) -> Path:
    return data_root().joinpath(*parts)
