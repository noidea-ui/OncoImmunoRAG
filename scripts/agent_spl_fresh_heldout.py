"""Frozen SPL extraction from an exact reviewed manifest; no gold in this checkout."""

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

from scripts import agent_spl_heldout as transport
from scripts import probe_spl_generic as frozen

FROZEN = "3467a6776b55f522f775a32088abe55111e7a960"
MANIFEST_BLOB = "86344bf326faec1f27e0fcdf1e3217040db77ff8"
RUN_LIMIT = 512 * 1024


def manifest(path: Path) -> dict:
    if path.stat().st_size > 4096:
        raise ValueError("input_manifest_size")
    raw = path.read_bytes()
    prefix = f"blob {len(raw)}\0".encode()
    if hashlib.sha1(prefix + raw, usedforsecurity=False).hexdigest() != MANIFEST_BLOB:
        raise ValueError("input_manifest_pin")
    data = json.loads(raw)
    if (set(data) != {"gold_commitment", "sources", "older"} or not transport.matches(
            transport.SHA, data["gold_commitment"]) or len(data["sources"]) != 2 or len(data["older"]) != 2):
        raise ValueError("input_manifest_shape")
    for label, s in zip(("Y1", "Y2", "O1", "O2"), data["sources"] + data["older"], strict=True):
        if (set(s) != {"id", "set_id", "version", "archive_id"} or s["id"] != label
                or not transport.matches(transport.UUID, s["set_id"])
                or type(s["version"]) is not int or not 1 <= s["version"] <= 1_000_000
                or type(s["archive_id"]) is not int or not 1 <= s["archive_id"] <= 1_000_000_000):
            raise ValueError("input_source_shape")
    if len({s["set_id"] for s in data["sources"]}) != 2:
        raise ValueError("source_sets_not_distinct")
    if not all(a["set_id"] == b["set_id"] and a["version"] > b["version"]
               and a["archive_id"] != b["archive_id"]
               for a, b in zip(data["sources"], data["older"], strict=True)):
        raise ValueError("older_source_shape")
    return data


def archive_bytes(work: Path, source: dict) -> bytes:
    f = work / source["id"] / "archive.zip"
    if f.stat().st_size > transport.ARCHIVE_LIMIT:
        raise ValueError("archive_size_or_type")
    return f.read_bytes()


def collect(work: Path, source: dict) -> tuple[list, dict | None]:
    meta = dict(type="source", id=source["id"], expected_set=source["set_id"],
                expected_version=source["version"], fingerprint="observed")
    try:
        raw = archive_bytes(work, source)
    except FileNotFoundError:
        return [dict(meta, status="unavailable", reason="download_unavailable", count=0)], None
    except (OSError, ValueError):
        return [dict(meta, status="rejected", reason="archive_size_or_type", count=0)], None
    try:
        result = frozen.probe(raw, source["set_id"], source["version"])
        identity, candidates = result["identity"], result["records"]
        transport.validate_identity(identity, frozen.IDENTITY_KEYS, source)
    except Exception as exc:
        reason = str(exc) if type(exc).__name__ in ("Stop", "ValueError") else ""
        return [dict(meta, status="rejected", reason=reason if reason in transport.SAFE_REASONS
                     else "probe_rejected", count=0)], None
    try:
        for item in candidates:
            transport.validate_record(item, frozen.RECORD_KEYS)
        output = [dict(meta, status="ok" if candidates else "abstain",
                       count=len(candidates), identity=identity)]
        output.extend(dict(type="candidate", id=source["id"], record=rec)
                      for rec in sorted(candidates, key=transport.canonical))
        if sum(len(transport.canonical(row)) for row in output) > RUN_LIMIT // 2:
            raise ValueError("output_budget")
    except Exception as exc:
        reason = str(exc) if type(exc).__name__ == "ValueError" else ""
        return [dict(meta, status="rejected", reason=reason if reason in transport.SAFE_REASONS
                     else "record_schema", count=0, identity=identity)], None
    return output, identity


def wrong_identity(raw: bytes, set_id: str, version: int) -> bool:
    try:
        frozen.archive_identity(raw, set_id, version)
    except Exception as exc:
        return type(exc).__name__ == "Stop" and str(exc) == "wrong_set_or_version"
    return False


