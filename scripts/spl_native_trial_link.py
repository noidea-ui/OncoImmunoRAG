"""Conservative, source-native registry-to-table sidecar; not a clinical classifier."""

from __future__ import annotations

import hashlib
import re

from scripts import probe_spl_generic as archive

NS = archive.NS
MAX_PARAGRAPHS = 8
MAX_TEXT = 24_000
MAX_TABLES = 400
LOCATOR = ("table", "section", "text", "table_child", "caption_sha256")
NUMBERED = re.compile(r"^table\s+([1-9][0-9]{0,3})(?![\w-])", re.I)
CAPTION = re.compile(
    r"^table\s+([1-9][0-9]{0,3})\s*:?\s+efficacy results\s+"
    r"(?:[-‐‑–—]\s+|(?:from|in)\s+)([a-z][a-z0-9]*(?:-[a-z0-9]+)*)"
    r"(?:\s*\((?:investigator assessment|bicr-assessed|"
    r"[a-z]{2,8}-positive status,\s+investigator assessment)\))?$", re.I,
)
# Explicit native caption alternatives. This changes neither the legacy grammar
# nor the local trial/reference checks.
SAFE_TRIAL_TOKEN = r"([a-z][a-z0-9-]{1,39})"
CAPTION_NATIVE_EFFICACY = re.compile(
    r"^table\s+([1-9][0-9]{0,3})[.:]\s+(?:summary of\s+)?efficacy results\s+"
    r"(?:in|from)\s+" + SAFE_TRIAL_TOKEN
    + r"(?:\s+\(intent-to-treat (?:population|analysis)\))?$", re.I | re.ASCII,
)
CAPTION_NATIVE_RADIOGRAPHIC = re.compile(
    r"^table\s+([1-9][0-9]{0,3})[.:]\s+radiographic progression-free survival "
    r"of patients in\s+" + SAFE_TRIAL_TOKEN + r"$", re.I | re.ASCII,
)


def _caption_match(text: str) -> re.Match | None:
    return (CAPTION.fullmatch(text) or CAPTION_NATIVE_EFFICACY.fullmatch(text)
            or CAPTION_NATIVE_RADIOGRAPHIC.fullmatch(text))


REGISTRY = re.compile(r"(?<![a-z0-9])NCT[0-9]{8}(?![a-z0-9])", re.I)
TABLE_REF = re.compile(r"(?<![\w-])table\s+([0-9][a-z0-9-]*)(?![\w-])", re.I)
INTRO = re.compile(
    r"\b(?:efficacy\b.{0,80}\bevaluated in|"
    r"(?:conducted|studied) in|(?:a|the|another)\s+(?:study|trial)\s+(?:called|named))\b",
    re.I,
)
NAMED_CONTEXT = re.compile(
    r"\b(?:study|trial)\s+([A-Z][A-Z0-9-]{2,39})\b|"
    r"\b([A-Z][A-Z0-9-]{2,39})\s+(?:demonstrated|showed|reported|study|trial)\b",
)


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _allowed_text(node: archive.Node) -> bool:
    # Only native text. Links are not followed. A foreign link or embedded media
    # prevents the paragraph from serving as a native citation.
    for e in node.iter():
        if e.tag == NS + "linkHtml" and not e.get("href", "").startswith("#"):
            return False
        if e.tag in (NS + "table", NS + "renderMultiMedia"):
            return False
    return True


