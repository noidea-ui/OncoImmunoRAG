"""Source-neutral structural extraction from one caller-pinned SPL archive (offline only)."""

from __future__ import annotations

import hashlib
import re
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from scripts.probe_spl_structure import NS, Node, parse, require, visible, xml_member

MAX_TABLES = 400
MAX_ROWS = 1_000
MAX_COLS = 32
LABEL_LIMIT = 240
NUM = r"(?:[0-9]{1,8}(?:\.[0-9]{1,12})?|\.[0-9]{1,12})"
PLAIN = re.compile(rf"^({NUM})$")
PAIR = rf"({NUM})\s*(?:,|[–−-]|\bto\b)\s*({NUM})"
WITH_CI = re.compile(rf"^\s*({NUM})\s*(?:\(\s*|\[\s*){PAIR}\s*([)\]])$")
ENDPOINTS = {
    "overall survival": "OS",
    "progression-free survival": "PFS",
    "disease-free survival": "DFS",
    "event-free survival": "EFS",
    "recurrence-free survival": "RFS",
    "invasive disease-free survival": "IDFS",
    "relapse-free survival": "RFS",
    "time to progression": "TTP",
}
ENDPOINTS.update({abbreviation.lower(): abbreviation for abbreviation in ENDPOINTS.copy().values()})
METRIC = re.compile(
    r"^(?:hazard ratio|hr)(?:\s*[([]?\s*([1-9][0-9](?:\.[0-9]+)?)\s*%"
    r"\s*(?:ci|confidence interval)\s*[)\]]?)?$"
)


def _uuid(value: str) -> str:
    try:
        canonical = str(UUID(value)).lower()
    except (ValueError, TypeError, AttributeError):
        canonical = ""
    require(canonical and canonical == value.lower() and UUID(canonical).int, "invalid_uuid")
    return canonical


def _hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def archive_identity(raw: bytes, expected_set: str, expected_version: int, *,
                     pins: dict[str, str] | None = None) -> tuple[dict, Node]:
    """Check exact expected set/version and optional strong pins; never download."""
    require(type(expected_version) is int and 0 < expected_version <= 1_000_000, "version_input")
    expected_set = _uuid(expected_set)
    pins = {} if pins is None else pins
    require(set(pins) <= {"zip_sha256", "xml_sha256", "document", "effective"}, "pin_keys")
    require(all(isinstance(value, str) for value in pins.values()), "pin_types")
    identity = {"zip_sha256": _hash(raw)}
    require(pins.get("zip_sha256", identity["zip_sha256"]) == identity["zip_sha256"], "zip_pin")
    data = xml_member(raw)
    identity["xml_sha256"] = _hash(data)
    require(pins.get("xml_sha256", identity["xml_sha256"]) == identity["xml_sha256"], "xml_pin")
    root = parse(data)
    require(root.tag == NS + "document", "document_namespace")

    def field(name: str, attr: str) -> str:
        elements = root.findall(NS + name)
        require(len(elements) == 1, "header_cardinality")
        return elements[0].get(attr, "")

    set_id = _uuid(field("setId", "root"))
    require(set_id == expected_set and field("versionNumber", "value") == str(expected_version),
            "wrong_set_or_version")
    document = _uuid(field("id", "root"))
    require(document != set_id, "document_is_set")
    effective = field("effectiveTime", "value")
    require(re.fullmatch(r"[0-9]{8}", effective), "effective_time")
    datetime.strptime(effective, "%Y%m%d")
    identity.update(set_id=set_id, version=expected_version, document=document, effective=effective)
    require(all(identity.get(key) == value for key, value in pins.items()), "source_pin")
    return identity, root


def _label(el: Node) -> str:
    return visible(el).casefold().translate(str.maketrans({"‐": "-", "‑": "-", "–": "-"}))


def _endpoint(text: str) -> str | None:
    if text in ENDPOINTS:
        return ENDPOINTS[text]
    match = re.fullmatch(r"(.+) \(([a-z]+)\)", text)
    if match and ENDPOINTS.get(match[1]) == match[2].upper():
        return match[2].upper()
    return None


def _number(text: str) -> str | None:
    if PLAIN.fullmatch(text) and Decimal(text) > 0:
        return text
    return None


def _measure(text: str) -> tuple[str, str, str] | None:
    match = WITH_CI.fullmatch(text)
    if not match or text.count("(") != (match[4] == ")") or text.count("[") != (match[4] == "]"):
        return None
    triple = tuple(match.group(i) for i in (1, 2, 3))
    h, lo, hi = map(Decimal, triple)
    if 0 < lo <= h <= hi and lo < hi:
        return triple
    return None


