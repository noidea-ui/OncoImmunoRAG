"""Synthetic fixtures only. No labels or downloads."""

import io
import unittest
import zipfile

from scripts import fetch_spl_archive as fetch
from scripts import probe_spl_structure as p

TITLE = "<paragraph>Table 33: Efficacy Results from IMpower133</paragraph>"
TABLE = """<table><thead><tr><th/><th>TECENTRIQ with Carboplatin and Etoposide</th>
<th>Placebo with Carboplatin and Etoposide</th></tr></thead><tbody>
<tr><td>OS</td><td>N=12</td><td>N=14</td></tr>
<tr><td>Hazard Ratio<footnote ID="a">dummy</footnote></td><td colspan="2">0.13</td></tr>
<tr><td>PFS</td><td>N=12</td><td>N=14</td></tr>
<tr><td>HR<footnoteRef IDREF="a"/></td><td colspan="2">0.54</td></tr>
</tbody></table>"""
XML = f"""<?xml-stylesheet type="text/xsl" href="ignored.xsl"?>
<document xmlns="urn:hl7-org:v3"><id root="fe768160-a062-4d6e-920b-f2aa45942c21"/>
<setId root="{p.SET}"/><effectiveTime value="20200101"/><versionNumber value="46"/>
<section><text>{TITLE}{TABLE}<paragraph>Table 34: Other</paragraph>
{TABLE.replace('0.13', '0.99').replace('"a"', '"b"')}</text></section></document>"""


def archive(*names: str) -> bytes:
    raw = io.BytesIO()
    with zipfile.ZipFile(raw, "w", zipfile.ZIP_DEFLATED) as z:
        for name in names:
            z.writestr(name, XML)
    return raw.getvalue()


class Synthetic(unittest.TestCase):
    def test_identity_geometry_and_neighbor(self):
        root = p.parse(p.xml_member(archive("file.xml", "unread.png")))
        self.assertEqual(p.metadata(root)["version"], 46)
        result = p.probe(root)
        self.assertEqual(result["arm_n"]["OS"], [12, 14])
        self.assertEqual(result["rows"]["OS"]["scalar"], "0.13")
        self.assertEqual(result["rows"]["PFS"]["colspan"], "2")
        self.assertEqual([r["kind"] for r in result["notes"]], ["inline", "ref"])

    def test_doctype_and_budget(self):
        for raw in (b'<!DOCTYPE d [<!ENTITY x SYSTEM "file:///x">]><d>&x;</d>',
                    b"<!DOCTYPE d><d/>", b"<a>" * 97 + b"</a>" * 97,
                    b" " * (8 * p.MIB + 1)):
            with self.assertRaises(p.Stop):
                p.parse(raw)

    def test_version_set_namespace_and_date(self):
        for before, after in [('value="46"', 'value="47"'), (p.SET, "x"),
                              ("urn:hl7-org:v3", "x"), ("20200101", "20200231"),
                              ("fe768160", "invalid")]:
            with self.assertRaises(ValueError):
                p.metadata(p.parse(XML.replace(before, after).encode()))

    def test_paths_and_extra_members(self):
        for names in [("../x.xml",), ("x.xml", "x.exe"), ("x.xml", "X.XML"),
                      ("a.xml", "b.xml"), ("a.jpg",), (r"dir\x.xml",)]:
            with self.assertRaises(p.Stop):
                p.xml_member(archive(*names))

    def test_wrong_table_or_owner(self):
        for before, after in [(TITLE, ""), ("Table 34", "Table 33"),
                              ("IMpower133", "IMpower133x"), ("Placebo", "Other"),
                              ("PFS", "OS"), ('colspan="2"', ""), ('colspan="2"', 'colspan="1"'),
                              ('colspan="2"', 'rowspan="2" colspan="2"'),
                              ('<td colspan="2">', '<td/><td colspan="2">')]:
            with self.assertRaises(p.Stop):
                p.probe(p.parse(XML.replace(before, after, 1).encode()))

    def test_orphan_cross_table_duplicate_ids(self):
        for before, after in [('IDREF="a"', 'IDREF="b"'), ('IDREF="a"', 'IDREF="c"'),
                              ('ID="b"', 'ID="a"'), ("<th/>", '<th ID="a"/>'),
                              ('IDREF="a"', ""), ('ID="a"', "")]:
            with self.assertRaises(p.Stop):
                p.probe(p.parse(XML.replace(before, after, 1).encode()))

    def test_anonymous_inline_is_never_a_reference(self):
        data = XML.replace("0.13", "0.13<footnote>other</footnote>", 1)
        notes = p.probe(p.parse(data.encode()))["notes"]
        self.assertEqual(notes[1]["kind"], "inline_no_id")
        self.assertNotIn("target", notes[1])
        self.assertEqual(notes[2]["target"], notes[0]["pos"])

    def test_duplicate_ref_in_one_cell(self):
        ref = '<footnoteRef IDREF="a"/>'
        with self.assertRaises(p.Stop):
            p.probe(p.parse(XML.replace(ref, ref + ref).encode()))

    def test_endpoint_note_separator_only(self):
        value = ('Progression-Free Survival<footnote ID="p">one</footnote>,'
                 '<footnote ID="q">two</footnote>')
        data = XML.replace("PFS", value, 1)
        self.assertEqual(p.probe(p.parse(data.encode()))["rows"]["PFS"]["scalar"], "0.54")
        styled = value.replace(",", "<content>,</content>")
        self.assertIn("PFS", p.probe(p.parse(XML.replace("PFS", styled, 1).encode()))["rows"])
        for label in ("PFS,", value.replace(",", "<content>subgroup</content>")):
            with self.assertRaises(p.Stop):
                p.probe(p.parse(XML.replace("PFS", label, 1).encode()))

    def test_unapproved_redirect(self):
        for url in (fetch.HOST + "latest", fetch.URLS[0] + "&new=1", "http://example.org"):
            with self.assertRaises(ValueError):
                fetch.FixedRedirect().redirect_request(None, None, 302, "", {}, url)
