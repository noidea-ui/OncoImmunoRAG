"""Narrow ClinicalTrials.gov structured reference discovery; not evidence attribution."""

from __future__ import annotations

import hashlib
import http.client
import json
import re
import ssl
import time
from datetime import date
from urllib.parse import urlencode

HOST = "clinicaltrials.gov"
ALLOWED_TRIALS = ("NCT04223856", "NCT02632409")
FIELDS = ("NCTId", "ReferencePMID", "ReferenceType", "RetractionPMID", "LastUpdatePostDate")
REFERENCE_TYPES = frozenset({"BACKGROUND", "RESULT", "DERIVED"})
PMID = re.compile(r"[1-9][0-9]{0,8}", re.ASCII)
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", re.ASCII)
MAX_BYTES = 512 * 1024
MAX_REFERENCES = 250
HTTP_TIMEOUT = 12


class DiscoveryError(ValueError):
    """Only raise predefined codes; no raw response text is passed through."""


def _validate_trial(nct: str) -> None:
    if nct not in ALLOWED_TRIALS:
        raise DiscoveryError("trial_not_allowed")


def _pairs(pairs: list) -> dict:
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise DiscoveryError("duplicate_json_key")
        obj[key] = value
    return obj


def _constant(_value: str) -> None:
    raise DiscoveryError("invalid_json_constant")


def _obj(value: object, code: str) -> dict:
    if not isinstance(value, dict):
        raise DiscoveryError(code)
    return value


def _array(value: object, code: str) -> list:
    if not isinstance(value, list):
        raise DiscoveryError(code)
    if len(value) > MAX_REFERENCES:
        raise DiscoveryError("list_budget_exceeded")
    return value


def _pmid(value: object) -> str | None:
    return value if isinstance(value, str) and PMID.fullmatch(value) else None


def _date(value: object) -> str | None:
    if not isinstance(value, str) or not DATE.fullmatch(value):
        return None
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        return None


def parse_record(nct: str, raw: bytes) -> dict:
    """Parse only the documented fields. A PMID is a registry pointer, not evidence."""
    _validate_trial(nct)
    if len(raw) > MAX_BYTES:
        raise DiscoveryError("response_size_exceeded")
    try:
        root = json.loads(raw.decode("utf-8"), object_pairs_hook=_pairs, parse_constant=_constant)
    except (UnicodeError, json.JSONDecodeError, RecursionError, OverflowError):
        raise DiscoveryError("invalid_json") from None
    except ValueError as exc:
        if isinstance(exc, DiscoveryError):
            raise
        raise DiscoveryError("invalid_json") from None

    protocol = _obj(_obj(root, "bad_root").get("protocolSection"), "bad_protocol")
    ident = _obj(protocol.get("identificationModule"), "bad_identification")
    if ident.get("nctId") != nct:
        raise DiscoveryError("registry_identity_mismatch")
    status = _obj(protocol.get("statusModule", {}), "bad_status_module")
    updated = _date(_obj(status.get("lastUpdatePostDateStruct", {}), "bad_update_date").get("date"))
    references = _obj(protocol.get("referencesModule", {}), "bad_reference_module")
    refs = _array(references.get("references", []), "bad_reference_list")

    candidates: dict[str, dict] = {}
    no_pmid = invalid_reference = repeats = invalid_types = malformed_retractions = 0
    for value in refs:
        if not isinstance(value, dict):
            invalid_reference += 1
            continue
        if "pmid" not in value:
            no_pmid += 1
            continue
        pid = _pmid(value["pmid"])
        if pid is None:
            invalid_reference += 1
            continue
        role = value.get("type")
        if not isinstance(role, str) or role not in REFERENCE_TYPES:
            if "type" in value:
                invalid_types += 1
            role = None

        if pid in candidates:
            repeats += 1
        ref = candidates.setdefault(
            pid, {"types": set(), "retraction_entry_returned": False, "retraction_pmids": set()}
        )
        if role is not None:
            ref["types"].add(role)
        retractions = value.get("retractions", [])
        if not isinstance(retractions, list) or len(retractions) > MAX_REFERENCES:
            malformed_retractions += 1
            ref["retraction_entry_returned"] = True
            continue
        if retractions:
            ref["retraction_entry_returned"] = True
        for retraction in retractions:
            if not isinstance(retraction, dict):
                malformed_retractions += 1
                continue
            if "pmid" in retraction:
                rid = _pmid(retraction["pmid"])
                if rid is None:
                    malformed_retractions += 1
                else:
                    ref["retraction_pmids"].add(rid)

    found = [
        {
            "pmid": pid,
            "pubmed_url": f"https://pubmed.ncbi.nlm.nih.gov/{pid}/",
            "types": sorted(ref["types"]),
            "registry_retraction_entry_returned": ref["retraction_entry_returned"],
            "registry_retraction_pmids": sorted(ref["retraction_pmids"], key=int),
        }
        for pid, ref in sorted(candidates.items(), key=lambda item: int(item[0]))
    ]
    partial = not updated or invalid_reference or invalid_types or malformed_retractions
    return {
        "nct": nct,
        "registry_url": f"https://{HOST}/study/{nct}",
        "last_update_posted": updated,
        "response_sha256": hashlib.sha256(raw).hexdigest(),
        "status": "partial" if partial else ("ok" if found else "empty"),
        "references_returned": len(refs),
        "references_without_pmid": no_pmid,
        "invalid_reference_rows": invalid_reference,
        "invalid_type_rows": invalid_types,
        "malformed_retraction_entries": malformed_retractions,
        "repeated_pmid_rows": repeats,
        "candidates": found,
    }


