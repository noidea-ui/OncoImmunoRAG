"""Synthetic curated-witness and native-binding safeguards."""

import copy
import unittest

from scripts import agent_spl_scoped_witness as w
from scripts import probe_spl_generic as g

CAPTION = "Table 2 Efficacy Results - FICTION"
TRIAL = "NCT11111111"
PLAN = dict(display_table=2, name="FICTION", registry=TRIAL,
            caption_sha256=w.previous.fingerprint(CAPTION))
ANCHOR = f"<paragraph>FICTION ({TRIAL}) was a study.</paragraph>"
TABLE = f"<table><caption>{CAPTION}</caption></table>"


def xml(text: str):
    return g.parse((f'<document xmlns="urn:hl7-org:v3"><section><text>{text}'
                    '</text></section></document>').encode())


def card():
    return dict(identity={"set_id": "example"}, registry=TRIAL, table={"table": 2},
                row={"row": 4}, span=(2, 2, 2), arms=[{"column": 2}, {"column": 3}],
                measurement={"hr": "0.45"})


class WitnessTests(unittest.TestCase):
    def test_exact_native_siblings_and_caption(self):
        loc, _, anchor = w.context(xml(ANCHOR + "<paragraph>Other prose.</paragraph>" + TABLE), PLAN)
        self.assertEqual(anchor, 1)
        self.assertEqual(loc, {"table": 1, "section": 1, "text": 1, "table_child": 3})

    def test_ignore_nearest_foreign_or_non_paragraph_and_refuse_boundary(self):
        for body in (ANCHOR + "<paragraph>OTHER (NCT22222222).</paragraph>" + TABLE,
                     ANCHOR + "<paragraph>Efficacy of the treatment was evaluated in OTHER.</paragraph>" + TABLE,
                     ANCHOR + "<table/>" + TABLE,
                     ANCHOR + ANCHOR + TABLE,
                     ANCHOR.replace("paragraph", "list") + TABLE,
                     ANCHOR + "<paragraph/>" * 16 + TABLE):
            with self.assertRaises(ValueError):
                w.context(xml(body), PLAN)

    def test_single_axis_exact_reasons_and_same_number(self):
        expected = card()
        actual = copy.deepcopy(expected)
        self.assertEqual(w.match_card(actual, expected), "match_curated_witness")
        for field, changed, reason in (
            ("registry", "NCT22222222", "reject_wrong_trial"),
            ("table", {"table": 8}, "reject_wrong_table"),
            ("arms", [{"column": 2}], "reject_wrong_arm"),
            ("span", (2, 2, 1), "reject_span"),
            ("identity", {"set_id": "elsewhere"}, "reject_source"),
        ):
            self.assertEqual(w.match_card(dict(actual, **{field: changed}), expected), reason)
        self.assertEqual(w.match_card(dict(actual, extra=True), expected), "reject_shape")

    def test_unavailable_is_not_counted_as_rejection(self):
        witness = card()
        got = w.scoped_trials(copy.deepcopy(witness), witness, None, None, None)
        self.assertEqual(got["wrong_table"], "not_available")
        self.assertEqual(got["wrong_trial"], "not_available")
        self.assertEqual(got["wrong_arm_kind"], "real_single_arm_subset")
        self.assertEqual(got["wrong_arm"], "reject_wrong_arm")
