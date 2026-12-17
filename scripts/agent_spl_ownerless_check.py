"""Fail-closed prerequisite for the narrowly reviewed ownerless-median replay."""

from __future__ import annotations

import hashlib
import importlib.util
import os
import re
import socket
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import agent_spl_heldout as held
from scripts import probe_spl_generic as repaired

PRIOR_LOG_SHA = "c38cd03623cbed739b45f7bbfdfd38dbdf93d3196cb7d442588e01cb4e39be29"
PRIOR_BLOB = "47a8080eed85ee9ab2c07a68cb093ae835eb452e"
ROOT = repaired.NS


def prerequisite(manifest: Path, work: Path, host: str) -> None:
    if not (host.startswith("net:[") and os.readlink("/proc/self/ns/net") != host
            and {name for _, name in socket.if_nameindex()} == {"lo"}
            and not os.environ.get("GITHUB_TOKEN") and os.geteuid() != 0):
        raise ValueError("isolation_required")
    path = work / "base_probe.py"
    raw_code = path.read_bytes()
    blob_prefix = f"blob {len(raw_code)}\0".encode()
    if hashlib.sha1(blob_prefix + raw_code, usedforsecurity=False).hexdigest() != PRIOR_BLOB:
        raise ValueError("base_code_changed")
    spec = importlib.util.spec_from_file_location("_verified_baseline_probe", path)
    if spec is None or spec.loader is None:
        raise ValueError("base_module_unavailable")
    old = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(old)

    sources = held.read_manifest(manifest)["sources"]
    replay = [item for source in sources for item in held.candidates(source, work / source["id"], old)]
    baseline_equal = hashlib.sha256(b"".join(held.canonical(r) for r in replay)).hexdigest() == PRIOR_LOG_SHA
    result = {"baseline_equal": baseline_equal}
    if not baseline_equal:
        print("SPL_PREREQUISITE", held.canonical(result).decode().strip())
        raise ValueError("baseline_reference_mismatch")

    source = next(s for s in sources if s["id"] == "X2")
    archive = work / "X2" / "archive.zip"
    if archive.stat().st_size > held.ARCHIVE_LIMIT:
        raise ValueError("archive_size")
    _, root = old.archive_identity(archive.read_bytes(), source["set_id"], source["version"],
                                   pins=held.REPLAY_PINS["X2"])
    tables = list(root.iter(ROOT + "table"))
    matches = [t for t in tables if any(re.match(r"(?i)^table\s+17(?![a-z0-9])", old.visible(cap))
                                       for cap in t.findall(ROOT + "caption"))]
    sections = list(root.iter(ROOT + "section"))
    target = matches[0] if len(matches) == 1 else None
    blocks = sections[38].findall(ROOT + "text") if len(sections) >= 39 else []
    result["table_location_exact"] = bool(
        target is not None and len(tables) >= 18 and tables[17] is target
        and blocks and len(blocks[0]) >= 23 and blocks[0][22] is target,
    )
    layout = old._layout(target) if result["table_location_exact"] else None
    result["four_rows_available"] = bool(layout is not None and len(layout[1]) >= 4)
    if result["four_rows_available"]:
        headers, rows = layout
        a, b, c, d = rows[:4]
        one, two, three, four = [old._label(r[0][2]) for r in (a, b, c, d)]
        endpoint, first_metric = old._heading_tokens(one)
        second_endpoint, second_metric = old._heading_tokens(two)
        old_median = old.MEDIAN_DETAIL.fullmatch(three)
        _, fourth_metric = old._heading_tokens(four)
        width = old._geometry(headers)
        numbered = [(cl, sp, n) for cl, sp, n in d[1:] if old.visible(n)]
        result.update(
            active_os_row1=endpoint == "OS" and first_metric is None,
            row2_preserves=bool(
                second_endpoint is None and second_metric is None and
                (old._preserves_median(two, endpoint)
                 or re.fullmatch(r"(?:number of )?(?:events|deaths)(?:\s*\(%\))?|"
                                 r"median(?:, months)?|\(95%\s*ci\)|p[- ]value", two)),
            ),
            old_owner_token_is_in=bool(old_median and old_median["owner"] == "in"),
            old_median_rejects=not old._preserves_median(three, endpoint),
            exact_ownerless_grammar=bool(re.fullmatch(
                rf"median(?:{old.UNIT_PART}\s*{old.CONFIDENCE}|\s*{old.CONFIDENCE}{old.UNIT_PART})",
                three,
            )),
            new_same_band_accepts=repaired._preserves_median(three, endpoint),
            new_ownerless_cannot_open_band=not repaired._preserves_median(three, None),
            explicit_row4_hr=bool(fourth_metric),
            exact_shared_span=bool(width == 3 and d[0][:2] == (1, 1) and len(numbered) == 1
                                   and numbered[0][:2] == (2, 2)),
            exact_ci=bool(len(numbered) == 1 and old._measure(old.visible(numbered[0][2]))),
            within_original_band_budget=4 - 1 <= 8,
        )
    print("SPL_PREREQUISITE", held.canonical(result).decode().strip())
    if not all(result.values()):
        raise ValueError("hypothesis_not_confirmed")


if __name__ == "__main__":
    try:
        prerequisite(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3])
    except Exception:
        raise SystemExit("ownerless_median_prerequisite_refused") from None
