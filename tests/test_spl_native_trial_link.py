"""Synthetic native anchors, rejection boundaries and nonmutating sidecar contract."""

import copy
import unittest

from scripts import spl_native_trial_link as link
from scripts import probe_spl_generic as archive

CAP = "Table 20 Efficacy Results - SAMPLE-2 (Investigator Assessment)"
ROW = "<table><caption>" + CAP + "</caption></table>"
A = "<paragraph>SAMPLE-2 (NCT11111111) was a study.</paragraph>"
R = "<paragraph>Results appear in Table 20.</paragraph>"


def native(data: str):
    root = archive.parse(('<document xmlns="urn:hl7-org:v3"><section><text>' + data
                          + '</text></section></document>').encode())
    return link._bind(root, {"set_id": "only-a-test"})


class NativeLinks(unittest.TestCase):
    def test_exact_name_native_reference_and_raw_geometry(self):
        out = native(A + R + ROW)
        one = out["tables"][0]
        self.assertEqual(one["status"], "linked")
        self.assertEqual(one["native_registry"], "NCT11111111")
        self.assertEqual((one["table"], one["section"], one["text"], one["table_child"]), (1, 1, 1, 3))
        self.assertEqual((one["anchor_child"], one["reference_child"]), (1, 2))

    def test_no_table_reference_from_lookalike_or_prefix(self):
        for r in (R.replace("20", "20A"), R.replace("20", "200"),
                  R.replace("20", "020"), R.replace("Table", "Pretable"),
                  R.replace("20", "20 and Table 20"), R.replace("20", "20 and Table 22"),
                  '<paragraph><footnote>Table 20</footnote>Nothing here.</paragraph>'):
            with self.subTest(r=r):
                self.assertEqual(native(A + r + ROW)["tables"][0]["status"], "abstain")

    def test_other_registry_heading_external_reference_and_size(self):
        for m in (
            "<paragraph>OTHER-3 (NCT22222222) was a study.</paragraph>",
            "<paragraph>OTHER-3 demonstrated an effect.</paragraph>",
            "<paragraph>SAMPLE-2 (NCT11111111) was a study.</paragraph>",
            "<paragraph>Efficacy was evaluated in an unrelated trial.</paragraph>",
            "<title>Other study</title>", "<table/>",
            '<paragraph><linkHtml href="https://example.org">Table 20</linkHtml></paragraph>',
            '<paragraph/> ' * 8,
        ):
            with self.subTest(boundary=m):
                self.assertEqual(native(A + m + R + ROW)["tables"][-1]["status"], "abstain")
        no_local = '<paragraph><footnote>SAMPLE-2 (NCT11111111)</footnote></paragraph>'
        self.assertEqual(native(no_local + R + ROW)["tables"][0]["status"], "abstain")
        self.assertEqual(native(R + ROW.replace("</table>", "<tbody><tr><td>"
                         "SAMPLE-2 (NCT11111111)</td></tr></tbody></table>"))["tables"][0]["status"],
                         "abstain")
        self.assertEqual(native(A + "</text><text>" + R + ROW)["tables"][0]["status"], "abstain")

    def test_caption_grammar_and_duplicates(self):
        for cap in (CAP.replace("Efficacy Results", "Exploratory Association"),
                    CAP.replace("SAMPLE-2", "OTHER-1"), CAP.replace("Table 20", "Table 30"),
                    CAP.replace("SAMPLE-2", "SAMPLE-2 then OTHER-1")):
            self.assertEqual(native(A + R + ROW.replace(CAP, cap))["tables"][0]["status"], "abstain")
        self.assertTrue(all(x["status"] == "abstain" for x in native(A+R+ROW+A+R+ROW)["tables"]))

    def test_links_require_exact_identity_locator_and_caption(self):
        s = native(A + R + ROW)
        record = {k: s["tables"][0][k] for k in link.LOCATOR}
        record.update(hr="0.45", registry=None, row=2, cell=2, column=2, colspan=2)
        parsed = dict(identity={"set_id": "only-a-test"}, records=[record])
        expected = copy.deepcopy(parsed)
        got = link.attach(parsed, s)
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0]["native_registry"], "NCT11111111")
        self.assertEqual(parsed, expected)
        for key in ("table", "section", "text", "table_child", "caption_sha256"):
            self.assertEqual(link.attach(dict(parsed, records=[dict(record, **{key: -1})]), s), [])
        self.assertEqual(link.attach(dict(parsed, identity={"set_id": "foreign"}), s), [])

    def test_explicit_native_caption_variants(self):
        for cap in (
            "Table 20: Summary of Efficacy Results in SAMPLE-2",
            "Table 20. Efficacy Results from SAMPLE-2 (Intent-to-Treat Population)",
            "Table 20: Summary of Efficacy Results in SAMPLE-2 (Intent-to-Treat Analysis)",
            "Table 20. Radiographic Progression-free Survival of Patients in SAMPLE-2",
        ):
            with self.subTest(cap=cap):
                row = ROW.replace(CAP, cap)
                item = native(A + R + row)["tables"][0]
                self.assertEqual(item["status"], "linked")
                self.assertEqual(item["native_registry"], "NCT11111111")
                for bad in (R.replace("20", "20A"), R.replace("20", "21"),
                            R + R, R.replace("20", "20 and Table 21")):
                    self.assertEqual(native(A + bad + row)["tables"][0]["status"], "abstain")
                self.assertEqual(native(A + A + R + row)["tables"][0]["status"], "abstain")
                self.assertEqual(native(A.replace("SAMPLE-2", "FOREIGN-2") + R + row)["tables"][0]["status"],
                                 "abstain")
                self.assertEqual(native(A + R + row + A + R + row)["tables"][1]["status"], "abstain")

    def test_native_variants_never_strip_or_accept_extra_caption_text(self):
        for cap in (
            "Table 20 Summary of Efficacy Results in SAMPLE-2",
            "Table 20: Summary of Efficacy Results in SAMPLE-2 (Subgroup Analysis)",
            "Table 20: Efficacy Results in SAMPLE-2 and FOREIGN-2",
            "Table 20: Radiographic Progression-free Survival of Patients in SAMPLE-2 Results",
            "Table 20: Radiographic Progression-free Survival of Patients in SAMPLE-2 (Intent-to-Treat Analysis)",
            "Table 20: Efficacy Results in SAMPLE-2.",
            "Table 20: Summary of Efficacy Results in SAMPLE-2/FOREIGN",
        ):
            with self.subTest(cap=cap):
                self.assertEqual(native(A + R + ROW.replace(CAP, cap))["tables"][0]["reason"],
                                 "unapproved_caption_grammar")
