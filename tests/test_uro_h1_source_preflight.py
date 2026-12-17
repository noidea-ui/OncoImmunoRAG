import json
import os
import pathlib
import socket
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / "experiments"))
import uro_h1_source_preflight as m


def batch():
    return {"hitCount": 4, "resultList": {"result": [
        {"id": i, "pmid": i, "source": "MED", "doi": f"10.1234/only-meta-{n}",
         "pmcid": m.PMCIDS[n] if n < 2 else None,
         "firstPublicationDate": ["2016-05-12", "2017-11-02", "2019-08-03", "2024-07-14"][n],
         "pubType": "journal article", "title": "NEVER OUTPUT THIS TITLE"}
        for n, i in enumerate(m.PMIDS)
    ]}}


def listing(pmcid, versions=(1,), truncated="false"):
    dirs = "".join(f"<CommonPrefixes><Prefix>{pmcid}.{v}/</Prefix></CommonPrefixes>" for v in versions)
    return (f'<ListBucketResult xmlns="{m.S3_NS[1:-1]}"><Name>pmc-oa-opendata</Name>'
            f'<Prefix>{pmcid}.</Prefix><Delimiter>/</Delimiter><KeyCount>{len(versions)}</KeyCount>'
            f'<IsTruncated>{truncated}</IsTruncated>{dirs}</ListBucketResult>').encode()


def metadata(idx=0, **overrides):
    record = {"pmid": m.PMIDS[idx], "pmcid": m.PMCIDS[idx], "version": "1",
              "doi": f"10.1234/only-meta-{idx}", "is_pmc_openaccess": "yes", "is_manuscript": "no",
              "is_retracted": "no", "license_code": "CC BY", "xml_url": "NEVER FOLLOW OR OUTPUT",
              "title": "NEVER OUTPUT THIS TITLE"}
    return json.dumps(record | overrides).encode()


