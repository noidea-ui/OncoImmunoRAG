"""Keep reproduced figures separate from the historical tracked results."""

import os
from pathlib import Path


def figure_output(filename: str) -> Path:
    root = Path(__file__).resolve().parents[1]
    requested = os.environ.get("ONCO_FIGURE_DIR", "").strip()
    directory = Path(requested).expanduser() if requested else root / "result" / "generated"
    directory.mkdir(parents=True, exist_ok=True)
    return directory / filename
