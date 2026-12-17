"""Isolated v46 structure probe. Only emit identifiers, geometry and validated scalars."""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import socket
import stat
import sys
import zipfile
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from uuid import UUID
from xml.etree import ElementTree as ET
from xml.parsers import expat

NS = "{urn:hl7-org:v3}"
SET = "6fa682c9-a312-4932-9831-f286908660ee"
MIB = 1024 * 1024
PINS = {
    "set_id": "6fa682c9-a312-4932-9831-f286908660ee",
    "version": 46,
    "document": "5b446dd5-87df-4566-9ab9-bd7d1e3feebe",
    "effective": "20261013",
    "xml_sha256": "810bcef355ea8edfedf55687ee2b2323ba46343f3121b2933528a91bab676fb9",
    "zip_sha256": "709248361ab65977a3bbbe8c3cf9f716a42f3dc4ee03c4e4f4e3deddf4b9273e"
}
Node = ET.Element


class Stop(ValueError):
    """Fixed diagnostic codes only; never quote source content."""


def require(condition: object, code: str) -> None:
    if not condition:
        raise Stop(code)


def xml_member(raw: bytes) -> bytes:
    require(len(raw) <= 32 * MIB and raw.startswith(b"PK\x03\x04"), "archive_size_or_type")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        entries = z.infolist()
        require(0 < len(entries) <= 512, "member_count")
        names = set()
        xml = []
        for f in entries:
            name = f.orig_filename.casefold()
            require(re.fullmatch(r"[a-z0-9][a-z0-9_.-]{0,199}", name)
                    and name not in names, "unsafe_or_duplicate_name")
            names.add(name)
            mode = stat.S_IFMT(f.external_attr >> 16)
            require(mode in (0, stat.S_IFREG) and not f.flag_bits & 1
                    and f.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED),
                    "unsupported_member")
            if name.endswith(".xml"):
                xml.append(f)
            else:
                require(name.endswith((".jpg", ".jpeg", ".gif", ".png")), "unknown_member")
        require(len(xml) == 1 and 0 < xml[0].file_size <= 8 * MIB, "xml_count_or_size")
        with z.open(xml[0]) as stream:  # CRC checked by ZipExtFile at EOF. Never extract.
            data = stream.read(8 * MIB + 1)
            require(len(data) == xml[0].file_size and not stream.read(1), "xml_size")
        return data


def parse(data: bytes) -> Node:
    require(0 < len(data) <= 8 * MIB, "xml_size")
    parser = expat.ParserCreate()
    depth = count = 0

    def reject(*args: object) -> None:
        raise Stop("forbidden_xml")

    def enter(tag: str, attrs: dict[str, str]) -> None:
        nonlocal depth, count
        depth += 1
        count += 1
        require(depth <= 96 and count <= 200_000 and len(attrs) <= 100, "xml_budget")

    def leave(tag: str) -> None:
        nonlocal depth
        depth -= 1

    parser.StartElementHandler = enter
    parser.EndElementHandler = leave
    parser.StartDoctypeDeclHandler = reject
    parser.EntityDeclHandler = reject
    parser.ExternalEntityRefHandler = reject
    parser.Parse(data, True)
    # Same immutable bytes. Neither parser resolves stylesheets, schemas or XInclude.
    return ET.fromstring(data)


def metadata(root: Node) -> dict:
    require(root.tag == NS + "document", "namespace")

    def field(name: str, attr: str) -> str:
        items = root.findall(NS + name)
        require(len(items) == 1, "header_cardinality")
        return items[0].get(attr, "")

    require(field("setId", "root").lower() == SET, "wrong_set")
    require(field("versionNumber", "value") == "46", "wrong_version")
    doc = field("id", "root").lower()
    require(str(UUID(doc)) == doc and UUID(doc).int > 0 and doc != SET, "document_id")
    date = field("effectiveTime", "value")
    require(re.fullmatch(r"[0-9]{8}", date), "date_format")
    datetime.strptime(date, "%Y%m%d")
    return dict(set_id=SET, version=46, document=doc, effective=date)


def visible(node: Node) -> str:
    pieces = [node.text or ""]
    for child in node:
        if child.tag not in (NS + "footnote", NS + "footnoteRef"):
            pieces.append(visible(child))
        pieces.append(child.tail or "")
    return " ".join(" ".join(pieces).split())


def tables(root: Node) -> dict:
    hits = defaultdict(list)
    for si, section in enumerate(root.iter(NS + "section"), 1):
        for text in section.findall(NS + "text"):
            for i, t in enumerate(text):
                if t.tag != NS + "table":
                    continue
                captions = t.findall(NS + "caption")
                if not captions and i and text[i-1].tag == NS + "paragraph":
                    captions = [text[i-1]]
                require(len(captions) <= 1, "ambiguous_title")
                if not captions:
                    continue
                title = visible(captions[0])
                match = re.match(r"(?i)^table\s+(33|34)\b", title)
                if match:
                    hits[int(match[1])].append((si, i + 1, title, t))
    require(len(hits[33]) == len(hits[34]) == 1, "table_identity")
    a, b = hits[33][0], hits[34][0]
    require(re.fullmatch(r"(?i)table\s+33\s*[:.]\s*efficacy results from impower133", a[2]),
            "target_caption")
    require(a[:2] < b[:2] and a[3] is not b[3], "neighbor_order")
    return {33: a, 34: b}


