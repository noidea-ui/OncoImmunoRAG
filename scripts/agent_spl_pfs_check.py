"""Offline replay prerequisite for the exact PFS assessor label, scalar booleans only."""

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

PRIOR_LOG_SHA = "2b9066f38c16fcc0cfd1cc6def23806a6c2919dca8498111c1813bc34f481db8"
PRIOR_BLOB = "980b3df1db0c57adc30373689247a87b9c219d19"
NS = repaired.NS
TARGETS = {"X1": (16, 71, 39, 1, 4), "X2": (17, 39, 23, 6, 9)}
RESET_WHITELIST = re.compile(
    r"(?:number of )?(?:events|deaths)(?:\s*\(%\))?|"
    r"median(?:, months)?|\(95%\s*ci\)|p[- ]value",
)


def observe(root, old, key: str) -> tuple[dict, bool]:
    num, section, child, anchor, measure = TARGETS[key]
    info = dict(source=key, caption_number=num, table=18, section=section, text=1,
                table_child=child, anchor=anchor, hr_row=measure)
    sections = list(root.iter(NS + "section"))
    tables = list(root.iter(NS + "table"))
    rule = re.compile(rf"^table\s+{num}(?![a-z0-9])", re.I)
    matches = [t for t in tables if any(rule.match(old.visible(c))
                                       for c in t.findall(NS + "caption"))]
    blocks = sections[section - 1].findall(NS + "text") if len(sections) >= section else []
    table = matches[0] if len(matches) == 1 else None
    info["exact_locator"] = bool(table is not None and len(tables) >= 18 and table is tables[17]
                                 and blocks and len(blocks[0]) >= child and blocks[0][child-1] is table)
    layout = old._layout(table) if info["exact_locator"] else None
    info["valid_layout_and_rows"] = bool(layout and len(layout[1]) >= measure)
    if not info["valid_layout_and_rows"]:
        return dict(info, passed=False, block="locator_or_rows"), False

    heads, rows = layout
    width = old._geometry(heads)
    row = rows[anchor-1]
    label = old._label(row[0][2])
    info["exact_pfs_bicr_label"] = label == "progression-free survival per bicr"
    info["old_missing_qualified_label"] = old._heading_tokens(label) == (None, None)
    tail = [old._label(node) for _, _, node in row[1:]]
    band = ((len(row) == 1 and row[0][:2] == (1, 3))
            or ([span for _, span, _ in row] == [1, 1, 1]
                and (not any(tail) or all(re.fullmatch(r"n\s*=\s*[1-9][0-9]{0,4}", x)
                                          for x in tail))))
    info["eligible_heading_geometry"] = width == 3 and band
    info["new_gate_matches_independent_heading"] = (
        repaired._qualified_pfs_heading(row, width)
        == (info["exact_pfs_bicr_label"] and info["eligible_heading_geometry"])
    )

    resets = []
    for ri in range(anchor + 1, measure):
        intermediate = old._label(rows[ri-1][0][2])
        endpoint, metric = old._heading_tokens(intermediate)
        if endpoint or metric:
            resets.append([ri, "competing_heading_or_metric"])
        elif not (old._preserves_median(intermediate, "PFS") or RESET_WHITELIST.fullmatch(intermediate)):
            resets.append([ri, "original_reset"])
    info["intermediate_resets"] = resets
    info["original_band_survives"] = not resets
    hr = rows[measure-1]
    ep, metric = old._heading_tokens(old._label(hr[0][2]))
    cells = [(c, s, n) for c, s, n in hr[1:] if old.visible(n)]
    info.update(
        old_exact_hr_label=ep is None and bool(metric),
        exact_shared_span=width == 3 and bool(hr[0][:2] == (1, 1)
                                               and len(cells) == 1 and cells[0][:2] == (2, 2)),
        old_explicit_hr_ci=bool(len(cells) == 1 and old._measure(old.visible(cells[0][2]))),
        in_original_age=0 < measure - anchor <= 8,
    )
    checks = ("exact_pfs_bicr_label", "old_missing_qualified_label", "eligible_heading_geometry",
              "new_gate_matches_independent_heading", "original_band_survives", "old_exact_hr_label",
              "exact_shared_span", "old_explicit_hr_ci", "in_original_age")
    block = next((x for x in checks if not info[x]), None)
    return dict(info, passed=block is None, block=block), block is None


def run(manifest: Path, work: Path, host: str) -> None:
    if not (host.startswith("net:[") and os.readlink("/proc/self/ns/net") != host
            and {name for _, name in socket.if_nameindex()} == {"lo"}
            and not os.environ.get("GITHUB_TOKEN") and os.geteuid() != 0):
        raise ValueError("isolation_required")
    path = work / "base_probe.py"
    raw_code = path.read_bytes()
    prefix = f"blob {len(raw_code)}\0".encode()
    if hashlib.sha1(prefix + raw_code, usedforsecurity=False).hexdigest() != PRIOR_BLOB:
        raise ValueError("prior_parser_pin")
    spec = importlib.util.spec_from_file_location("_verified_baseline_probe", path)
    if spec is None or spec.loader is None:
        raise ValueError("base_module_unavailable")
    old = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(old)
    sources = held.read_manifest(manifest)["sources"]
    prior = [r for source in sources for r in held.candidates(source, work / source["id"], old)]
    baseline_equal = hashlib.sha256(b"".join(held.canonical(r) for r in prior)).hexdigest() == PRIOR_LOG_SHA
    print("PFS_BASELINE", held.canonical(dict(baseline_equal=baseline_equal, isolated=True)).decode().strip())
    if not baseline_equal:
        raise ValueError("prior_predictions_changed")

    expected = set()
    observed = set()
    retained = []
    for source in sources:
        key = source["id"]
        path = work / key / "archive.zip"
        if path.stat().st_size > held.ARCHIVE_LIMIT:
            raise ValueError("archive_size")
        raw = path.read_bytes()
        _, root = old.archive_identity(raw, source["set_id"], source["version"], pins=held.REPLAY_PINS[key])
        info, passes = observe(root, old, key)
        print("PFS_PREREQUISITE", held.canonical(info).decode().strip())
        if passes:
            expected.add((key, info["section"], info["table"], info["table_child"],
                          info["anchor"], info["hr_row"]))
        pred = repaired.probe(raw, source["set_id"], source["version"], pins=held.REPLAY_PINS[key])
        for rec in pred["records"]:
            held.validate_record(rec, repaired.RECORD_KEYS)
            if rec["assessor"] == "BICR":
                observed.add((key, rec["section"], rec["table"], rec["table_child"],
                              rec["endpoint_row"], rec["row"]))
            else:
                before = {k: v for k, v in rec.items() if k != "assessor"}
                retained.append(held.canonical(dict(id=key, record=before, type="candidate")))
    baseline_candidates = [held.canonical(row) for row in prior if row["type"] == "candidate"]
    gates = dict(proved_paths=len(expected), uninterrupted_repaired_paths=len(observed),
                 prior_records_retained=sorted(retained) == sorted(baseline_candidates),
                 proved_paths_exact=bool(expected) and expected == observed)
    print("PFS_GATES", held.canonical(gates).decode().strip())
    if not gates["prior_records_retained"] or not gates["proved_paths_exact"]:
        raise ValueError("actual_pfs_path_not_proven")


if __name__ == "__main__":
    try:
        run(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3])
    except Exception:
        raise SystemExit("pfs_assessor_prerequisite_refused") from None