def _citation(paragraphs: list[tuple[int, str]], name: str, number: str) -> dict:
    name_anchor = re.compile(
        r"(?<![a-z0-9-])" + re.escape(name) + r"\s*\(\s*(NCT[0-9]{8})\s*\)", re.I,
    )
    anchors = [(i, j, m.group(1).upper()) for j, (i, p) in enumerate(paragraphs)
               for m in name_anchor.finditer(p)]
    distinct_registries = {m.group().upper() for _, p in paragraphs for m in REGISTRY.finditer(p)}
    occurrences = sum(len(REGISTRY.findall(p)) for _, p in paragraphs)
    if not anchors:
        return dict(status="abstain", reason="no_paired_native_registry_anchor")
    if len(anchors) != 1 or len(distinct_registries) != 1 or occurrences != 1:
        return dict(status="abstain", reason="competing_or_duplicate_registry_anchor")
    anchor_pos, anchor_index, registry = anchors[0]
    refs = []
    for i, p in paragraphs[anchor_index:]:
        explicit = [hit[1] or hit[2] for hit in NAMED_CONTEXT.finditer(p)]
        if (i != anchor_pos and INTRO.search(p)) or any(x.casefold() != name.casefold() for x in explicit):
            return dict(status="abstain", reason="intervening_study_introduction")
        refs.extend((i, hit[1]) for hit in TABLE_REF.finditer(p))
    if not refs:
        return dict(status="abstain", reason="no_standalone_native_table_reference")
    if len(refs) != 1 or refs[0][1] != number:
        return dict(status="abstain", reason="competing_wrong_or_duplicate_table_reference")
    return dict(status="linked", native_registry=registry, anchor_child=anchor_pos,
                reference_child=refs[0][0])


def _bind(root: archive.Node, identity: dict) -> dict:
    all_tables = list(root.iter(NS + "table"))
    archive.require(len(all_tables) <= MAX_TABLES, "table_budget")
    ordinals = {t: i for i, t in enumerate(all_tables, 1)}
    counts: dict[str, int] = {}
    for t in all_tables:
        for c in t.findall(NS + "caption"):
            if (m := NUMBERED.match(archive.visible(c))):
                counts[m[1]] = counts.get(m[1], 0) + 1
    outcomes = []
    for snum, sec in enumerate(root.iter(NS + "section"), 1):
        for tnum, block in enumerate(sec.findall(NS + "text"), 1):
            children = list(block)
            for idx, table in enumerate(children, 1):
                if table.tag != NS + "table":
                    continue
                captions = table.findall(NS + "caption")
                if len(captions) != 1:
                    continue
                cap = archive.visible(captions[0])
                number = NUMBERED.match(cap)
                if not number:
                    continue
                number = number[1]
                loc = dict(table=ordinals[table], section=snum, text=tnum, table_child=idx,
                           caption_sha256=_digest(cap), printed_table=int(number))
                if counts[number] != 1:
                    outcomes.append(dict(loc, status="abstain", reason="duplicate_native_table_number"))
                    continue
                caption = _caption_match(cap)
                if not caption or not _allowed_text(captions[0]):
                    outcomes.append(dict(loc, status="abstain", reason="unapproved_caption_grammar"))
                    continue
                scoped = []
                count = 0
                for pidx in range(idx-2, max(-1, idx-2-MAX_PARAGRAPHS), -1):
                    par = children[pidx]
                    if par.tag != NS + "paragraph" or not _allowed_text(par):
                        break
                    heading = archive.visible(par)
                    count += len(heading)
                    if count > MAX_TEXT:
                        scoped = []
                        break
                    scoped.append((pidx+1, heading))
                outcome = _citation(list(reversed(scoped)), caption[2], number)
                outcomes.append(dict(loc, **outcome))
    return dict(identity=identity, tables=outcomes)


def bind(raw: bytes, expected_set: str, expected_version: int, *, pins: dict | None = None) -> dict:
    """Validate native bytes and derive provenance without using parser prediction records."""
    identity, root = archive.archive_identity(raw, expected_set, expected_version, pins=pins)
    return _bind(root, identity)


def attach(parser_result: dict, sidecar: dict) -> list[dict]:
    """Produce separate link attestations; never mutate or populate frozen predictions."""
    if parser_result["identity"] != sidecar["identity"]:
        return []
    attachments = []
    for record in parser_result["records"]:
        matches = [row for row in sidecar["tables"] if row["status"] == "linked"
                   and all(record.get(k) == row[k] for k in LOCATOR)]
        if len(matches) != 1:
            continue
        m = matches[0]
        span = {k: record[k] for k in ("row", "cell", "column", "colspan")}
        attachments.append(dict(identity=sidecar["identity"],
                                locator={k: m[k] for k in LOCATOR}, **span,
                                native_registry=m["native_registry"], anchor_child=m["anchor_child"],
                                reference_child=m["reference_child"]))
    return attachments
