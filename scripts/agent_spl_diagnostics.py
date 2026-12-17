"""Observe abstention gates without publishing source text or new predictions."""

from __future__ import annotations

import os
import re
import socket
import sys
from collections import Counter
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import agent_spl_heldout as held
from scripts import probe_spl_generic as frozen

NS = frozen.NS
PINS = {
    "X1": {
        "zip_sha256": "020d45aec6e15d38d00ba1f3ecb2cdb8eafb398baff86f6ee64f43150e46ffae",
        "xml_sha256": "203ed69f797ee24717646a67c28a6546db63f0a3aecbfffa758fe957388da51d",
        "document": "2085d741-19ba-4115-bbe9-0debac82c204"
    },
    "X2": {
        "zip_sha256": "635c67c4e5d2f858e44033b24bb5da354dffb24e6e116d17ee1e0dad8c0d50af",
        "xml_sha256": "f53fbb3eff2c6f17b3e4e0c5c15a0d7c023ab22e8f73326bb91531269a3d31c2",
        "document": "024fbfcd-06aa-44d2-ae90-1aa59f65425c"
    }
}
CAPTION_NUMBER = {"X1": 16, "X2": 17}
TRIES = 120
INTERMEDIATE = re.compile(
    r"(?:number of )?(?:events|deaths)(?:\s*\(%\))?|"
    r"median(?:, months)?|\(95%\s*ci\)|p[- ]value",
)


def children(el: frozen.Node, kind: str) -> list:
    return el.findall(NS + kind)


def numbered(root: frozen.Node, target: int) -> list:
    parents = {child: el for el in root.iter() for child in el}
    pattern = re.compile(rf"^table\s+{target}(?![a-z0-9])", re.I)
    matched = []
    for ordinal, node in enumerate(root.iter(NS + "table"), 1):
        owner = parents.get(node)
        if owner is None:
            continue
        position = list(owner).index(node)
        prev = owner[position - 1] if position else None
        captions = children(node, "caption")
        own = len(captions) == 1 and pattern.match(frozen.visible(captions[0]))
        previous = (prev is not None and prev.tag == NS + "paragraph"
                    and pattern.match(frozen.visible(prev)))
        if not own and not previous:
            continue
        section = parents.get(owner)
        direct = owner.tag == NS + "text" and section is not None and section.tag == NS + "section"
        nested = any(p.tag == NS + "table" for p in ancestors(node, parents))
        section_num = next((i for i, sec in enumerate(root.iter(NS + "section"), 1)
                            if sec is section), None)
        matched.append((node, dict(table=ordinal, table_child=position + 1, section=section_num,
                                   caption_path="caption" if own else "preceding_paragraph",
                                   direct=direct, nested=nested,
                                   frozen_select=bool(direct and (own or not captions)))))
    return matched


def ancestors(el: frozen.Node, parents: dict):
    while el in parents:
        el = parents[el]
        yield el


def layout_trace(table: frozen.Node) -> tuple[dict, list, list]:
    heads, bodies, direct = (children(table, elem) for elem in ("thead", "tbody", "tr"))
    explicit_headers = [r for block in heads for r in children(block, "tr")]
    rows = direct or [r for block in bodies for r in children(block, "tr")]
    headers = explicit_headers
    if not headers and rows and all(c.tag == NS + "th" for c in rows[0]):
        headers, rows = rows[:1], rows[1:]
    hgrid = [frozen._grid(row) for row in headers]
    rgrid = [frozen._grid(row) for row in rows]

    def width(grid: list | None) -> int:
        return frozen._geometry(grid) if grid else 0

    hw = [width(g) for g in hgrid]
    rw = [width(g) for g in rgrid]
    gate = "layout_ok"
    if len(heads) > 1 or len(bodies) > 1 or direct and (heads or bodies):
        gate = "layout_block_count"
    elif table.find(".//" + NS + "table") is not None:
        gate = "layout_nested_table"
    elif len(headers) != 1:
        gate = "layout_header_rows"
    elif not 0 < len(rows) <= frozen.MAX_ROWS:
        gate = "layout_body_rows"
    elif not hw[0]:
        gate = "layout_header_grid"
    elif 0 in rw:
        gate = "layout_body_grid"
    elif any(w != hw[0] for w in rw):
        gate = "layout_width"
    if (frozen._layout(table) is not None) != (gate == "layout_ok"):
        raise ValueError("diagnostic_layout_drift")
    info = dict(thead=len(heads), tbody=len(bodies), direct_rows=len(direct),
                header_rows=len(headers), native_header_rows=len(explicit_headers),
                body_rows=len(rows), header_widths=hw[:TRIES], row_width_hist=sorted(Counter(rw).items()),
                unsupported_rows=rw.count(0), gate=gate,
                header_spans=[[s for _, s, _ in g] if g else [] for g in hgrid[:TRIES]],
                header_exact_metric_count=sum(bool(frozen.METRIC.fullmatch(frozen._label(n)))
                                              for g in hgrid if g for _, _, n in g))
    return info, hgrid, rgrid


