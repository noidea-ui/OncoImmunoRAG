"""Synthetic-only checks for the observer (never candidate emission)."""

import unittest

from scripts import agent_spl_diagnostics as d
from scripts import agent_spl_heldout as held
from scripts import probe_spl_generic as g

HEAD = "<thead><tr><th>alpha secret</th><th>beta secret</th><th>gamma secret</th></tr></thead>"
BODY = """
<tbody>
<tr><td>Overall Survival</td><td>6</td><td>7</td></tr>
<tr><td>Median, months (95% CI)</td><td>unlogged</td><td>unlogged</td></tr>
<tr><td>Hazard ratio (95% CI)</td><td colspan="2">0.42 (0.17, 0.76)</td></tr>
<tr><td>Progression-Free Survival (per BICR)</td><td>6</td><td>7</td></tr>
<tr><td>Hazard ratio (95% CI)</td><td colspan="2">0.55 (0.45, 0.95)</td></tr>
</tbody>
"""


def target(header: str = HEAD, body: str = BODY, wrapper: str = "{table}") -> dict:
    table = '<table><caption>Table 16: unlogged special title</caption>' + header + body + "</table>"
    doc = ('<document xmlns="urn:hl7-org:v3"><section><text>'
           + wrapper.format(table=table) + '</text></section></document>')
    return d.analyze(g.parse(doc.encode()), 16)


class Diagnostics(unittest.TestCase):
    def test_narrow_reset_and_qualified_gate(self):
        info = target()
        self.assertEqual(info["first"], "row_band")
        rows = info["row_observations"]["rows"]
        self.assertTrue(rows[0]["exact_endpoint"])
        self.assertEqual(rows[1]["prior_reset"], (2, "median_not_whitelisted"))
        self.assertTrue(rows[1]["exact_metric"] and rows[1]["one_span"] and rows[1]["ci"])
        self.assertFalse(rows[1]["band_in_budget"])
        self.assertTrue(rows[2]["qualified_endpoint"])
        self.assertEqual(rows[3]["prior_reset"], (4, "qualified_endpoint"))

    def test_multi_header_measures_continue_even_if_layout_stops(self):
        h = HEAD.replace("</thead>", '<tr><th colspan="3">group</th></tr></thead>')
        result = target(h)
        self.assertEqual(result["first"], "layout_header_rows")
        self.assertEqual(result["layout"]["header_widths"], [3, 3])
        self.assertTrue(result["row_observations"]["rows"][1]["one_span"])

    def test_caption_match_boundary_and_traversal(self):
        result = target(wrapper="<paragraph>{table}</paragraph>")
        self.assertEqual(result["first"], "caption_not_selected")
        root = g.parse(b'<document xmlns="urn:hl7-org:v3"><section><text>'
                       b'<table><caption>Table 166</caption></table>'
                       b'<table><caption>Table 16a</caption></table>'
                       b'</text></section></document>')
        self.assertEqual(d.analyze(root, 16)["caption_match_count"], 0)

    def test_output_has_no_source_prose_candidate_or_values(self):
        line = held.canonical(target()).decode("ascii")
        for raw in ("secret", "unlogged", "0.42", "0.17", "0.55", "Progression-Free",
                    "Overall Survival", "Hazard ratio", "<table", '"records"', "NCT"):
            self.assertNotIn(raw, line)