def _grid(row: Node) -> list[tuple[int, int, Node]] | None:
    col = 1
    result = []
    for cell in row:
        value = cell.get("colspan", "1")
        if (cell.tag not in (NS + "td", NS + "th") or cell.get("rowspan", "1") != "1"
                or not re.fullmatch(r"[1-9][0-9]?", value)):
            return None
        span = int(value)
        if col + span - 1 > MAX_COLS:
            return None
        result.append((col, span, cell))
        col += span
    return result or None


def _geometry(grid: list[tuple[int, int, Node]]) -> int:
    return grid[-1][0] + grid[-1][1] - 1


def _heading_tokens(text: str) -> tuple[str | None, re.Match[str] | None]:
    endpoint = _endpoint(text)
    if endpoint:
        return endpoint, None
    for pattern in (r"^(.+?)\s*[:;,]\s*(.+)$", r"^(.+?)\s+((?:hazard ratio|hr)\b.*)$"):
        split = re.fullmatch(pattern, text)
        if split and _endpoint(split[1]) and (measure := METRIC.fullmatch(split[2])):
            return _endpoint(split[1]), measure
    return None, METRIC.fullmatch(text)


def _header_evidence(grid: list[tuple[int, int, Node]], col: int, span: int) -> tuple[list, dict | None]:
    covered = []
    contrast = None
    for start, width, node in grid:
        if start >= col + span or start + width <= col:
            continue
        label = _label(node)
        if not label or len(label) > LABEL_LIMIT:
            continue
        covered.append(dict(column=start, colspan=width, sha256=_hash(label.encode())))
        if start != col or width != span:
            continue
        order = re.fullmatch(
            r"([a-z0-9][a-z0-9 +./_-]{0,79}?)\s+vs\.?\s+([a-z0-9][a-z0-9 +./_-]{0,79})", label,
        )
        if order and order[1] != order[2]:
            contrast = dict(left_sha256=_hash(order[1].strip().encode()),
                            right_sha256=_hash(order[2].strip().encode()))
    return covered, contrast


def _registry(caption: str) -> str | None:
    mentions = re.findall(r"(?<![A-Za-z0-9])NCT[0-9]{8}(?![A-Za-z0-9])", caption.upper())
    return mentions[0] if len(mentions) == 1 and len(caption) <= 500 else None


def _leaf_header(upper: list, lower: list) -> list | None:
    """Two rows only: a grouped upper cell and two distinct leaf arm columns."""
    top, leaves = _grid(upper[0]), _grid(lower[0])
    if not (top and leaves and [s for _, s, _ in top] == [1, 2]
            and [s for _, s, _ in leaves] == [1, 1, 1]):
        return None
    group = _label(top[1][2])
    a, b = (_label(cell) for _, _, cell in leaves[1:])
    if (not all(0 < len(label) <= LABEL_LIMIT for label in (group, a, b)) or a == b
            or any(METRIC.fullmatch(label) or _endpoint(label) for label in (a, b))
            or re.search(r"\b(?:vs|versus|compared with|compared to)\b", group)
            or any(re.search(r"(?<!\w)" + re.escape(label) + r"(?!\w)", group)
                   for label in (a, b))):
        return None
    upper_lead, lower_lead = _label(top[0][2]), _label(leaves[0][2])
    if upper_lead and lower_lead and upper_lead != lower_lead:
        return None
    return leaves


def _layout(table: Node) -> tuple[list, list] | None:
    heads = table.findall(NS + "thead")
    bodies = table.findall(NS + "tbody")
    direct = table.findall(NS + "tr")
    if len(heads) > 1 or len(bodies) > 1 or direct and (heads or bodies):
        return None
    if table.find(".//" + NS + "table") is not None:
        return None
    rows = direct if direct else bodies[0].findall(NS + "tr") if bodies else []
    header = heads[0].findall(NS + "tr") if heads else []
    if not header and rows and all(c.tag == NS + "th" for c in rows[0]):
        header, rows = rows[:1], rows[1:]
    if not (0 < len(rows) <= MAX_ROWS):
        return None
    if len(header) == 1:
        h = _grid(header[0])
    elif len(header) == 2 and heads and len(bodies) == 1:
        h = _leaf_header(header[:1], header[1:])
    else:
        return None
    grids = [_grid(row) for row in rows]
    if h is None or any(g is None or _geometry(g) != _geometry(h) for g in grids):
        return None
    return h, grids


