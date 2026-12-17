"""Curated native XML attestations; no clinical claims or extraction changes."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import agent_spl_fresh_controls as previous
from scripts import agent_spl_fresh_heldout as stage_a
from scripts import agent_spl_heldout as transport
from scripts import probe_spl_generic as frozen

NS = frozen.NS
REG = re.compile(r"\bNCT[0-9]{8}\b", re.I)
SAFE = {"native_caption_cardinality", "native_locator", "native_trial_anchor",
        "native_intervening_boundary", "native_caption_hash", "native_arm_hash",
        "native_arm_n", "donor_pfs_row", "target_positive", "replay_disagrees",
        "scope_failed", "identity_failed", "fixture_budget"}
LOCATOR = ("table", "section", "text", "table_child")


def canonical(value: dict) -> str:
    return transport.canonical(value).decode("ascii").strip()


def context(root, plan: dict) -> tuple:
    """Use explicit citation and matching named caption, never the nearest NCT."""
    number = plan["display_table"]
    needle = re.compile(r"(?<![a-z0-9])" + re.escape(plan["name"]) + r"(?![a-z0-9-])", re.I)
    tables = list(root.iter(NS + "table"))
    matches = [(i, t, cap[0]) for i, t in enumerate(tables, 1)
               if len(cap := t.findall(NS + "caption")) == 1
               and previous.named_table(frozen.visible(cap[0]), number)]
    previous.require(len(matches) == 1, "native_caption_cardinality")
    table_no, table, cap = matches[0]
    caption = frozen.visible(cap)
    previous.require(needle.search(caption) and
                     previous.fingerprint(caption) == plan["caption_sha256"], "native_caption_hash")
    owners = [(si, ti, ix, text)
              for si, sec in enumerate(root.iter(NS + "section"), 1)
              for ti, text in enumerate(sec.findall(NS + "text"), 1)
              for ix, item in enumerate(text, 1) if item is table]
    previous.require(len(owners) == 1, "native_locator")
    section, block, child, text = owners[0]

    before = list(text)[:child-1]
    # Anchor is allowed within at most 16 direct siblings, with a real paragraph.
    pair = re.compile(needle.pattern + r"\s*\(\s*" + plan["registry"] + r"\s*\)", re.I)
    anchors = [i for i, e in enumerate(before) if e.tag == NS + "paragraph"
               and pair.search(frozen.visible(e))]
    previous.require(len(anchors) == 1 and len(before) - anchors[0] <= 16, "native_trial_anchor")
    anchor = anchors[0]
    registry_nodes = before[anchor:]
    previous.require(all(e.tag == NS + "paragraph" for e in registry_nodes)
                     and sum(len(REG.findall(frozen.visible(e))) for e in registry_nodes) == 1
                     and not any(re.search(r"\befficacy\b.{0,80}\bevaluated in\b",
                                           frozen.visible(e), re.I) for e in registry_nodes[1:]),
                     "native_intervening_boundary")
    locator = dict(table=table_no, section=section, text=block, table_child=child)
    return locator, table, anchor + 1


def arm_evidence(table, plan: dict) -> tuple:
    h, body = previous.witness_layout(table)
    labels = [frozen._label(e) for e in h[1:]]
    previous.require(len(set(labels)) == 2 and all(labels)
                     and [previous.fingerprint(x) for x in labels] == plan["arms"], "native_arm_hash")
    numbers = [re.findall(r"\bn\s*=\s*([1-9][0-9]{0,4})\b", s) for s in labels]
    previous.require(numbers == [[str(k)] for k in plan["n"]], "native_arm_n")
    arms = [{"column": j, "colspan": 1, "sha256": previous.fingerprint(x)}
            for j, x in enumerate(labels, 2)]
    return arms, body


def donor_pfs(body: list, plan: dict, locator: dict, arms: list) -> dict:
    # This narrowly preregistered proof uses the exact, unique PFS heading and
    # its nearby explicit HR row, never a scan for matching values.
    heading = [i for i, r in enumerate(body, 1)
               if len(r) and frozen._label(r[0]) == "progression-free survival"]
    previous.require(len(heading) == 1, "donor_pfs_row")
    start = heading[0]
    previous.witness_cells(body[start-1], (3,))
    previous.require(start + 3 <= len(body)
                     and re.fullmatch(r"number of events\s*\(%\)", frozen._label(body[start][0]))
                     and re.fullmatch(r"median,\s*months\s*\(95%\s*ci\)",
                                      frozen._label(body[start+1][0])), "donor_pfs_row")
    stub, cell = previous.witness_cells(body[start+2], (1, 2))
    metric = frozen.METRIC.fullmatch(frozen._label(stub))
    scalar = frozen._measure(frozen.visible(cell))
    previous.require(metric and metric[1] == "95" and scalar == tuple(plan["pfs"]), "donor_pfs_row")
    return dict(table=dict(**locator, caption_sha256=plan["caption_sha256"]),
                registry=plan["registry"], arms=arms, span=(2, 2, 2),
                measurement=dict(endpoint="PFS", hr=scalar[0], ci_lower=scalar[1],
                                 ci_upper=scalar[2], ci_level="95"),
                row=dict(row=start+3, endpoint_row=start))


def projection(identity: dict, target: dict, registry: str) -> dict:
    return dict(identity=identity, table={k: target[k] for k in (*LOCATOR, "caption_sha256")},
                registry=registry, arms=target["header_evidence"],
                span=(target["cell"], target["column"], target["colspan"]),
                row={k: target[k] for k in ("row", "endpoint_row")},
                measurement={k: target[k] for k in ("endpoint", "hr", "ci_lower",
                                                      "ci_upper", "ci_level")})


def match_card(submitted: dict, witness: dict) -> str:
    """Curated contract, not the frozen parser's registry inference."""
    axes = ("identity", "registry", "table", "row", "span", "arms", "measurement")
    rejected = ("reject_source", "reject_wrong_trial", "reject_wrong_table", "reject_row",
                "reject_span", "reject_wrong_arm", "reject_measurement")
    if set(submitted) != set(axes) or set(witness) != set(axes):
        return "reject_shape"
    for axis, reason in zip(axes, rejected, strict=True):
        if submitted[axis] != witness[axis]:
            return reason
    return "match_curated_witness"


