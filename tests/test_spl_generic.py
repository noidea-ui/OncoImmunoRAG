"""Pure synthetic fixtures; no held-out labels, network, models or applications."""

import copy
import io
import unittest
import zipfile

from scripts import probe_spl_generic as g

SET = "0cb69e5e-d49d-4673-8d17-9705f1d86cb2"
DOC = "314d907c-9662-4100-a24b-b8533af8cbf9"
GUID = "ebfdabe5-ba06-4994-88f0-98cd8d3e2ec9"
HEAD = '<thead><tr><th/><th>Blue group</th><th>Red group</th></tr></thead>'
BODY = """<tbody>
<tr><th>Event-Free Survival</th><td>r</td><td>z</td></tr>
<tr><td>Median</td><td>9</td><td>8</td></tr>
<tr><td>Hazard ratio (90% CI)</td><td colspan="2">0.42 (0.21, 0.84)</td></tr>
</tbody>"""
TABLE = '<table><caption>Test table, NCT11111111</caption>' + HEAD + BODY + '</table>'


def document(contents: str = TABLE, *, set_id: str = SET, doc: str = DOC,
             version: int = 17) -> str:
    return (f'<document xmlns="urn:hl7-org:v3"><id root="{doc}"/>'
            f'<setId root="{set_id}"/><versionNumber value="{version}"/>'
            f'<effectiveTime value="20230228"/><section><text>{contents}</text></section>'
            '</document>')