TIME_UNIT = r"(?:days|weeks|months|years)"
CONFIDENCE = r"\([1-9][0-9](?:\.[0-9]+)?\s*%\s*(?:ci|confidence interval)\)"
UNIT_PART = rf"(?:,\s*{TIME_UNIT}|\s+(?:in\s+)?{TIME_UNIT}|\s*\({TIME_UNIT}\))"
MEDIAN_WITHOUT_OWNER = re.compile(
    rf"^median(?:{UNIT_PART}\s*{CONFIDENCE}|\s*{CONFIDENCE}{UNIT_PART})$"
)
MEDIAN_DETAIL = re.compile(
    rf"^median(?:\s+(?P<owner>[^,()]+?))?"
    rf"(?:{UNIT_PART}\s*{CONFIDENCE}|\s*{CONFIDENCE}{UNIT_PART})$"
)


def _preserves_median(label: str, live_endpoint: str | None) -> bool:
    """A measure row may retain an existing band; it can never open a band."""
    if live_endpoint is None:
        return False
    if MEDIAN_WITHOUT_OWNER.fullmatch(label):
        return True
    m = MEDIAN_DETAIL.fullmatch(label)
    return bool(m and m["owner"] and _endpoint(m["owner"].strip()) == live_endpoint)


def _qualified_pfs_heading(row: list, width: int) -> bool:
    if _label(row[0][2]) != "progression-free survival per bicr" or width != 3:
        return False
    if len(row) == 1 and row[0][:2] == (1, 3):
        return True
    if [span for _, span, _ in row] != [1, 1, 1]:
        return False
    tails = [_label(el) for _, _, el in row[1:]]
    return not any(tails) or all(re.fullmatch(r"n\s*=\s*[1-9][0-9]{0,4}", t) for t in tails)


EVENT_SUMMARY = re.compile(r"(?:0|[1-9][0-9]{0,7})\s*\(\s*(?:100|[1-9]?[0-9])\s*%?\s*\)")


def _pfs_event_summary(row: list, heads: list) -> bool:
    if ([s for _, s, _ in row] != [1, 1, 1]
            or [s for _, s, _ in heads] != [1, 1, 1]
            or _label(row[0][2]) != "disease progression or death (%)"):
        return False
    a, b = (_label(node) for _, _, node in heads[1:])
    return bool(a and b and a != b and all(
        EVENT_SUMMARY.fullmatch(_label(node)) for _, _, node in row[1:]
    ))


def _extract(table: Node, locator: dict, caption: str) -> list[dict]:
    layout = _layout(table)
    if layout is None:
        return []
    heads, rows = layout
    last = _geometry(heads)
    measures = []
    for col, span, el in heads:
        m = METRIC.fullmatch(_label(el))
        if col != 1 and m:
            measures.append((col, span, m[1]))
    # Explicit one-column bound headers only, and never silently select duplicates.
    bounds = []
    for patterns in ({"ci lower", "lower ci", "lower confidence limit"},
                     {"ci upper", "upper ci", "upper confidence limit"}):
        loc = [c for c, s, h in heads if c > 1 and s == 1 and _label(h) in patterns]
        bounds.append(loc[0] if len(loc) == 1 else None)
    found: list[dict] = []
    band = None
    label_row = None
    assessor = None
    for idx, row in enumerate(rows, 1):
        if _qualified_pfs_heading(row, last):
            band, label_row, assessor = "PFS", idx, "BICR"
            continue
        if (band == "PFS" and assessor == "BICR" and label_row == idx - 1
                and _pfs_event_summary(row, heads)):
            continue  # Descriptive only; cannot open, refresh, or switch a band.
        label = _label(row[0][2])
        endpoint, metric = _heading_tokens(label)
        if endpoint:
            band, label_row, assessor = endpoint, idx, None
        if metric and idx - (label_row or -100) <= 8:
            # A row-labelled HR: one nonblank value cell covering *all* remaining columns.
            value_cells = [(j, c, s, el) for j, (c, s, el) in enumerate(row[1:], 2)
                           if visible(el)]
            if len(value_cells) == 1 and row[0][:2] == (1, 1):
                j, c, s, el = value_cells[0]
                if c == 2 and c + s - 1 == last and (value := _measure(visible(el))):
                    found.append(_record(heads, locator, caption, band, label_row, idx, j, c, s,
                                         value, metric[1], None, assessor))
        elif endpoint and len(measures) == 1 and row[0][:2] == (1, 1):
            col, span, level = measures[0]
            entry = next(((j, el) for j, (c, s, el) in enumerate(row, 1)
                          if c == col and s == span), None)
            if not entry:
                continue
            j, el = entry
            value = _measure(visible(el))
            locations = None
            if not value and span == 1 and all(bounds):
                separate = {c: (i, visible(n)) for i, (c, s, n) in enumerate(row, 1) if s == 1}
                if _number(visible(el)) and all(b in separate for b in bounds):
                    lo, hi = [separate[b][1] for b in bounds]
                    if _number(lo) and _number(hi):
                        value = _measure(f"{visible(el)} ({lo}, {hi})")
                        locations = [{"column": b, "cell": separate[b][0]} for b in bounds]
            if value:
                found.append(_record(heads, locator, caption, endpoint, idx, idx, j, col, span,
                                     value, level, locations))
        elif (not endpoint and not metric and not _preserves_median(label, band)
              and not re.fullmatch(
                  r"(?:number of )?(?:events|deaths)(?:\s*\(%\))?|"
                  r"median(?:, months)?|\(95%\s*ci\)|p[- ]value", label,
              )):
            band, label_row, assessor = None, None, None
    return found