def predict(data: dict, work: Path, host: str) -> None:
    if not (host.startswith("net:[") and os.readlink("/proc/self/ns/net") != host
            and {name for _, name in socket.if_nameindex()} == {"lo"}
            and not os.environ.get("GITHUB_TOKEN") and os.geteuid() != 0):
        raise ValueError("network_isolation_failed")
    lines = []
    ids = []
    for s in data["sources"]:
        rows, identity = collect(work, s)
        lines.extend(transport.canonical(row) for row in rows)
        ids.append(identity)
    for line in lines:
        print("SPL_FRESH_JSONL " + line.decode("ascii"), end="", flush=True)
    proof = dict(frozen_extractor=FROZEN, gold_commitment=data["gold_commitment"],
                 evaluation="FRESH_HELDOUT_UNSCORED", rows=len(lines), isolated=True,
                 sha256=hashlib.sha256(b"".join(lines)).hexdigest())
    print("SPL_FRESH_FREEZE " + transport.canonical(proof).decode("ascii"), end="", flush=True)
    if not all(ids):
        print("SPL_IDENTITY_GUARDS skipped_source_identity_unavailable", flush=True)
        raise ValueError("fresh_source_unavailable_or_rejected")

    results = []
    for me, other, older, identity in zip(
            data["sources"], data["sources"][::-1], data["older"], ids, strict=True,
    ):
        raw = archive_bytes(work, me)
        pins = {k: identity[k] for k in ("zip_sha256", "xml_sha256", "document", "effective")}
        frozen.archive_identity(raw, me["set_id"], me["version"], pins=pins)
        declared_wrong_version = me["version"] - 1 if me["version"] > 1 else me["version"] + 1
        results.append(dict(source=me["id"], other=other["id"],
                            verified_replay_identity=True,
                            foreign_actual_archive_rejected=wrong_identity(
                                raw, other["set_id"], other["version"],
                            ),
                            wrong_declared_version_contract_rejected=wrong_identity(
                                raw, me["set_id"], declared_wrong_version,
                            )))
        try:
            past = archive_bytes(work, older)
            past_identity, _ = frozen.archive_identity(past, older["set_id"], older["version"])
            transport.validate_identity(past_identity, frozen.IDENTITY_KEYS, older)
        except Exception as exc:
            reason = str(exc) if type(exc).__name__ in ("Stop", "ValueError") else ""
            results[-1]["older_actual_archive"] = dict(
                status="not_available",
                reason=("download_unavailable" if isinstance(exc, FileNotFoundError)
                        else reason if reason in transport.SAFE_REASONS else "archive_rejected"),
            )
            continue
        try:
            frozen.archive_identity(past, me["set_id"], me["version"], pins=pins)
            current_pin_rejected = False
        except Exception as exc:
            current_pin_rejected = type(exc).__name__ == "Stop" and str(exc) == "zip_pin"
        results[-1]["older_actual_archive"] = dict(
            status="checked", identity=past_identity,
            target_version_rejected=wrong_identity(past, me["set_id"], me["version"]),
            target_pin_rejected=current_pin_rejected,
        )
    print("SPL_IDENTITY_GUARDS " + transport.canonical(results).decode("ascii"), end="", flush=True)
    if any(not (r["foreign_actual_archive_rejected"] and r["wrong_declared_version_contract_rejected"])
           or (r["older_actual_archive"]["status"] == "checked"
               and not (r["older_actual_archive"]["target_version_rejected"]
                        and r["older_actual_archive"]["target_pin_rejected"]))
           for r in results):
        raise ValueError("identity_guard_not_verified")


if __name__ == "__main__":
    try:
        mode, order, out, fourth = sys.argv[1:]
        data = manifest(Path(order))
        work = Path(out)
        if mode == "download":
            approved = next(s for s in data["sources"] + data["older"] if s["id"] == fourth)
            print("SPL_FRESH_FETCH", approved["id"],
                  transport.fetch(approved, work / approved["id"]))
        elif mode == "predict":
            predict(data, work, fourth)
        else:
            raise ValueError("unknown_command")
    except Exception:
        raise SystemExit("fresh_heldout_runner_refused") from None