def _api_path(nct: str) -> str:
    _validate_trial(nct)
    return f"/api/v2/studies/{nct}?" + urlencode({"fields": ",".join(FIELDS)})


class RegistryClient:
    """One bounded request per allowlisted study; no redirects, retries, or arbitrary hosts."""

    def __init__(self) -> None:
        self._last_request = None
        self._attempted: set[str] = set()

    def fetch(self, nct: str) -> bytes:
        path = _api_path(nct)
        if nct in self._attempted:
            raise DiscoveryError("repeat_request_blocked")
        self._attempted.add(nct)
        if self._last_request is not None:
            time.sleep(max(0.0, 1.05 - (time.monotonic() - self._last_request)))
        self._last_request = time.monotonic()
        client = http.client.HTTPSConnection(HOST, timeout=HTTP_TIMEOUT,
                                             context=ssl.create_default_context())
        try:
            client.request("GET", path, headers={"Accept": "application/json",
                                                 "Accept-Encoding": "identity",
                                                 "User-Agent": "OncoEvidence-registry-reference-pilot/1.0"})
            with client.getresponse() as response:
                if response.status != 200:  # no redirect is interpreted or followed
                    raise DiscoveryError("http_status_not_ok")
                if response.headers.get_content_type() != "application/json":
                    raise DiscoveryError("unexpected_content_type")
                if response.headers.get("Content-Encoding", "identity").lower() != "identity":
                    raise DiscoveryError("encoded_response_not_supported")
                declared = response.headers.get("Content-Length")
                if declared is not None:
                    if not re.fullmatch(r"[0-9]{1,9}", declared, re.ASCII) or int(declared) > MAX_BYTES:
                        raise DiscoveryError("response_size_exceeded")
                raw = response.read(MAX_BYTES + 1)
                if len(raw) > MAX_BYTES:
                    raise DiscoveryError("response_size_exceeded")
                if declared is not None and len(raw) != int(declared):
                    raise DiscoveryError("response_length_mismatch")
                return raw
        except (OSError, http.client.HTTPException):
            raise DiscoveryError("transport_failed") from None
        finally:
            client.close()


def discover(nct: str, client: RegistryClient) -> dict:
    """Convert failures to a distinct machine status, never an empty success."""
    _validate_trial(nct)
    try:
        return parse_record(nct, client.fetch(nct))
    except DiscoveryError as exc:
        return {"nct": nct, "status": "failed", "error": str(exc), "candidates": []}