def _record(heads: list, locator: dict, caption: str, endpoint: str, endpoint_row: int, row: int,
            cell: int, column: int, span: int, value: tuple[str, str, str], level: str | None,
            bound_positions: list | None, assessor: str | None = None) -> dict:
    headers, contrast = _header_evidence(heads, column, span)
    return dict(
        **locator, endpoint=endpoint, assessor=assessor, endpoint_row=endpoint_row, row=row, cell=cell,
        column=column, colspan=span, hr=value[0], ci_lower=value[1], ci_upper=value[2],
        ci_level=level if level and 0 < Decimal(level) < 100 else None,
        bounds=bound_positions, header_evidence=headers, contrast_order=contrast,
        registry=_registry(caption), population=None, hr_direction=None,
    )


def probe(raw: bytes, expected_set: str, expected_version: int, *,
          pins: dict[str, str] | None = None) -> dict:
    """Return identity and zero or more structural candidates; absence is abstention."""
    identity, root = archive_identity(raw, expected_set, expected_version, pins=pins)
    doc_tables = list(root.iter(NS + "table"))
    require(len(doc_tables) <= MAX_TABLES, "table_budget")
    ordinals = {node: i for i, node in enumerate(doc_tables, 1)}
    records = []
    for section, sec in enumerate(root.iter(NS + "section"), 1):
        for block, txt in enumerate(sec.findall(NS + "text"), 1):
            for pos, table in enumerate(txt, 1):
                if table.tag != NS + "table":
                    continue
                captions = table.findall(NS + "caption")
                if not captions and pos > 1 and txt[pos - 2].tag == NS + "paragraph":
                    paragraph = visible(txt[pos - 2])
                    if re.match(r"(?i)^table\s+[a-z]?[0-9]+[a-z]?(?:\b|[.:])", paragraph):
                        captions = [txt[pos - 2]]
                if len(captions) == 1 and (caption := visible(captions[0])):
                    locator = dict(table=ordinals[table], section=section, text=block,
                                   table_child=pos, caption_sha256=_hash(caption.encode()))
                    records.extend(_extract(table, locator, caption))
    return dict(identity=identity, records=records)


IDENTITY_KEYS = {"set_id", "version", "document", "effective", "xml_sha256", "zip_sha256"}
RECORD_KEYS = {
    "table", "section", "text", "table_child", "caption_sha256", "endpoint", "endpoint_row",
    "assessor",
    "row", "cell", "column", "colspan", "hr", "ci_lower", "ci_upper", "ci_level", "bounds",
    "header_evidence", "contrast_order", "registry", "population", "hr_direction",
}


def match_gold(result: dict, identity: dict, expected_record: dict) -> str:
    """Use complete independent gold; distinguish structural acceptance and explicit versus."""
    if not (set(identity) == IDENTITY_KEYS and set(expected_record) == RECORD_KEYS):
        return "gold_incomplete"
    if result["identity"] != identity:
        return "reject_identity"
    matches = [record for record in result["records"] if record == expected_record]
    if len(matches) != 1:
        return "reject_record"
    if not matches[0]["header_evidence"]:
        return "abstain_header"
    return "match_explicit_contrast" if matches[0]["contrast_order"] else "match_structure_only"
