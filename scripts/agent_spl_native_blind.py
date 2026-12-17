"""Freeze and publish only scalar table predictions; no gold or table selection."""
import hashlib
import json
import os
import re
import socket
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import agent_spl_heldout as io
from scripts import probe_spl_generic as archive
from scripts import spl_native_trial_link as frozen

MANIFEST = "c23d4cc5a2e497721fa5e61a12a5c5d9fdffcf12"
BINDER = "d605a7337755bb6bc5b8a9e2201540371e4c3583"
BASE = "0191f219c76947591f5250a6014c5e521a697cc5"
REASONS = {
    "no_paired_native_registry_anchor", "competing_or_duplicate_registry_anchor",
    "intervening_study_introduction", "no_standalone_native_table_reference",
    "competing_wrong_or_duplicate_table_reference", "duplicate_native_table_number",
    "unapproved_caption_grammar",
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def manifest(path):
    require(path.stat().st_size <= 4096, "manifest_budget")
    raw = path.read_bytes()
    blob = hashlib.sha1(f"blob {len(raw)}\0".encode() + raw, usedforsecurity=False).hexdigest()
    require(blob == MANIFEST, "manifest_pin")
    return json.loads(raw)


def checked(row):
    coords = ("table", "section", "text", "table_child", "printed_table")
    core = {*coords, "caption_sha256", "status"}
    if row.get("status") == "abstain":
        require(set(row) == core | {"reason"} and row["reason"] in REASONS, "abstention_schema")
    else:
        require(set(row) == core | {"native_registry", "anchor_child", "reference_child"}
                and row["status"] == "linked" and isinstance(row["native_registry"], str)
                and re.fullmatch(r"NCT[0-9]{8}", row["native_registry"])
                and all(io.positive_int(row[x]) for x in ("anchor_child", "reference_child")),
                "link_schema")
    require(all(io.positive_int(row[x]) for x in coords)
            and io.matches(io.SHA, row["caption_sha256"]), "locator_schema")
    return dict(row)


def predict(cfg, folder, host):
    require(re.fullmatch(r"net:\[\d+\]", host)
            and os.readlink("/proc/self/ns/net") != host
            and {n for _, n in socket.if_nameindex()} == {"lo"}
            and os.geteuid() != 0 and not os.getenv("GITHUB_TOKEN"), "isolation")
    s = cfg["source"]
    path = folder / "archive.zip"
    require(4 <= path.stat().st_size <= io.ARCHIVE_LIMIT, "archive_size")
    raw = path.read_bytes()
    identity, root = archive.archive_identity(raw, s["set_id"], s["version"])
    del root
    io.validate_identity(identity, archive.IDENTITY_KEYS, s)
    pins = {k: identity[k] for k in ("document", "effective", "zip_sha256", "xml_sha256")}
    result = frozen.bind(raw, s["set_id"], s["version"], pins=pins)
    require(set(result) == {"identity", "tables"} and result["identity"] == identity, "stamp")
    rows = sorted((checked(row) for row in result["tables"]), key=lambda item: item["table"])
    require(len(rows) <= frozen.MAX_TABLES and len({r["table"] for r in rows}) == len(rows),
            "table_outputs")
    # Only the binder-emitted subset is observable here. Missing gold targets are
    # scored separately, never counted as a correctly rejected negative.
    lines = [io.canonical(dict(type="source", id=s["id"], identity=identity,
                               archive_id=s["archive_id"], archive_date=s["archive_date"],
                               binder_emitted=len(rows)))]
    lines.extend(io.canonical(dict(type="table", id=s["id"], **r)) for r in rows)
    require(sum(map(len, lines)) <= io.PREDICTION_LIMIT, "output_budget")
    for line in lines:
        print("SPL_NATIVE_JSONL " + line.decode("ascii"), end="", flush=True)
    summary = dict(evaluation="FROZEN_BLIND_UNSCORED", binder_blob=BINDER, base=BASE,
                   gold_commitment=cfg["gold_commitment"], reference_count=cfg["reference_count"],
                   rows=len(lines), linked=sum(r["status"] == "linked" for r in rows),
                   abstained=sum(r["status"] == "abstain" for r in rows), isolated=True,
                   sha256=hashlib.sha256(b"".join(lines)).hexdigest())
    print("SPL_NATIVE_FREEZE " + io.canonical(summary).decode("ascii"), end="", flush=True)


if __name__ == "__main__":
    try:
        mode, manifest_path, out, *tail = sys.argv[1:]
        data = manifest(Path(manifest_path))
        if mode == "download" and not tail:
            require(io.fetch(data["source"], Path(out)) == "available", "download_unavailable")
            print("SPL_NATIVE_FETCH Z1 available")
        elif mode == "predict" and len(tail) == 1:
            predict(data, Path(out), tail[0])
        else:
            raise ValueError("command")
    except Exception as exc:
        # Never echo third-party strings, archive paths or document text on failure.
        known = io.SAFE_REASONS | {"manifest_budget", "manifest_pin", "abstention_schema",
                "link_schema", "locator_schema", "isolation", "archive_size", "stamp",
                "table_outputs", "download_unavailable", "command"}
        code = str(exc) if type(exc).__name__ in ("ValueError", "Stop") and str(exc) in known else "refused"
        raise SystemExit("native_blind_" + code) from None
