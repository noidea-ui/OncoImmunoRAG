"""Verify the single observed PFS descriptive-row reset before allowing replay."""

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

PRIOR_LOG_SHA = "b5feac52d08e530972587035b3d3647a0e99e46b7084712ae38ecbeb9905b162"
PRIOR_BLOB = "d441c7ae5dc08a6e9352fc4afc9fa089cc44c4fc"
NS = repaired.NS


def observe(root, old) -> dict:
    tables = list(root.iter(NS + "table"))
    sections = list(root.iter(NS + "section"))
    match = [t for t in tables if any(re.match(r"(?i)^table\s+16(?![a-z0-9])", old.visible(c))
                                     for c in t.findall(NS + "caption"))]
    blocks = sections[70].findall(NS + "text") if len(sections) >= 71 else []
    t = match[0] if len(match) == 1 else None
    location = bool(t is not None and len(tables) >= 18 and tables[17] is t and
                    blocks and len(blocks[0]) >= 39 and blocks[0][38] is t)
    layout = old._layout(t) if location else None
    result = dict(locator=[18, 71, 1, 39], anchor=1, event=2, median=3, hr_row=4,
                  exact_location=location, layout_and_rows=bool(layout and len(layout[1]) >= 4))
    if not result["layout_and_rows"]:
        return dict(result, passed=False, block="location_or_layout")
    heads, rows = layout
    a, e, m, r = rows[:4]
    width = old._geometry(heads)
    label = old._label(e[0][2])
    tails = [old._label(node) for _, _, node in e[1:]]
    l_arm, r_arm = (old._label(n) for _, _, n in heads[1:]) if len(heads) == 3 else ("", "")
    # Independently split count and percent before checking range. Do not log the actual values.
    parts = [re.fullmatch(r"(0|[1-9][0-9]{0,7})\s*\(\s*([0-9]{1,3})\s*%?\s*\)", s)
             for s in tails]
    position = [(c, s, n) for c, s, n in r[1:] if old.visible(n)]
    endpoint, metric = old._heading_tokens(old._label(r[0][2]))
    result.update(
        explicit_bicr_heading=old._qualified_pfs_heading(a, width),
        exact_event_label=label == "disease progression or death (%)",
        event_shape=[(c, s) for c, s, _ in e] == [(1, 1), (2, 1), (3, 1)],
        distinct_arm_positions=bool(l_arm and r_arm and l_arm != r_arm and width == 3
                                    and [(c, s) for c, s, _ in heads] == [(1, 1), (2, 1), (3, 1)]),
        integer_percent_summaries=len(parts) == 2 and all(p and 0 <= int(p[2]) <= 100 for p in parts),
        old_event_resets=(old._heading_tokens(label) == (None, None)
                          and not old._preserves_median(label, "PFS")
                          and not re.fullmatch(r"(?:number of )?(?:events|deaths)(?:\s*\(%\))?|"
                                               r"median(?:, months)?|\(95%\s*ci\)|p[- ]value", label)),
        new_event_qualifies=repaired._pfs_event_summary(e, heads),
        row3_old_live_median=old._preserves_median(old._label(m[0][2]), "PFS"),
        explicit_row4_hr=endpoint is None and bool(metric),
        row4_shared_span=bool(width == 3 and r[0][:2] == (1, 1) and len(position) == 1
                              and position[0][:2] == (2, 2)),
        row4_valid_ci=bool(len(position) == 1 and old._measure(old.visible(position[0][2]))),
        within_existing_band=4 - 1 <= 8,
    )
    block = next((k for k, v in result.items() if v is False), None)
    return dict(result, passed=block is None, block=block)


def gated_replay(manifest: Path, work: Path, host: str) -> None:
    if not (host.startswith("net:[") and os.readlink("/proc/self/ns/net") != host
            and {name for _, name in socket.if_nameindex()} == {"lo"}
            and not os.environ.get("GITHUB_TOKEN") and os.geteuid() != 0):
        raise ValueError("isolation_required")
    path = work / "base_probe.py"
    code = path.read_bytes()
    prefix = f"blob {len(code)}\0".encode()
    if hashlib.sha1(prefix + code, usedforsecurity=False).hexdigest() != PRIOR_BLOB:
        raise ValueError("prior_parser_pin")
    spec = importlib.util.spec_from_file_location("_verified_baseline_probe", path)
    if spec is None or spec.loader is None:
        raise ValueError("base_module_unavailable")
    old = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(old)

    sources = held.read_manifest(manifest)["sources"]
    prior = [x for src in sources for x in held.candidates(src, work / src["id"], old)]
    same = hashlib.sha256(b"".join(held.canonical(x) for x in prior)).hexdigest() == PRIOR_LOG_SHA
    print("EVENT_BASELINE", held.canonical(dict(baseline_equal=same, isolated=True)).decode().strip())
    if not same:
        raise ValueError("prior_predictions_changed")

    source = next(src for src in sources if src["id"] == "X1")
    path = work / "X1" / "archive.zip"
    if path.stat().st_size > held.ARCHIVE_LIMIT:
        raise ValueError("archive_size")
    _, root = old.archive_identity(path.read_bytes(), source["set_id"], source["version"],
                                   pins=held.REPLAY_PINS["X1"])
    diagnostic = observe(root, old)
    print("EVENT_PREREQUISITE", held.canonical(diagnostic).decode().strip())
    if not diagnostic["passed"]:
        raise ValueError("observed_event_hypothesis_false")

    candidate = [x for src in sources for x in held.candidates(src, work / src["id"], repaired)]
    before = {held.canonical(x) for x in prior if x["type"] == "candidate"}
    after = {held.canonical(x) for x in candidate if x["type"] == "candidate"}
    added = after - before
    exactly_one = len(added) == 1
    targets = dict(table=18, section=71, text=1, table_child=39, endpoint_row=1,
                   row=4, cell=2, column=2, colspan=2, assessor="BICR", endpoint="PFS",
                   hr="0.43", ci_lower="0.35", ci_upper="0.54", ci_level="95",
                   registry=None, hr_direction=None, population=None, contrast_order=None)
    if exactly_one:
        rec = next(x for x in candidate if held.canonical(x) in added)
        exact_target = rec["id"] == "X1" and all(rec["record"][k] == v for k, v in targets.items())
    else:
        exact_target = False
    duplicate_free = len(after) == sum(r["type"] == "candidate" for r in candidate)
    gates = dict(prior_records_identical=before <= after, exactly_one_new=exactly_one,
                 expected_exact_target=exact_target, duplicate_free=duplicate_free)
    print("EVENT_GATES", held.canonical(gates).decode().strip())
    if not all(gates.values()):
        raise ValueError("open_replay_candidate_gate")


if __name__ == "__main__":
    try:
        gated_replay(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3])
    except Exception:
        raise SystemExit("pfs_event_prerequisite_refused") from None