def links(root: Node, t: Node) -> list:
    ids = defaultdict(list)
    for e in root.iter():
        if "ID" in e.attrib:
            ids[e.get("ID")].append(e)
    local = set(t.iter(NS + "footnote"))
    out = []
    for pos, node in enumerate(t.iter(), 1):
        if node.tag not in (NS + "footnote", NS + "footnoteRef"):
            continue
        direct = node.tag == NS + "footnote"
        key = node.get("ID" if direct else "IDREF", "")
        require(re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]{0,79}", key), "missing_note_id")
        require(len(ids[key]) == 1 and ids[key][0] in local, "nonunique_or_foreign_target")
        out.append(dict(pos=pos, kind="inline" if direct else "ref", id=key))
    return out


def cells(row: Node) -> list:
    result = [e for e in row if e.tag in (NS + "td", NS + "th")]
    require(result and all(c.get("rowspan", "1") == "1" for c in result), "unsupported_row")
    return result


def hr_rows(t: Node) -> dict:
    headers = t.findall(NS + "thead/" + NS + "tr")
    body = t.findall(NS + "tbody/" + NS + "tr")
    require(len(headers) == 1 and body, "header_or_body")
    h = cells(headers[0])
    require(len(h) == 3 and all(c.get("colspan", "1") == "1" for c in h), "column_count")
    sizes = []
    for arm, node in zip(("tecentriq", "placebo"), h[1:], strict=True):
        label = visible(node).lower()
        match = re.fullmatch(arm + r" with carboplatin and etoposide \(?\s*n\s*=\s*"
                             r"([1-9][0-9]{0,4})\s*\)?", label)
        require(match, "arm_header")
        sizes.append(int(match[1]))
    endpoint = None
    results = {}
    seen = set()
    for pos, row in enumerate(body, 1):
        cs = cells(row)
        name = visible(cs[0]).lower()
        block = re.fullmatch(r"(os|pfs|overall survival|progression[- ]free survival)"
                             r"(?: \((?:os|pfs)\))?", name)
        if block:
            endpoint = "OS" if block[1].startswith("o") else "PFS"
            require(endpoint not in seen and len(cs) == 1 and cs[0].get("colspan") == "3",
                    "ambiguous_endpoint")
            seen.add(endpoint)
        elif "hazard ratio" in name or re.search(r"\bhr\b", name):
            require(re.fullmatch(r"(?:hazard ratio|hr)(?:\s*\(95%\s*ci\))?", name), "hr_label")
            require(endpoint and endpoint not in results and len(cs) == 2
                    and cs[0].get("colspan", "1") == "1" and cs[1].get("colspan") == "2",
                    "hr_span_or_owner")
            value = re.fullmatch(r"([0-9]{1,3}\.[0-9]{1,5})(?:\s*\([0-9., –-]+\))?",
                                 visible(cs[1]))
            require(value, "hr_scalar")
            results[endpoint] = dict(row=pos, cell=2, colspan=cs[1].get("colspan"),
                                     scalar=value[1])
        elif len(cs) == 1:
            endpoint = None
    require(set(results) == {"OS", "PFS"}, "endpoint_coverage")
    return dict(header_columns=[2, 3], arm_n=sizes, rows=results)


def probe(root: Node) -> dict:
    located = tables(root)
    t = located[33][3]
    require(not t.findall(".//" + NS + "table"), "nested_table")
    return dict(table33=located[33][:2], table34_excluded=located[34][:2],
                notes=links(root, t), **hr_rows(t))


def main(path: Path, host: str) -> None:
    require(host.startswith("net:[") and os.readlink("/proc/self/ns/net") != host
            and {n for _, n in socket.if_nameindex()} == {"lo"}, "network_isolation")
    require(path.stat().st_size <= 32 * MIB, "archive_size")
    raw = path.read_bytes()
    data = xml_member(raw)
    root = parse(data)
    identity = dict(**metadata(root), xml_sha256=hashlib.sha256(data).hexdigest(),
                    zip_sha256=hashlib.sha256(raw).hexdigest())
    print(json.dumps(dict(identity=identity, isolated=True, pinned=PINS is not None)))
    if PINS is not None:
        require(PINS == identity, "pin_mismatch")
    target = tables(root)[33][3]
    for i, el in enumerate(target.iter(), 1):
        if el.tag in (NS + "footnote", NS + "footnoteRef"):
            vals = {k: v if re.fullmatch(r"[a-zA-Z0-9._:#-]{1,120}", v) else "invalid"
                    for k, v in el.attrib.items() if k.lower() in ("id", "idref")}
            print("note_id", i, el.tag == NS + "footnote", len(el.attrib), vals)
    for part in ("thead", "tbody", "tfoot"):
        for i, row in enumerate(target.findall(NS + part + "/" + NS + "tr"), 1):
            flags = []
            for c in row:
                v = visible(c).lower()
                keys = ("tecentriq", "placebo", "with", "carboplatin", "and", "etoposide",
                        "overall survival", "os", "progression", "pfs", "hazard", "ratio",
                        "hr", "95", "ci", "median", "n", "events", "recist", "investigator")
                flags.append([c.get("colspan", "-"), c.get("rowspan", "-"),
                              [j for j, k in enumerate(keys) if re.search(r"\b"+k+r"\b", v)],
                              re.findall(r"\b[0-9]+(?:\.[0-9]+)?\b", v)[:6]])
            print("geometry", part, i, flags)
    try:
        print("candidate_rows", hr_rows(target))
    except Stop as exc:
        print("row_stop", str(exc))
    print(json.dumps(probe(root), sort_keys=True))


if __name__ == "__main__":
    try:
        main(Path(sys.argv[1]), sys.argv[2])
    except Stop as exc:
        raise SystemExit(str(exc)) from None
    except Exception as exc:
        raise SystemExit(type(exc).__name__) from None
