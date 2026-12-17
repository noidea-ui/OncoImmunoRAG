"""Freeze a paired blind run with no reference labels or source prose."""
import hashlib
import json
import os
import re
import socket
import sys
import types
from collections import Counter
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import agent_spl_heldout as io
from scripts import probe_spl_generic as archive
from scripts.agent_spl_native_blind import checked

MANIFEST = "c28e7fd8ebd6cccefae677d5ca491f05e863a538"
METHODS = {
    "original": ("0191f219c76947591f5250a6014c5e521a697cc5", "d605a7337755bb6bc5b8a9e2201540371e4c3583"),
    "candidate": ("b65cdf598bd80537ca14f0a4d64be08153c7fabb", "af03434caa5f3232b07f4de614240bffdf86e6ef"),
}

def require(ok, code):
    if not ok:
        raise ValueError(code)

def blob_hash(raw):
    return hashlib.sha1(f"blob {len(raw)}\0".encode() + raw, usedforsecurity=False).hexdigest()

def manifest(path):
    require(path.stat().st_size <= 4096, "manifest_budget")
    raw = path.read_bytes()
    require(blob_hash(raw) == MANIFEST, "manifest_pin")
    return json.loads(raw)

def binder(folder, method, sha):
    path = folder / (method + ".py")
    require(0 < path.stat().st_size <= 32768, "binder_size")
    raw = path.read_bytes()
    require(blob_hash(raw) == sha, "binder_pin")
    module = types.ModuleType("frozen_" + method)
    exec(compile(raw, "<verified_" + method + ">", "exec"), module.__dict__)
    return module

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
    io.validate_identity(identity, archive.IDENTITY_KEYS, s)
    pins = {k: identity[k] for k in ("document", "effective", "zip_sha256", "xml_sha256")}
    total = sum(1 for _ in root.iter(archive.NS + "table"))
    require(total <= 400, "table_budget")
    del root
    lines = [io.canonical(dict(type="source", id=s["id"], identity=identity,
                               archive_id=s["archive_id"], archive_date=s["archive_date"],
                               raw_xml_tables=total))]
    methods = {}
    for method, (commit, sha) in METHODS.items():
        result = binder(folder, method, sha).bind(raw, s["set_id"], s["version"], pins=pins)
        require(set(result) == {"identity", "tables"} and result["identity"] == identity, "stamp")
        rows = sorted((checked(row) for row in result["tables"]), key=lambda item: item["table"])
        require(len(rows) <= total and all(r["table"] <= total for r in rows)
                and len({r["table"] for r in rows}) == len(rows), "table_outputs")
        method_lines = [io.canonical(dict(type="table", id=s["id"], method=method, **r)) for r in rows]
        lines.extend(method_lines)
        reasons = Counter(r["reason"] for r in rows if r["status"] == "abstain")
        abstained = sum(reasons.values())
        methods[method] = dict(commit=commit, binder_blob=sha, emitted=len(rows),
                               linked=len(rows) - abstained, abstained=abstained,
                               not_emitted=total - len(rows), reasons=dict(reasons),
                               rows_sha256=hashlib.sha256(b"".join(method_lines)).hexdigest())
    require(sum(map(len, lines)) <= 2 * io.PREDICTION_LIMIT, "output_budget")
    out = sys.stdout.buffer
    for line in lines:
        out.write(b"SPL_CAPTION_BLIND_JSONL " + line)
    summary = dict(evaluation="PAIRED_FROZEN_BLIND_UNSCORED", methods=methods, rows=len(lines),
                   raw_xml_tables=total, gold_commitment=cfg["gold_commitment"],
                   reference_count=cfg["reference_count"], isolated=True,
                   sha256=hashlib.sha256(b"".join(lines)).hexdigest())
    out.write(b"SPL_CAPTION_BLIND_FREEZE " + io.canonical(summary))
    out.flush()

if __name__ == "__main__":
    try:
        mode, manifest_path, out, *tail = sys.argv[1:]
        data = manifest(Path(manifest_path))
        if mode == "download" and not tail:
            require(io.fetch(data["source"], Path(out)) == "available", "download_unavailable")
            print("SPL_CAPTION_BLIND_FETCH Z2 available")
        elif mode == "predict" and len(tail) == 1:
            predict(data, Path(out), tail[0])
        else:
            raise ValueError("command")
    except Exception as exc:
        known = io.SAFE_REASONS | {"manifest_budget", "manifest_pin", "abstention_schema",
                "link_schema", "locator_schema", "isolation", "archive_size", "stamp",
                "table_outputs", "download_unavailable", "command", "binder_size", "binder_pin"}
        code = str(exc) if type(exc).__name__ in ("ValueError", "Stop") and str(exc) in known else "refused"
        raise SystemExit("native_caption_blind_" + code) from None
