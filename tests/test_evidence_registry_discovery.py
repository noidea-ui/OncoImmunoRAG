from __future__ import annotations

import json
import unittest
from copy import deepcopy
from email.message import Message
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from scripts import evidence_registry_discovery as registry

FIXTURE = Path(__file__).parent / "fixtures" / "evidence_registry_pilot.json"
EXAMPLE = json.loads(FIXTURE.read_text(encoding="utf-8"))["offline_smoke"]
NCT = EXAMPLE["nct"]


def blob(value: dict) -> bytes:
    return json.dumps(value).encode()


class RegistryRecords(unittest.TestCase):
    def setUp(self):
        self.payload = deepcopy(EXAMPLE["response"])
        self.protocol = self.payload["protocolSection"]

    def parse(self):
        return registry.parse_record(NCT, blob(self.payload))

    def test_deduplicates_unions_types_keeps_reported_retraction(self):
        result = self.parse()
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["last_update_posted"], "2020-02-29")
        self.assertEqual(result["repeated_pmid_rows"], 1)
        self.assertEqual(result["references_without_pmid"], 1)
        core = result["candidates"][0]
        self.assertEqual(core["types"], ["DERIVED", "RESULT"])
        self.assertTrue(core["registry_retraction_entry_returned"])
        self.assertEqual(core["registry_retraction_pmids"], ["990000004"])
        self.assertNotIn("Synthetic", json.dumps(result))

    def test_explicit_empty_is_not_failure(self):
        self.protocol.pop("referencesModule")
        self.assertEqual(self.parse()["status"], "empty")

    def test_valid_non_pmid_reference_is_counted_not_invented(self):
        self.protocol["referencesModule"]["references"] = [{"type": "RESULT", "citation": "synthetic"}]
        result = self.parse()
        self.assertEqual(result["status"], "empty")
        self.assertEqual(result["references_without_pmid"], 1)
        self.assertEqual(result["candidates"], [])

    def test_identity_mismatch_fails(self):
        self.protocol["identificationModule"]["nctId"] = registry.ALLOWED_TRIALS[1]
        with self.assertRaisesRegex(registry.DiscoveryError, "registry_identity_mismatch"):
            self.parse()

    def test_partial_does_not_promote_wrongly_typed_rows(self):
        self.protocol["statusModule"]["lastUpdatePostDateStruct"]["date"] = "2021-02-29"
        self.protocol["referencesModule"]["references"].extend([
            {"pmid": 123, "type": "RESULT"},
            {"pmid": "900000003", "type": ["RESULT"]},
            {"pmid": "900000004", "retractions": "malformed"},
        ])
        result = self.parse()
        self.assertEqual(result["status"], "partial")
        self.assertIsNone(result["last_update_posted"])
        self.assertEqual(result["invalid_reference_rows"], 1)
        self.assertEqual(result["invalid_type_rows"], 1)
        self.assertEqual(result["malformed_retraction_entries"], 1)
        self.assertEqual(result["candidates"][0]["types"], [])
        self.assertTrue(result["candidates"][1]["registry_retraction_entry_returned"])

    def test_result_body_links_do_not_enter_protocol_candidates(self):
        self.payload["resultsSection"] = {"pmid": "1234567", "references": [{"pmid": "1234567"}]}
        self.assertNotIn("1234567", [x["pmid"] for x in self.parse()["candidates"]])

    def test_malformed_shape_fails(self):
        self.protocol["referencesModule"]["references"] = {}
        with self.assertRaisesRegex(registry.DiscoveryError, "bad_reference_list"):
            self.parse()

    def test_duplicate_json_keys_and_non_json_are_not_empty(self):
        for raw, code in ((b'{"k":true,"k":false}', "duplicate_json_key"),
                          (b'{"k":NaN}', "invalid_json_constant"),
                          (b'<!DOCTYPE html>', "invalid_json")):
            with self.subTest(raw=raw):
                with self.assertRaisesRegex(registry.DiscoveryError, code):
                    registry.parse_record(NCT, raw)

    def test_transport_failure_is_distinct(self):
        client = Mock()
        client.fetch.side_effect = registry.DiscoveryError("transport_failed")
        self.assertEqual(registry.discover(NCT, client)["status"], "failed")

    def test_no_arbitrary_nct_or_queries_before_io(self):
        with patch.object(registry.http.client, "HTTPSConnection") as connector:
            for nct in ("NCT00000000", NCT + "?x=private", NCT.lower()):
                with self.subTest(nct=nct):
                    with self.assertRaisesRegex(registry.DiscoveryError, "trial_not_allowed"):
                        registry.RegistryClient().fetch(nct)
            connector.assert_not_called()


class RegistryTransport(unittest.TestCase):
    def mock_connection(self, connect, *, status=200, declared=None, content_type="application/json"):
        client = connect.return_value
        response = client.getresponse.return_value.__enter__.return_value
        response.status = status
        response.headers = Message()
        response.headers["Content-Type"] = content_type
        if declared is not None:
            response.headers["Content-Length"] = declared
        response.read.return_value = b"{}"
        return client, response

    @patch.object(registry.http.client, "HTTPSConnection")
    def test_only_exact_minimal_official_request(self, connect):
        client, response = self.mock_connection(connect)
        lane = registry.RegistryClient()
        self.assertEqual(lane.fetch(NCT), b"{}")
        connect.assert_called_once()
        self.assertEqual(connect.call_args.args, (registry.HOST,))
        self.assertEqual(connect.call_args.kwargs["timeout"], registry.HTTP_TIMEOUT)
        verb, route = client.request.call_args.args
        self.assertEqual(verb, "GET")
        parts = urlsplit(route)
        self.assertEqual(parts.path, "/api/v2/studies/" + NCT)
        self.assertEqual(parse_qs(parts.query), {"fields": [",".join(registry.FIELDS)]})
        response.read.assert_called_once_with(registry.MAX_BYTES + 1)
        client.close.assert_called_once()
        with self.assertRaisesRegex(registry.DiscoveryError, "repeat_request_blocked"):
            lane.fetch(NCT)

    @patch.object(registry.http.client, "HTTPSConnection")
    def test_rejects_redirect_without_following_or_reading(self, connect):
        client, response = self.mock_connection(connect, status=301)
        response.headers["Location"] = "https://example.invalid/"
        with self.assertRaisesRegex(registry.DiscoveryError, "http_status_not_ok"):
            registry.RegistryClient().fetch(NCT)
        response.read.assert_not_called()
        connect.assert_called_once()
        client.close.assert_called_once()

    @patch.object(registry.http.client, "HTTPSConnection")
    def test_size_cap_before_payload_is_read(self, connect):
        client, response = self.mock_connection(connect, declared=str(registry.MAX_BYTES + 1))
        with self.assertRaisesRegex(registry.DiscoveryError, "response_size_exceeded"):
            registry.RegistryClient().fetch(NCT)
        response.read.assert_not_called()
        client.close.assert_called_once()