class MetadataTests(unittest.TestCase):
    def setUp(self):
        self.raw = batch()
        self.refs = m.europe_rows(json.dumps(self.raw).encode())

    def test_require_exact_batch_and_no_title(self):
        self.assertEqual(list(self.refs), list(m.PMIDS))
        self.assertNotIn("NEVER", str(self.refs))
        for mutate in (
            lambda v: v.update(hitCount=5),
            lambda v: v["resultList"]["result"][0].update(source="PMC"),
            lambda v: v["resultList"]["result"][0].update(firstPublicationDate="2024-02-31"),
            lambda v: v["resultList"]["result"][0].update(id=m.PMIDS[1]),
        ):
            data = batch()
            mutate(data)
            with self.assertRaises(m.Rejected):
                m.europe_rows(json.dumps(data).encode())

    def test_s3_allow_only_single_complete_numerical_version(self):
        p = m.PMCIDS[0]
        self.assertEqual(m.pmc_version(listing(p, (21,)), p), 21)
        for data in (listing(p, ()), listing(p, (2, 1)), listing(p, truncated="true"),
                     listing(m.PMCIDS[1]), listing(p, ("01",)), b"<!DOCTYPE attack>"):
            with self.assertRaises(m.Rejected):
                m.pmc_version(data, p)

    def test_pmc_document_joins_identity_across_metadata_sources(self):
        p = m.PMCIDS[0]
        row = m.article_meta(metadata(), p, 1, self.refs)
        self.assertEqual(row["status"], "license_metadata_candidate_review_terms_before_use")
        for edits in ({"pmid": m.PMIDS[1]}, {"pmcid": m.PMCIDS[1]}, {"version": "2"},
                      {"doi": "10.9999/not-same"}, {"version": True}):
            with self.assertRaises(m.Rejected):
                m.article_meta(metadata(**edits), p, 1, self.refs)

    def test_explicit_retracted_overrides_license_and_no_positive_claim_from_lite(self):
        p = m.PMCIDS[0]
        self.assertEqual(self.refs[m.PMIDS[0]]["retraction"], "not_assessed_from_lite")
        self.assertEqual(m.article_meta(metadata(is_retracted="yes"), p, 1, self.refs)["status"],
                         "not_eligible_retraction_signal")
        self.refs[m.PMIDS[0]]["retraction"] = "explicit_signal"
        self.assertEqual(m.article_meta(metadata(), p, 1, self.refs)["status"], "not_eligible_retraction_signal")

    def test_unlicensed_missing_and_manuscript_decisions_are_not_full_text_permission(self):
        p = m.PMCIDS[0]
        for edits, status in (
            ({"license_code": "copyright"}, "unchecked_full_text_rights"),
            ({"is_retracted": ""}, "unchecked_version_status_or_cross_identity"),
            ({"license_code": "CC-BY-NC-ND"}, "license_restrictions_review_before_use"),
        ):
            self.assertEqual(m.article_meta(metadata(**edits), p, 1, self.refs)["status"], status)
        ms = m.article_meta(metadata(1, license_code="TDM", is_pmc_openaccess="no", is_manuscript="yes"),
                            m.PMCIDS[1], 1, self.refs)
        self.assertEqual(ms["status"], "tdm_only_review_terms_no_redistribution_assumed")
        self.assertEqual(ms["expected_nihms_id_check"], "unchecked_not_exposed")
        ms = m.article_meta(metadata(1, nihmsid="NIHMS1604787"), m.PMCIDS[1], 1, self.refs)
        self.assertEqual(ms["expected_nihms_id_check"], "matched")

    def test_empty_or_ambiguous_never_requests_json_for_that_pmcid(self):
        p, q = m.PMCIDS
        calls = []

        def send(kind, pmcid=None, version=None):
            calls.append((kind, pmcid, version))
            if kind == "europe":
                return json.dumps(batch()).encode()
            if kind == "list":
                return listing(pmcid, (1, 2) if pmcid == p else (1,))
            return metadata(1)

        result = m.run(send)
        self.assertEqual(calls, [("europe", None, None), ("list", p, None), ("list", q, None), ("metadata", q, 1)])
        self.assertEqual(result["pmc_versions"][0]["status"], "unchecked_ambiguous_version")
        self.assertNotIn("NEVER", json.dumps(result))

    def test_blocked_batch_aborts_downstream(self):
        def send(purpose):
            self.assertEqual(purpose, "europe")
            raise m.Rejected("unchecked_http_403")
        self.assertEqual([x["status"] for x in m.run(send)["pmc_versions"]],
                         ["unchecked_no_bibliographic_batch"] * 2)

    def test_transport_refuses_guessed_paths_retries_redirects_and_guessed_ids(self):
        t = m.ApprovedTransport()
        with patch.object(m.http.client, "HTTPSConnection") as https:
            response = https.return_value.getresponse.return_value
            response.status = 302
            with self.assertRaisesRegex(m.Rejected, "unchecked_http_302"):
                t("europe")
            self.assertEqual(https.call_count, 1)
            https.return_value.request.assert_called_once_with(
                "GET", m.EU_PATH, headers={"Accept-Encoding": "identity", "Connection": "close"})
            response.read.assert_not_called()
            for args in (("europe",), ("list", "PMC1"), ("metadata", m.PMCIDS[0], 1),
                         ("fullTextXML", m.PMCIDS[0], 1)):
                with self.assertRaises(m.Rejected):
                    t(*args)
            self.assertEqual(https.call_count, 1)
        self.assertEqual(m.pmc_json_path(m.PMCIDS[1], 7), "/metadata/PMC8166422.7.json")
        q = m.pmc_list_path(m.PMCIDS[1])
        self.assertIn("prefix=PMC8166422.", q)
        self.assertIn("max-keys=5", q)

    def test_duplicate_json_and_nontrivial_unknown_values_are_not_returned(self):
        with self.assertRaisesRegex(m.Rejected, "unchecked_duplicate_field"):
            m.strict_json(b'{"pmcid": "PMC000000", "pmcid": "PMC111111"}')
        row = m.article_meta(metadata(license_code="UNVALIDATED STUFF"), m.PMCIDS[0], 1, self.refs)
        self.assertIsNone(row["license_code"])


if __name__ == "__main__":
    if os.environ.get("URO_TEST_HOST_NET"):
        assert os.getuid() != 0
        assert os.readlink("/proc/self/ns/net") != os.environ["URO_TEST_HOST_NET"]
        assert {name for _, name in socket.if_nameindex()} == {"lo"}
    unittest.main()
