"""Pinned post-reveal replay of the native link sidecar, no raw document output."""

from __future__ import annotations

import copy
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import agent_spl_fresh_controls as prior
from scripts import agent_spl_fresh_heldout as stage_a
from scripts import agent_spl_heldout as transport
from scripts import spl_native_trial_link as linker

# External truth used only to score archived results; never sent to the binder.
ARCHIVED_REFERENCE = {
    19: (50, 19, 5, "NCT02477644", "b47493c8b33161fe7004598dd056ae0b51508bc90254ed8377e35c508e83efbd"),
    20: (51, 20, 5, "NCT01874353", "553ba21348b0ca4119ba2416d38f07153da32e9cbdc5b5fb0ae92e6c6b23e94a"),
    24: (54, 24, 5, "NCT02184195", "8fc8ced1abd5913c175d7c2dbd4df8c5371ad2027828db74d6a72952fbc31cbf"),
}


def run(inputs: Path, controls: Path, work: Path, host: str) -> dict:
    prior.require(prior.scope_conditions(host), "isolation_required")
    _, history = prior.load_bound_transcript(controls)
    source = next(s for s in stage_a.manifest(inputs)["sources"] if s["id"] == "Y2")
    stamp = history[1]["identity"]
    pins = {k: stamp[k] for k in ("xml_sha256", "zip_sha256", "document", "effective")}
    raw = stage_a.archive_bytes(work, source)
    sidecar = linker.bind(raw, source["set_id"], source["version"], pins=pins)
    observed, _ = stage_a.collect(work, source)
    prior.require(observed == history[1:] and sidecar["identity"] == stamp, "frozen_replay_changed")
    preserved = dict(identity=observed[0]["identity"], records=[r["record"] for r in observed[1:]])
    hold = copy.deepcopy(preserved)
    prior.require(all(r["registry"] is None for r in hold["records"]), "frozen_registry_changed")
    scored = []
    for printed, (sec, tab, child, registry, digest) in ARCHIVED_REFERENCE.items():
        hits = [t for t in sidecar["tables"] if t["printed_table"] == printed]
        prior.require(len(hits) <= 1, "table_not_unique")
        if not hits:
            scored.append(dict(printed_table=printed, status="abstain", reason="no_direct_caption"))
            continue
        item = hits[0]
        exact = all(item[k] == v for k, v in zip(
            linker.LOCATOR, (tab, sec, 1, child, digest), strict=True,
        ))
        if item["status"] != "linked":
            scored.append(dict(printed_table=printed, status="abstain", reason=item["reason"],
                               exact_locator_and_caption=exact))
        elif exact and item["native_registry"] == registry:
            scored.append(dict(printed_table=printed, status="exact_source_link",
                               **{k: item[k] for k in linker.LOCATOR},
                               native_registry=registry, anchor_child=item["anchor_child"],
                               reference_child=item["reference_child"]))
        else:
            scored.append(dict(printed_table=printed, status="reference_conflict",
                               exact_locator_and_caption=exact))
    expected_target = next(t for t in scored if t["printed_table"] == 20)
    attached = linker.attach(preserved, sidecar)
    prior.require(preserved == hold, "frozen_records_mutated")
    negative_total, negative_pass = 0, 0
    if expected_target["status"] == "exact_source_link":
        prior.require(len(attached) == 2 and all(
            x["native_registry"] == expected_target["native_registry"] for x in attached
        ), "sidecar_attachment_inconsistent")
        for row in preserved["records"]:
            for bad in (dict(row, table=row["table"] + 1), dict(row, table_child=row["table_child"] + 1),
                        dict(row, caption_sha256="0" * 64)):
                negative_total += 1
                negative_pass += not linker.attach(dict(identity=stamp, records=[bad]), sidecar)
            negative_total += 1
            negative_pass += not linker.attach(
                dict(identity=dict(stamp, version=stamp["version"] - 1), records=[row]), sidecar,
            )
    else:
        prior.require(not attached, "attachment_without_verified_scope")
    return dict(stage="post_reveal_native_link_only", isolated=True, pinned=True, frozen_unchanged=True,
                source_links_checked=len(scored), source_links_exact=sum(
                    t["status"] == "exact_source_link" for t in scored
                ), source_links=scored, known_hr_attachments=len(attached), parser_registry_null=True,
                attachment_scope_controls_rejected=negative_pass,
                attachment_scope_controls_eligible=negative_total)


if __name__ == "__main__":
    try:
        combo = run(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4])
        print("SPL_NATIVE_LINK " + transport.canonical(combo).decode("ascii"), end="")
        if (any(x["status"] == "reference_conflict" for x in combo["source_links"])
                or combo["attachment_scope_controls_rejected"] != combo["attachment_scope_controls_eligible"]):
            raise ValueError("reference_or_scope_conflict")
    except Exception:
        raise SystemExit("native_trial_link_failed") from None
