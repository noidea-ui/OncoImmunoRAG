"""Open-development replay on the exact two previously observed archives."""

from __future__ import annotations

import hashlib
import json
import os
import re
import socket
import sys
import urllib.error
import urllib.request
from pathlib import Path

ARCHIVE_LIMIT = 32 * 1024 * 1024
PREDICTION_LIMIT = 512 * 1024
REPLAY_PINS = {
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
HOST = "https://dailymed.nlm.nih.gov/dailymed/"
MANIFEST_CONTRACT = {"gold_commitment":"f101cf3c0686f8a66f5650ad5ab0106c2af3c8e5c6e295607b060bdbfef9f0fd","sources":[{"id":"X1","set_id":"57a597d2-03f0-472e-b148-016d7169169d","version":20,"archive_id":970201},{"id":"X2","set_id":"4347ae1f-d397-4f18-8b70-03897e1c054a","version":24,"archive_id":982073}]}
SHA = re.compile(r"[0-9a-f]{64}")
UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
NUMBER = re.compile(r"(?:[0-9]{1,8}(?:\.[0-9]{1,12})?|\.[0-9]{1,12})")
SAFE_REASONS = {
    "archive_size_or_type", "member_count", "unsafe_or_duplicate_name",
    "unsupported_member", "unknown_member", "xml_count_or_size", "xml_size",
    "forbidden_xml", "xml_budget", "version_input", "invalid_uuid", "pin_keys",
    "pin_types", "zip_pin", "xml_pin", "document_namespace", "header_cardinality",
    "wrong_set_or_version", "document_is_set", "effective_time", "source_pin",
    "table_budget", "record_schema", "identity_schema", "output_budget",
}


def canonical(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True, ensure_ascii=True,
                       separators=(",", ":"), allow_nan=False) + "\n").encode("ascii")


def read_manifest(path: Path) -> dict:
    raw = path.read_bytes()
    if len(raw) > 4096:
        raise ValueError("manifest_budget")
    result = json.loads(raw)
    if canonical(result) != canonical(MANIFEST_CONTRACT):
        raise ValueError("manifest_outside_review")
    return result


def urls_for(source: dict) -> tuple[str, str]:
    return (
        f"{HOST}getFile.cfm?type=zip&setid={source['set_id']}&version={source['version']}",
        f"{HOST}getArchivalFile.cfm?archive_id={source['archive_id']}",
    )