def zip_document(xml: str, name: str = "source.xml") -> bytes:
    f = io.BytesIO()
    with zipfile.ZipFile(f, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(name, xml)
    return f.getvalue()


def extract(content: str = TABLE) -> dict:
    return g.probe(zip_document(document(content)), SET, 17)


def evidence(result: dict) -> dict:
    return result["records"][0]


class Generic(unittest.TestCase):
    def test_row_banded_hr_and_document(self):
        result = extract()
        self.assertEqual(result["identity"]["document"], DOC)
        r = evidence(result)
        self.assertEqual((r["table"], r["section"], r["text"], r["table_child"]), (1, 1, 1, 1))
        self.assertEqual((r["endpoint"], r["endpoint_row"], r["row"]), ("EFS", 1, 3))
        self.assertEqual((r["cell"], r["column"], r["colspan"]), (2, 2, 2))
        self.assertEqual((r["hr"], r["ci_lower"], r["ci_upper"]), ("0.42", "0.21", "0.84"))
        self.assertEqual(r["ci_level"], "90")
        self.assertEqual(r["registry"], "NCT11111111")
        self.assertEqual([x["column"] for x in r["header_evidence"]], [2, 3])
        for key in ("contrast_order", "population", "hr_direction", "bounds", "assessor"):
            self.assertIsNone(r[key])
        self.assertNotIn("Blue group", str(result))

    def test_column_hr_and_explicit_bound_columns(self):
        t = """<table><caption>Another table</caption>
        <thead><tr><th>Endpoint</th><th>HR</th><th>Lower CI</th><th>Upper CI</th></tr></thead>
        <tbody><tr><td>Disease-Free Survival (DFS)</td><td>0.7</td><td>0.5</td><td>0.9</td></tr>
        </tbody></table>"""
        r = evidence(extract(t))
        self.assertEqual((r["endpoint"], r["endpoint_row"], r["row"]), ("DFS", 1, 1))
        self.assertEqual((r["ci_lower"], r["ci_upper"], r["ci_level"]), ("0.5", "0.9", None))
        self.assertEqual(r["bounds"], [{"column": 3, "cell": 3}, {"column": 4, "cell": 4}])
        self.assertIsNone(r["registry"])

    def test_same_number_reject_wrong_identity_table_row_header(self):
        result = extract()
        gold = copy.deepcopy(evidence(result))
        identity = result["identity"].copy()
        self.assertEqual(g.match_gold(result, identity, gold), "match_structure_only")
        for key, value in {"version": 16, "document": GUID, "set_id": GUID, "effective": "20230227",
                           "xml_sha256": "a" * 64, "zip_sha256": "b" * 64}.items():
            self.assertEqual(g.match_gold(result, {**identity, key: value}, gold), "reject_identity")
        for key, value in {"table": 2, "row": 9, "cell": 3, "column": 3, "colspan": 1,
                           "caption_sha256": "0" * 64, "endpoint": "OS",
                           "header_evidence": gold["header_evidence"][::-1],
                           "registry": "NCT22222222", "ci_lower": "0.20"}.items():
            self.assertEqual(g.match_gold(result, identity, {**gold, key: value}), "reject_record")
        del gold["header_evidence"]
        self.assertEqual(g.match_gold(result, identity, gold), "gold_incomplete")

    def test_exact_contrast_spelled_in_covering_header_only(self):
        table = TABLE.replace("<th>Blue group</th><th>Red group</th>",
                              '<th colspan="2">Blue vs Red</th>')
        result = extract(table)
        r = evidence(result)
        self.assertIsNotNone(r["contrast_order"])
        self.assertIsNone(r["hr_direction"])
        self.assertEqual(g.match_gold(result, result["identity"], r), "match_explicit_contrast")
        reverse = evidence(extract(table.replace("Blue vs Red", "Red vs Blue")))
        self.assertNotEqual(reverse["contrast_order"], r["contrast_order"])
        self.assertEqual(g.match_gold(result, result["identity"], reverse), "reject_record")

    def test_separate_tables_and_registry_not_transferred(self):
        unknown = TABLE.replace("Test table, NCT11111111", "Different table")
        info = extract(TABLE + unknown)
        self.assertEqual(len(info["records"]), 2)
        self.assertEqual((info["records"][0]["table"], info["records"][1]["table"]), (1, 2))
        self.assertIsNone(info["records"][1]["registry"])
        self.assertIsNone(evidence(extract(TABLE.replace(
            "NCT11111111", "NCT11111111 / NCT22222222")))["registry"])
        self.assertEqual(extract(TABLE.replace(
            "<caption>Test table, NCT11111111</caption>", ""))["records"], [])

    def test_unsafe_or_ambiguous_geometry_abstains(self):
        for a, b in (
            ('colspan="2"', 'colspan="1"'), ('colspan="2"', 'colspan="3"'),
            ('<td>r</td>', '<td rowspan="2">r</td>'), ("Median", "Different population"),
            ("Hazard ratio (90% CI)", "Risk ratio"), ("Event-Free Survival", "Not stated"),
            ("0.42 (0.21, 0.84)", "NaN (0.21, 0.84)"), ("0.42 (0.21, 0.84)", "0.42 (0.9, 1.1)"),
            ("0.42 (0.21, 0.84)", "0.42 (0.21, 0.84]"),
            ("0.42 (0.21, 0.84)", "0.42 (0.0, 0.84)"),
        ):
            self.assertEqual(extract(TABLE.replace(a, b))["records"], [], (a, b))

    def test_no_leakage_between_sections_or_row_bands(self):
        t = TABLE.replace("<caption>Test table, NCT11111111</caption>", "")
        earlier = "<paragraph>NCT11111111</paragraph><paragraph>Table 2: synthetic</paragraph>"
        got = evidence(extract(earlier + t))
        self.assertIsNone(got["registry"])
        self.assertEqual(got["table_child"], 3)
        self.assertEqual(extract(TABLE.replace(
            "<tr><td>Median</td><td>9</td><td>8</td></tr>",
            "<tr><td>Median</td><td>9</td><td>8</td></tr>" * 9))["records"], [])

    def test_exact_two_level_header(self):
        base_header = '<tr><th/><th colspan="2">Study groups</th></tr>'
        table = TABLE.replace("<thead>", "<thead>" + base_header)
        old, new = evidence(extract()), evidence(extract(table))
        self.assertEqual(new["header_evidence"], old["header_evidence"])
        self.assertEqual((new["row"], new["column"], new["colspan"]), (3, 2, 2))
        self.assertIsNone(new["population"])
        self.assertIsNone(new["contrast_order"])
        for a, b in (('colspan="2">Study groups', 'colspan="3">Study groups'),
                     ('<th>Red group</th>', '<th>Blue group</th>'),
                     ('<th>Red group</th>', '<th/>'),
                     ('<th>Red group</th>', '<th rowspan="2">Red group</th>'),
                     ('<th>Red group</th>', ''),
                     ('Study groups', 'Blue group vs Red group'),
                     ('Study groups', 'Blue group'),
                     ('Study groups', ''),
                     ('<th/><th colspan="2">Study', '<th>Conflicting outcome</th>'
                                                     '<th colspan="2">Study')):
            modified = table
            if a.startswith('<th/><th colspan='):
                modified = modified.replace('<tr><th/><th>Blue', '<tr><th>Endpoint</th><th>Blue')
            self.assertEqual(extract(modified.replace(a, b))["records"], [], (a, b))

    def test_ci_median_keeps_only_live_same_endpoint(self):
        t = TABLE.replace("<td>Median</td>", "<td>Median, months (95% CI)</td>")
        self.assertEqual(evidence(extract(t))["endpoint_row"], 1)
        for label in ("Median (95% CI), months", "Median EFS in months (95% CI)",
                      "Median event-free survival (months) (95% confidence interval)"):
            self.assertEqual(evidence(extract(TABLE.replace("Median", label)))["endpoint"], "EFS")
        for label in ("Median OS, months (95% CI)", "Median subgroup, months (95% CI)",
                      "Median EFS, fortnights (95% CI)", "Median EFS, months",
                      "Median (95% CI), months subgroup"):
            self.assertEqual(extract(TABLE.replace("Median", label))["records"], [], label)
        ownerless = t.replace("Event-Free Survival", "not an endpoint")
        self.assertEqual(extract(ownerless)["records"], [])
        row = "<tr><td>Median, months (95% CI)</td><td>9</td><td>8</td></tr>"
        self.assertEqual(extract(t.replace(row, row * 8))["records"], [])
        self.assertEqual(extract(t.replace(row, "<tr><td>Conflicting group</td><td/>"
                                                "<td/></tr>" + row))["records"], [])

    def test_ownerless_before_named_median(self):
        label = "median in months (95% ci)"
        self.assertTrue(g._preserves_median(label, "PFS"))
        self.assertFalse(g._preserves_median(label, None))
        self.assertTrue(g._preserves_median("median pfs in months (95% ci)", "PFS"))
        for bad in ("median time in months (95% ci)", "median os in months (95% ci)",
                    "median in years (95% ci) from diagnosis", "median in days (95%)",
                    "median in minutes (95% ci)"):
            self.assertFalse(g._preserves_median(bad, "PFS"), bad)
        row = "<tr><td>Median in months (95% CI)</td><td>9</td><td>8</td></tr>"
        t = TABLE.replace("<tr><td>Median</td><td>9</td><td>8</td></tr>", row)
        self.assertEqual(evidence(extract(t))["endpoint"], "EFS")
        self.assertEqual(extract(t.replace("Event-Free Survival", "Other"))["records"], [])
        self.assertEqual(extract(t.replace(row, row * 8))["records"], [])

    def test_exact_qualified_pfs_band_geometry(self):
        heading = "Progression-Free Survival per BICR"
        qualified = TABLE.replace("Event-Free Survival", heading)
        for text in (qualified, qualified.replace("Progression-Free", "Progression‑Free"),
                     qualified.replace("<th>" + heading + "</th><td>r</td><td>z</td>",
                                       '<th colspan="3">' + heading + '</th>'),
                     qualified.replace("<td>r</td><td>z</td>", "<td/><td/>")):
            if text == qualified or "Progression‑Free" in text:
                text = text.replace("<td>r</td><td>z</td>", "<td>N=14</td><td>N=12</td>")
            result = extract(text)
            r = evidence(result)
            self.assertEqual((r["endpoint"], r["assessor"]), ("PFS", "BICR"))
            self.assertEqual(g.match_gold(result, result["identity"], {**r, "assessor": None}),
                             "reject_record")
        for suffix in (" investigator assessed", " per protocol", " subgroup", " (BICR)"):
            self.assertEqual(extract(qualified.replace(heading, heading + suffix))["records"], [])
        self.assertEqual(extract(qualified.replace(" per BICR", " (per BICR)"))["records"], [])
        self.assertEqual(extract(qualified)["records"], [])  # Two arbitrary leading data cells.

    def test_qualified_assessor_never_leaks(self):
        heading = "Progression-Free Survival per BICR"
        band = '<tr><th colspan="3">' + heading + '</th></tr>'
        t = TABLE.replace('<tr><th>Event-Free Survival</th><td>r</td><td>z</td></tr>', band)
        for barrier in (
            '<tr><td>Other population</td><td/><td/></tr>',
            '<tr><td>Median Overall Survival, months (95% CI)</td><td/><td/></tr>',
            '<tr><td>Median, months</td><td/><td/></tr>' * 8,
        ):
            self.assertEqual(extract(t.replace(band, band + barrier))["records"], [])
        for ordinary, code in (("Progression-Free Survival", "PFS"), ("Overall Survival", "OS")):
            r = evidence(extract(t.replace(band, band + band.replace(heading, ordinary))))
            self.assertEqual((r["endpoint"], r["assessor"]), (code, None))
        self.assertEqual(extract(t.replace(band, ""))["records"], [])

    def test_pfs_event_summary_retains_only_immediate_qualified_band(self):
        anchor = '<tr><th colspan="3">Progression-Free Survival per BICR</th></tr>'
        events = ('<tr><td>Disease progression or death (%)</td><td>14 (60)</td>'
                  '<td>22 (100%)</td></tr>')
        t = TABLE.replace('<tr><th>Event-Free Survival</th><td>r</td><td>z</td></tr>', anchor + events)
        r = evidence(extract(t))
        self.assertEqual((r["endpoint"], r["assessor"], r["endpoint_row"], r["row"]),
                         ("PFS", "BICR", 1, 4))
        for before, after in (
            ("Disease progression or death (%)", "Disease progression or death in subgroup (%)"),
            ("Disease progression or death (%)", "Disease progression and death (%)"),
            ("14 (60)", "14 (60, 63)"), ("14 (60)", "14 (60.5)"),
            ("14 (60)", "14 (101%)"), ("14 (60)", "0.6 (60)"), ("14 (60)", ""),
            ("<td>14 (60)</td><td>22 (100%)</td>", '<td colspan="2">14 (60)</td>'),
            ("Red group", "Blue group"),
            ("<th>Red group</th>", "<th/>"),
            ("Progression-Free Survival per BICR", "Progression-Free Survival"),
            ("Progression-Free Survival per BICR", "Overall Survival"),
            (anchor, ""), (events, events * 2),
            (events, '<tr><td>Median</td><td>9</td><td>8</td></tr>' + events),
            ("<tr><td>Median</td><td>9</td><td>8</td></tr>",
             "<tr><td>Median</td><td>9</td><td>8</td></tr>" * 7),
        ):
            self.assertEqual(extract(t.replace(before, after))["records"], [], (before, after))

    def test_source_types_pins_and_forbidden_xml(self):
        raw = zip_document(document())
        good = g.probe(raw, SET, 17)["identity"]
        self.assertEqual(g.probe(raw, SET, 17, pins={"document": DOC,
                           "xml_sha256": good["xml_sha256"]})["identity"], good)
        for set_id, version, pins in ((SET, 16, None), (GUID, 17, None), (SET, True, None),
                                      (SET, 17, {"document": GUID}),
                                      (SET, 17, {"zip_sha256": "d" * 64}),
                                      (SET, 17, {"xml_sha256": "d" * 64})):
            with self.assertRaises(ValueError):
                g.probe(raw, set_id, version, pins=pins)
        for data in (zip_document(document(), "../source.xml"),
                     zip_document('<!DOCTYPE x [<!ENTITY x SYSTEM "file:///x">]>' + document()),
                     zip_document(document(doc="00000000-0000-0000-0000-000000000000")),
                     zip_document(document().replace("20230228", "20230229"))):
            with self.assertRaises(ValueError):
                g.probe(data, SET, 17)
