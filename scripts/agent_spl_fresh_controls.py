"""Post-reveal structural controls. Never print source prose, records, or references."""

from __future__ import annotations

import hashlib
import json
import os
import re
import socket
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import agent_spl_fresh_heldout as stage_a
from scripts import agent_spl_heldout as transport
from scripts import probe_spl_generic as frozen

PREFIX = "SPL_FRESH_CONTROLS"
STAGE_A_SHA256 = "a4c0376116d392b8c71743037f81417246d68e6bd5933903ceeb494e000c902d"
GOLD_COMMITMENT = "984b55720435373c91d13ab18c5c21efb26e2f6de3760c5ee488c4d3a82169d0"
ACCEPT = {"match_structure_only", "match_explicit_contrast"}
NS = frozen.NS


def require(ok: object, code: str) -> None:
    if not ok:
        raise ValueError(code)


def fingerprint(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def scope_conditions(host: str) -> bool:
    return (host.startswith("net:[") and os.readlink("/proc/self/ns/net") != host
            and {name for _, name in socket.if_nameindex()} == {"lo"}
            and not os.environ.get("GITHUB_TOKEN") and os.geteuid() != 0)


def load_bound_transcript(path: Path) -> tuple[dict, list[dict]]:
    require(path.stat().st_size <= 16_384, "fixture_budget")
    fixture = json.loads(path.read_bytes())
    require(fixture["stage_a_run"] == 50040883009
            and fixture["frozen_extractor"] == stage_a.FROZEN
            and fixture["stage_a_frozen_jsonl_sha256"] == STAGE_A_SHA256
            and fixture["original_gold_commitment"] == GOLD_COMMITMENT, "prior_fingerprint")
    raw = fixture["observed_a_payload"]
    require(len(raw) == 4 and all(isinstance(s, str) and "\n" not in s for s in raw), "transcript_shape")
    payload = ("\n".join(raw) + "\n").encode("ascii")
    require(hashlib.sha256(payload).hexdigest() == STAGE_A_SHA256, "transcript_digest")
    rows = [json.loads(line) for line in raw]
    require(b"".join(transport.canonical(row) for row in rows) == payload, "transcript_canonical")
    require([(row["id"], row["type"]) for row in rows]
            == [("Y1", "source"), ("Y2", "source"), ("Y2", "candidate"), ("Y2", "candidate")],
            "transcript_sources")
    require(rows[1]["status"] == "ok" and rows[1]["count"] == 2, "transcript_candidates")
    return fixture["reference"], rows


def named_table(caption: str, number: int) -> bool:
    return re.match(rf"(?i)^table\s+{number}(?![a-z0-9])", caption) is not None


def witness_cells(row: object, spans: tuple[int, ...]) -> list:
    cells = list(row)
    require(len(cells) == len(spans), "cell_arity")
    for node, span in zip(cells, spans, strict=True):
        require(node.tag in (NS + "td", NS + "th")
                and node.get("rowspan", "1") == "1"
                and node.get("colspan", "1") == str(span), "cell_geometry")
    return cells


def witness_layout(table: object) -> tuple[list, list]:
    sections = table.findall(NS + "thead")
    bodies = table.findall(NS + "tbody")
    direct = table.findall(NS + "tr")
    require(len(sections) <= 1 and len(bodies) <= 1
            and not (direct and (sections or bodies))
            and table.find(".//" + NS + "table") is None, "table_partitions")
    header = sections[0].findall(NS + "tr") if sections else []
    body = direct or (bodies[0].findall(NS + "tr") if bodies else [])
    if not header and body and len(body[0]) and all(c.tag == NS + "th" for c in body[0]):
        header, body = body[:1], body[1:]
    require(len(header) == 1, "single_header")
    return witness_cells(header[0], (1, 1, 1)), body


def verify_reference(root: object, wanted: dict) -> list[dict]:
    # The target facts and text hashes were independently derived from the public
    # display. Recheck them at exact positions on the actual archived XML before
    # using them. No frozen output or matcher helper establishes the reference.
    locator = wanted["locator"]
    require(wanted["kind"] == "independent_public_scalar_and_hash_reference"
            and wanted["source"] == "Y2" and len(wanted["cells"]) == 2, "reference_shape")
    tables = list(root.iter(NS + "table"))
    targets = [(index, table, captions[0])
               for index, table in enumerate(tables, 1)
               if len(captions := table.findall(NS + "caption")) == 1
               and named_table(frozen.visible(captions[0]), wanted["display_table"])]
    require(len(targets) == 1, "unique_printed_table")
    table_index, table, caption_el = targets[0]
    require(table_index == locator["table"], "table_ordinal")
    sections = list(root.iter(NS + "section"))
    section = sections[locator["section"] - 1]
    text = section.findall(NS + "text")[locator["text"] - 1]
    require(text[locator["table_child"] - 1] is table, "section_text_child")
    require(fingerprint(frozen.visible(caption_el)) == wanted["caption_sha256"], "caption_fingerprint")

    header, body = witness_layout(table)
    labels = [frozen.visible(cell).casefold()
              .translate(str.maketrans({"‐": "-", "‑": "-", "–": "-"})) for cell in header[1:]]
    require(all(labels) and len(set(labels)) == 2, "distinct_headers")
    headers = [{"column": col, "colspan": 1, "sha256": fingerprint(label)}
               for col, label in enumerate(labels, 2)]
    require(headers == wanted["header_evidence"], "header_fingerprint")
    endpoint_labels = {
        "PFS": r"(?:progression[- ]free survival(?:\s*\(pfs\))?|pfs)",
        "OS": r"(?:overall survival(?:\s*\(os\))?|os)",
    }
    facts = []
    for fact in wanted["cells"]:
        require((fact["cell"], fact["column"], fact["colspan"]) == (2, 2, 2)
                and 1 <= fact["endpoint_row"] < fact["row"] <= len(body), "fact_geometry")
        owner = body[fact["endpoint_row"] - 1]
        require(len(owner) and re.fullmatch(endpoint_labels[fact["endpoint"]],
                                            frozen.visible(owner[0]).casefold()), "endpoint_owner")
        stub, value = witness_cells(body[fact["row"] - 1], (1, 2))
        label = frozen.visible(stub).casefold()
        require(re.fullmatch(r"(?:hazard ratio|hr)\s*\(\s*95\s*%\s*(?:ci|confidence interval)\s*\)",
                             label), "metric_stub")
        number = r"([0-9]+(?:\.[0-9]+)?)"
        cell = re.fullmatch(rf"{number}\s*\(\s*{number}\s*,\s*{number}\s*\)", frozen.visible(value))
        require(cell and cell.groups() == (fact["hr"], fact["ci_lower"], fact["ci_upper"]),
                "independent_scalar_disagrees")
        # This is a structural contract only. External contextual trial and
        # assessment labels must not be imputed into the parser's null fields.
        facts.append(dict(**locator, **fact, caption_sha256=wanted["caption_sha256"],
                          header_evidence=headers, assessor=None, bounds=None, contrast_order=None,
                          registry=None, population=None, hr_direction=None))
    return facts


def evaluate(identity: dict, records: list[dict], expected: list[dict]) -> dict:
    require(len(records) == len(expected) == 2, "real_two_sibling_candidates")
    require(all(set(item) == frozen.RECORD_KEYS for item in expected), "reference_record_contract")
    associated = []
    results = {"positive_accepted": 0, "cross_endpoint_donor_rejected": 0,
               "coordinate_contract_rejected": 0, "positive_total": 2,
               "cross_endpoint_donor_eligible": 0, "coordinate_contract_eligible": 0}
    for target in expected:
        loc = ("table", "section", "text", "table_child", "row", "cell", "column", "colspan")
        hits = [item for item in records if all(item[key] == target[key] for key in loc)]
        require(len(hits) == 1, "positive_coordinate_unique")
        result = frozen.match_gold({"identity": identity, "records": hits}, identity, target)
        results["positive_accepted"] += result in ACCEPT
        associated.append((target, hits[0], result))
    require(results["positive_accepted"] == 2, "both_structural_positives_required")
    require(associated[0][0]["endpoint"] != associated[1][0]["endpoint"]
            and associated[0][0]["row"] != associated[1][0]["row"], "sibling_distinction")
    for (target, real, _), (_, other, _) in zip(associated, reversed(associated), strict=True):
        # Real donor is the other output from the same pinned archive/table.
        result = frozen.match_gold({"identity": identity, "records": [other]}, identity, target)
        results["cross_endpoint_donor_eligible"] += 1
        results["cross_endpoint_donor_rejected"] += result == "reject_record"
        for key in ("row", "cell"):
            artificial = dict(real, **{key: real[key] + 1})
            result = frozen.match_gold({"identity": identity, "records": [artificial]}, identity, target)
            results["coordinate_contract_eligible"] += 1
            results["coordinate_contract_rejected"] += result == "reject_record"
    return results


def run(manifest_path: Path, fixture: Path, work: Path, host: str) -> None:
    require(scope_conditions(host), "offline_only")
    manifest = stage_a.manifest(manifest_path)
    require(manifest["gold_commitment"] == GOLD_COMMITMENT, "manifest_gold_commitment")
    wanted, transcript = load_bound_transcript(fixture)
    source = next(s for s in manifest["sources"] if s["id"] == wanted["source"])
    raw = stage_a.archive_bytes(work, source)
    observed = transcript[1]["identity"]
    pins = {k: observed[k] for k in ("zip_sha256", "xml_sha256", "effective", "document")}
    identity, root = frozen.archive_identity(raw, source["set_id"], source["version"], pins=pins)
    require(identity == observed, "archive_identity_equal")
    reference = verify_reference(root, wanted)
    rows, identity_again = stage_a.collect(work, source)
    require(identity_again == observed and rows == transcript[1:], "frozen_primary_reproduced")
    records = [row["record"] for row in rows if row["type"] == "candidate"]
    results = evaluate(identity, records, reference)
    summary = dict(**results, isolated=True, archive_identity_verified=True,
                   prediction_digest_verified=True, raw_table_and_hashes_verified=True,
                   frozen_primary_reproduced=True, frozen_extractor=stage_a.FROZEN,
                   evaluation="POST_REVEAL_STRUCTURAL_CONTROLS",
                   wrong_trial="not_evaluable_registry_null",
                   independent_wrong_table_or_arm="not_evaluated",
                   full_semantic_attribution="not_scored")
    print(PREFIX, transport.canonical(summary).decode().strip(), flush=True)
    require(results["cross_endpoint_donor_rejected"] == results["cross_endpoint_donor_eligible"]
            and results["coordinate_contract_rejected"] == results["coordinate_contract_eligible"],
            "controls_failed")


def synthetic() -> None:
    ident = dict.fromkeys(frozen.IDENTITY_KEYS, "synthetic")
    left = dict.fromkeys(frozen.RECORD_KEYS)
    left.update(table=1, section=1, text=1, table_child=1, row=3, cell=2, column=2,
                colspan=2, endpoint="PFS", header_evidence=[{"synthetic": True}])
    right = dict(left, row=8, endpoint="OS")
    out = evaluate(ident, [left, right], [left.copy(), right.copy()])
    require(out["positive_accepted"] == out["cross_endpoint_donor_rejected"] == 2
            and out["coordinate_contract_rejected"] == 4, "synthetic_actual_comparator")
    try:
        evaluate(ident, [dict(left, header_evidence=[]), right],
                 [dict(left, header_evidence=[]), right])
    except ValueError as exc:
        require(str(exc) == "both_structural_positives_required", "synthetic_eligibility_code")
    else:
        raise ValueError("unsupported_positive_counted")
    require(named_table("Table 20: example", 20)
            and not named_table("Table 200: example", 20)
            and not named_table("Table 20A: example", 20), "synthetic_exact_table")
    print(PREFIX, "3 offline control checks passed")


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["selftest"]:
            synthetic()
        else:
            run(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4])
    except Exception as exc:
        reason = str(exc)
        print(PREFIX, reason if type(exc) is ValueError and re.fullmatch(r"[a-z_]+", reason)
              else "stage_b_refused", flush=True)
        raise SystemExit(2) from None