def qualifier(text: str) -> bool:
    return any(text.startswith(name + " (") and text.endswith(")")
               and text != name and text[len(name)+2:-1].strip() in ("per bicr", "by bicr", "bicr")
               for name in frozen.ENDPOINTS)


def audit_rows(hgrid: list, rgrid: list) -> dict:
    # Counterfactual measurements even if the frozen layout rejected the table.
    # Never emit raw HR/CI, titles, labels, or a candidate record.
    widths = {frozen._geometry(g) for g in hgrid if g}
    last = next(iter(widths)) if len(widths) == 1 else None
    endpoint_at = 0
    last_reset = None
    rows = []
    resets = []
    exact_endpoints = qualified_endpoints = 0
    for idx, grid in enumerate(rgrid[:TRIES], 1):
        if not grid:
            last_reset = (idx, "invalid_grid")
            resets.append(last_reset)
            endpoint_at = 0
            continue
        label = frozen._label(grid[0][2])
        endpoint, metric = frozen._heading_tokens(label)
        qualified = qualifier(label)
        if endpoint:
            exact_endpoints += 1
            endpoint_at = idx
            last_reset = None
        if qualified:
            qualified_endpoints += 1
        metricish = bool(re.search(r"\b(?:hr|hazard ratio)\b", label))
        if metricish or endpoint or qualified:
            vals = [(c, s, n) for c, s, n in grid[1:] if frozen.visible(n)]
            one_value = len(vals) == 1
            one_span = bool(one_value and last and grid[0][:2] == (1, 1)
                            and vals[0][0] == 2 and vals[0][0] + vals[0][1] - 1 == last)
            ci = bool(one_value and frozen._measure(frozen.visible(vals[0][2])))
            distance = idx - endpoint_at if endpoint_at else None
            rows.append(dict(row=idx, width=frozen._geometry(grid), exact_endpoint=bool(endpoint),
                             qualified_endpoint=qualified, hr_like=metricish,
                             exact_metric=bool(metric), distance=distance,
                             band_in_budget=distance is not None and distance <= 8,
                             prior_reset=last_reset, one_value=one_value,
                             span_cells=[s for _, s, _ in grid], one_span=one_span, ci=ci))
        if not endpoint and not metric and not INTERMEDIATE.fullmatch(label):
            if qualified:
                why = "qualified_endpoint"
            elif re.fullmatch(r"median(?:\s+[^,]+)?[,( ].*", label):
                why = "median_not_whitelisted"
            elif not label:
                why = "blank_label"
            else:
                why = "other_label"
            last_reset = (idx, why)
            resets.append(last_reset)
            endpoint_at = 0
    return dict(resets=resets, exact_endpoints=exact_endpoints, qualified_endpoints=qualified_endpoints, rows=rows,
                truncated=len(rgrid) > TRIES)


def analyze(root: frozen.Node, target: int) -> dict:
    located = numbered(root, target)
    if len(located) != 1:
        return dict(caption_number=target, caption_match_count=len(located), first="caption_identity")
    table, locator = located[0]
    layout, headers, rows = layout_trace(table)
    band = audit_rows(headers, rows)
    gate = layout["gate"]
    if not locator["frozen_select"]:
        gate = "caption_not_selected"
    elif gate == "layout_ok":
        metrics = [r for r in band["rows"] if r["hr_like"]]
        if metrics and not any(r["exact_metric"] for r in metrics):
            gate = "metric_label"
        elif metrics and not any(r["exact_metric"] and r["band_in_budget"] for r in metrics):
            gate = "row_band"
        elif metrics and not any(r["one_span"] and r["band_in_budget"] for r in metrics):
            gate = "row_span"
        else:
            gate = "value_or_column_path"
    return dict(caption_number=target, caption_match_count=1, first=gate,
                locator=locator, layout=layout, row_observations=band)


def run(manifest_path: Path, work: Path, host_net: str) -> None:
    if not (host_net.startswith("net:[") and os.readlink("/proc/self/ns/net") != host_net
            and {name for _, name in socket.if_nameindex()} == {"lo"}
            and not os.environ.get("GITHUB_TOKEN") and os.geteuid() != 0):
        raise ValueError("network_isolation_failed")
    for source in held.read_manifest(manifest_path)["sources"]:
        kind = source["id"]
        path = work / kind / "archive.zip"
        if path.stat().st_size > held.ARCHIVE_LIMIT:
            raise ValueError("archive_size")
        raw = path.read_bytes()
        _, root = frozen.archive_identity(raw, source["set_id"], source["version"], pins=PINS[kind])
        out = frozen.probe(raw, source["set_id"], source["version"], pins=PINS[kind])
        if out["records"]:
            raise ValueError("frozen_count_changed")
        data = analyze(root, CAPTION_NUMBER[kind])
        line = held.canonical(dict(id=kind, pinned=True, isolated=True, original_count=0, **data))
        if len(line) > 65_536:
            raise ValueError("diagnostic_output_limit")
        print("SPL_DIAG " + line.decode("ascii"), end="")


if __name__ == "__main__":
    try:
        run(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3])
    except Exception:
        raise SystemExit("diagnostic_refused") from None
