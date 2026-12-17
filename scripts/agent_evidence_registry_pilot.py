"""Run a synthetic smoke test or the fixed, two-study GitHub pilot."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

from evidence_registry_discovery import ALLOWED_TRIALS, RegistryClient, discover, parse_record

FIXTURE = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "evidence_registry_pilot.json"


def main() -> int:
    arg = argparse.ArgumentParser(description=__doc__)
    arg.add_argument("--live", action="store_true", help="Run the official two-study pilot in GitHub Actions")
    args = arg.parse_args()
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    if tuple(x["nct"] for x in fixture["known_publication_observations"]) != ALLOWED_TRIALS:
        raise ValueError("fixture_study_set_mismatch")

    if args.live:
        client = RegistryClient()
        rows = [discover(nct, client) for nct in ALLOWED_TRIALS]
        observations = []
        for prior, row in zip(fixture["known_publication_observations"], rows, strict=True):
            hit = next((r for r in row["candidates"] if r["pmid"] == prior["pmid"]), None)
            state = "unavailable" if row["status"] in {"failed", "partial"} else ("present" if hit else "not_listed")
            observations.append({"nct": row["nct"], "pmid": prior["pmid"], "observed": state})
        result = {
            "scope": "registry_reference_discovery_only",
            "mode": "live",
            "retrieved_at_utc": datetime.now(UTC).isoformat(),
            "official_endpoint": "https://clinicaltrials.gov/api/v2/studies/{nctId}",
            "studies": rows,
            "known_publication_presence_only": observations,
            "candidate_recall": None,  # no independent registry-reference coverage denominator
        }
        print("EVIDENCE_REGISTRY_PILOT " + json.dumps(result, sort_keys=True))
        return int(any(row["status"] in {"failed", "partial"} for row in rows))

    defaults = fixture["offline_smoke"]
    expected = defaults["expected_pmids"]
    row = parse_record(defaults["nct"], json.dumps(defaults["response"]).encode())
    actual = [r["pmid"] for r in row["candidates"]]
    if row["status"] != "ok" or actual != expected:
        print("EVIDENCE_REGISTRY_PILOT " + json.dumps({"mode": "synthetic", "status": "failed"}))
        return 1
    print("EVIDENCE_REGISTRY_PILOT " + json.dumps({
        "mode": "synthetic", "status": "ok", "candidate_count": len(actual),
        "live_network_used": False,
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