class FixedRedirect(urllib.request.HTTPRedirectHandler):
    max_repeats = 1
    max_redirections = 2

    def __init__(self, allowed: tuple[str, str]) -> None:
        self.allowed = allowed

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if newurl not in self.allowed:
            raise ValueError("unapproved_redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(source: dict, work: Path) -> str:
    routes = urls_for(source)
    client = urllib.request.build_opener(urllib.request.ProxyHandler({}), FixedRedirect(routes))
    for url in routes:
        try:
            request = urllib.request.Request(url, headers={"Accept-Encoding": "identity"})
            with client.open(request, timeout=20) as response:
                if response.status != 200 or response.url not in routes:
                    raise ValueError("unexpected_response")
                announced = response.headers.get("Content-Length")
                if announced and not 4 <= int(announced) <= ARCHIVE_LIMIT:
                    raise ValueError("length_budget")
                body = response.read(ARCHIVE_LIMIT + 1)
                if not body.startswith(b"PK\x03\x04") or len(body) > ARCHIVE_LIMIT:
                    raise ValueError("invalid_archive")
            with (work / "archive.zip").open("xb") as target:
                target.write(body)
            return "available"
        except (ValueError, OSError, urllib.error.URLError):
            continue
    return "download_unavailable"


def matches(pat: re.Pattern, value: object) -> bool:
    return isinstance(value, str) and pat.fullmatch(value) is not None


def exact_fields(value: object, keys: set[str]) -> bool:
    return isinstance(value, dict) and set(value) == keys


def positive_int(value: object) -> bool:
    return type(value) is int and 0 < value <= 200_000


def validate_identity(identity: dict, keys: set[str], source: dict) -> None:
    if not (
        exact_fields(identity, keys)
        and identity["set_id"] == source["set_id"]
        and type(identity["version"]) is int and identity["version"] == source["version"]
        and matches(UUID, identity["document"])
        and matches(re.compile(r"[0-9]{8}"), identity["effective"])
        and all(matches(SHA, identity[k]) for k in ("xml_sha256", "zip_sha256"))
    ):
        raise ValueError("identity_schema")


def validate_record(record: dict, keys: set[str]) -> None:
    if not exact_fields(record, keys):
        raise ValueError("record_schema")
    coords = ("table", "section", "text", "table_child", "endpoint_row",
              "row", "cell", "column", "colspan")
    contrast = record["contrast_order"]
    bounds = record["bounds"]
    headers = record["header_evidence"]
    if not (
        all(positive_int(record[k]) for k in coords)
        and record["endpoint"] in ("OS", "PFS", "DFS", "EFS", "RFS", "IDFS", "TTP")
        and (record.get("assessor") is None
             or record["assessor"] == "BICR" and record["endpoint"] == "PFS")
        and matches(SHA, record["caption_sha256"])
        and all(matches(NUMBER, record[k]) for k in ("hr", "ci_lower", "ci_upper"))
        and (record["ci_level"] is None or matches(NUMBER, record["ci_level"]))
        and (record["registry"] is None or matches(re.compile(r"NCT[0-9]{8}"), record["registry"]))
        and record["population"] is None and record["hr_direction"] is None
        and isinstance(headers, list) and len(headers) <= 32
        and all(exact_fields(h, {"column", "colspan", "sha256"})
                and positive_int(h["column"]) and positive_int(h["colspan"])
                and matches(SHA, h["sha256"]) for h in headers)
        and (contrast is None or exact_fields(contrast, {"left_sha256", "right_sha256"})
             and all(matches(SHA, s) for s in contrast.values()))
        and (bounds is None or isinstance(bounds, list) and len(bounds) == 2
             and all(exact_fields(bound, {"column", "cell"})
                     and all(positive_int(v) for v in bound.values()) for bound in bounds))
    ):
        raise ValueError("record_schema")


def candidates(source: dict, folder: Path, extractor) -> list[dict]:
    info = {"type": "source", "id": source["id"], "expected_set": source["set_id"],
            "expected_version": source["version"], "fingerprint": "matched_prior_open_development"}
    path = folder / "archive.zip"
    if not path.is_file():
        return [dict(info, status="unavailable", reason="download_unavailable", count=0)]
    identity = None
    try:
        if path.stat().st_size > ARCHIVE_LIMIT:
            raise ValueError("archive_size_or_type")
        raw = path.read_bytes()
        identity, _ = extractor.archive_identity(raw, source["set_id"], source["version"],
                                                 pins=REPLAY_PINS[source["id"]])
        validate_identity(identity, extractor.IDENTITY_KEYS, source)
        result = extractor.probe(raw, source["set_id"], source["version"],
                                                 pins=REPLAY_PINS[source["id"]])
        if result["identity"] != identity:
            raise ValueError("identity_schema")
        records = result["records"]
        if len(records) > 500:
            raise ValueError("output_budget")
        for record in records:
            validate_record(record, extractor.RECORD_KEYS)
        outputs = [dict(info, status="ok" if records else "abstain",
                        identity=identity, count=len(records))]
        outputs.extend({"type": "candidate", "id": source["id"], "record": rec}
                       for rec in sorted(records, key=canonical))
        if sum(len(canonical(row)) for row in outputs) > PREDICTION_LIMIT // 2:
            raise ValueError("output_budget")
        return outputs
    except (OSError, ValueError, TypeError, KeyError, RuntimeError) as exc:
        reason = str(exc) if type(exc).__name__ in ("Stop", "ValueError") else ""
        refused = dict(info, status="rejected", count=0,
                       reason=reason if reason in SAFE_REASONS else "probe_rejected")
    except Exception:
        refused = dict(info, status="rejected", count=0, reason="probe_rejected")
    if identity is not None:
        try:
            validate_identity(identity, extractor.IDENTITY_KEYS, source)
        except ValueError:
            pass
        else:
            refused["identity"] = identity
    return [refused]


def predict(manifest: dict, work: Path, host_net: str, commit: str) -> None:
    if not (host_net.startswith("net:[") and os.readlink("/proc/self/ns/net") != host_net
            and {name for _, name in socket.if_nameindex()} == {"lo"}
            and not os.environ.get("GITHUB_TOKEN") and os.geteuid() != 0):
        raise SystemExit("network_isolation_failed")
    # Python -I omits the script's directory. Add only the reviewed checkout root;
    # no mutable import path or installed third-party package is accepted.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from scripts import probe_spl_generic as extractor

    rows = []
    for source in manifest["sources"]:
        rows.extend(candidates(source, work / source["id"], extractor))
    fingerprint = hashlib.sha256()
    for row in rows:
        line = canonical(row)
        fingerprint.update(line)
        print("SPL_JSONL " + line.decode("ascii"), end="")
    summary = {"extractor_revision": commit, "evaluation": "OPEN_DEVELOPMENT_REPLAY",
               "archive_reference_run": 50036246723,
               "gold_commitment": manifest["gold_commitment"],
               "rows": len(rows), "sha256": fingerprint.hexdigest(), "isolated": True}
    print("SPL_SUMMARY " + canonical(summary).decode("ascii"), end="")
    if any(r["type"] == "source" and r["status"] in ("unavailable", "rejected") for r in rows):
        raise SystemExit("open_replay_source_unavailable_or_rejected")


if __name__ == "__main__":
    mode, config, work = sys.argv[1:4]
    manifest = read_manifest(Path(config))
    folder = Path(work)
    if mode == "download":
        source = next(s for s in manifest["sources"] if s["id"] == sys.argv[4])
        print("SPL_FETCH", source["id"], fetch(source, folder / source["id"]))
    elif mode == "predict":
        predict(manifest, folder, sys.argv[4], sys.argv[5])
    else:
        raise SystemExit("unknown_command")