def scoped_trials(actual: dict, target: dict, donor_context: tuple | None,
                  foreign_arms: list | None, donor_record: dict | None) -> dict:
    out = dict(positive=match_card(actual, target))
    if donor_context is None:
        out.update(wrong_trial="not_available", wrong_table="not_available")
    else:
        registry, table = donor_context
        out["wrong_trial"] = match_card(dict(actual, registry=registry), target)
        out["wrong_table"] = match_card(dict(actual, table=table), target)
    selected = foreign_arms if foreign_arms is not None else target["arms"][:1]
    out["wrong_arm_kind"] = "real_foreign_pair" if foreign_arms is not None else "real_single_arm_subset"
    out["wrong_arm"] = match_card(dict(actual, arms=selected), target)
    out["actual_donor"] = (match_card(donor_record, target) if donor_record is not None
                           else "not_available")
    return out


def run(inputs: Path, old_control: Path, witness: Path, work: Path, net: str) -> None:
    previous.require(previous.scope_conditions(net), "scope_failed")
    previous.require(witness.stat().st_size <= 4096, "fixture_budget")
    plan = json.loads(witness.read_bytes())
    ref, transcript = previous.load_bound_transcript(old_control)
    source = next(s for s in stage_a.manifest(inputs)["sources"] if s["id"] == "Y2")
    raw = stage_a.archive_bytes(work, source)
    stamp = plan["identity"]
    pins = {k: stamp[k] for k in ("xml_sha256", "zip_sha256", "document", "effective")}
    identity, root = frozen.archive_identity(raw, source["set_id"], source["version"], pins=pins)
    previous.require(identity == stamp == transcript[1]["identity"], "identity_failed")
    observed, _ = stage_a.collect(work, source)
    previous.require(observed == transcript[1:], "replay_disagrees")
    targets = previous.verify_reference(root, ref)
    target_plan = plan["specs"]["target"]
    raw_loc, target_table, target_anchor = context(root, target_plan)
    target_arms, _ = arm_evidence(target_table, target_plan)
    positives = []
    for row in targets:
        matching = [r["record"] for r in observed[1:] if frozen.match_gold(
            dict(identity=identity, records=[r["record"]]), identity, row,
        ) in previous.ACCEPT]
        previous.require(all(row[k] == raw_loc[k] for k in LOCATOR)
                         and row["header_evidence"] == target_arms and row["registry"] is None
                         and len(matching) == 1, "target_positive")
        positives.append(matching[0])

    donor_context = foreign = donor_record = None
    branches = {}
    for key, name in (("wrong_trial", "donor"), ("wrong_arm", "foreign")):
        spec = plan["specs"][key]
        try:
            loc, raw_table, anchor = context(root, spec)
            branches[name] = dict(state="context_verified", locator=loc, anchor=anchor)
            if name == "donor":
                donor_context = (spec["registry"], dict(**loc, caption_sha256=spec["caption_sha256"]))
            arms, body = arm_evidence(raw_table, spec)
            branches[name]["arms_verified"] = True
            if name == "donor":
                donor_record = dict(identity=identity, **donor_pfs(body, spec, loc, arms))
            else:
                foreign = arms
        except Exception as exc:
            reason = str(exc) if type(exc) is ValueError else ""
            branches.setdefault(name, dict(state="not_available"))["limitation"] = (
                reason if reason in SAFE else "unsupported_native_evidence"
            )
    evidence = [{"endpoint": row["endpoint"], **scoped_trials(
                 projection(identity, match, target_plan["registry"]),
                 projection(stamp, row, ref["public_trial_registry"]), donor_context, foreign,
                 donor_record if row["endpoint"] == "PFS" else None,
                )} for row, match in zip(targets, positives, strict=True)]
    print("SPL_SCOPED_WITNESS " + canonical(dict(
        kind="post_reveal_curated_contract", isolated=True, pinned=True, parser_registry_null=True,
        target_anchor=target_anchor, target_locator=raw_loc, branches=branches, controls=evidence,
    )))
    for r in evidence:
        previous.require(r["positive"] == "match_curated_witness"
                         and r["wrong_arm"] == "reject_wrong_arm"
                         and r["wrong_trial"] in ("reject_wrong_trial", "not_available")
                         and r["wrong_table"] in ("reject_wrong_table", "not_available")
                         and r["actual_donor"] in ("reject_wrong_trial", "not_available"),
                         "target_positive")


if __name__ == "__main__":
    try:
        a, old, w, temp, host = sys.argv[1:]
        run(Path(a), Path(old), Path(w), Path(temp), host)
    except Exception as exc:
        reason = str(exc) if type(exc) is ValueError else ""
        raise SystemExit(reason if reason in SAFE else "scoped_witness_refused") from None
