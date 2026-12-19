"""Replay fixed, invented scopes after real A/B selector execution on fake storage."""

from __future__ import annotations

import json
import runpy
import sys
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from evaluation.paired_scope_stage import aggregate, score_candidate_stages

base = runpy.run_path(str(ROOT/"tests"/"paired_pool_receipt_offline.py"))
ev, FakeIndex, make_hit = (base[k] for k in ("ev","FakeIndex","make_hit"))
FIXTURE = json.loads((ROOT/"evaluation"/"paired_scope_stage_fixtures.json").read_text(encoding="utf-8"))
GOLD = FIXTURE["default_gold"]


def fixture_trace(rows, *, legacy_paper_key="private-paper-1.pdf"):
    # Rank inputs come only from the candidate fixture, separately from its evaluator labels.
    # Every numeric string is the same. A designated synthetic "PFS" marker changes one ordering.
    hits = [
        make_hit(
            f"private-id-{key}",
            f"private-paper-{n}.pdf",
            content=("PFS " if marker else "")+"425 fixture outcome",
            score=0.25,
        )
        for n,(key,scope,marker) in enumerate(rows,1)
    ]
    sidecar = {
        n:scope for n,(_,scope,_) in enumerate(rows,1) if scope is not None
    }
    query = ev.Query("private query label","private input text",(legacy_paper_key,),"unknown")
    index = FakeIndex(hits)
    with patch.object(ev,"registry_lookup",lambda _:None):
        _,_,trace = ev._evaluate_query(index,query,capture_pool=True)
    if index.calls != [query.text]:
        raise AssertionError("Unexpected retrieval call count")
    return trace,sidecar


def diagnostic(trace, sidecar, kind="answerable", units=None):
    if units is None:
        units = [] if kind=="unscorable" else [GOLD]
    return score_candidate_stages(trace,sidecar,reference_status=kind,reference_units=units)


class ScopeStageTest(unittest.TestCase):
    def test_scoped_retrieval_uses_existing_selector_and_frozen_expectations(self):
        results = []
        for name,kind,rows in FIXTURE["cases"]:
            with self.subTest(case=name):
                trace,sidecar = fixture_trace(rows)
                result = diagnostic(trace,sidecar,kind)
                results.append(result)
                self.assertEqual(
                    [result["arms"][arm]["stage"] for arm in ("off","on")],
                    FIXTURE["predeclared_stages"][name],
                )
        summary = aggregate(results)
        self.assertEqual(summary["known_exact_in_raw"],{"n":2,"d":6})
        self.assertEqual(summary["known_exact_in_selected"],{"off":{"n":1,"d":6},"on":{"n":2,"d":6}})
        self.assertEqual(summary["cases"],{"answerable":6,"absent":2,"unscorable":1})
        self.assertEqual(summary["raw_candidate_metadata_counts"]["missing_metadata"],1)
        self.assertEqual(summary["raw_candidate_metadata_counts"]["partial_metadata"],2)
        serialized = json.dumps(summary,sort_keys=True,allow_nan=False)
        for marker in ("TRIAL_FIXTURE","P_ALL","ANCHOR_A","private-", "425","all-axes-near-miss"):
            self.assertNotIn(marker,serialized)
        print("AGGREGATE_ONLY "+serialized)

    def test_gold_and_evaluator_mutation_do_not_interfere_with_real_paired_ranking(self):
        rows = FIXTURE["cases"][2][2]
        first,sidecar = fixture_trace(rows)
        second,_ = fixture_trace(rows,legacy_paper_key="not-present.pdf")
        unchanged = deepcopy(first)
        self.assertEqual(first,second)
        self.assertEqual(diagnostic(first,sidecar)["arms"]["on"]["stage"],"selected_exact")
        changed = diagnostic(first,sidecar,units=[{**GOLD,"version":"DIFFERENT_VERSION"}])
        self.assertEqual(changed["arms"]["on"]["stage"],"raw_miss")
        self.assertEqual(first,unchanged)

    def test_multiple_gold_units_do_not_permit_mixing_axes(self):
        permitted = [GOLD,{**GOLD,"population":"SECOND_POP","endpoint":"SECOND_ENDPOINT"}]
        crossed = {**GOLD,"endpoint":"SECOND_ENDPOINT"}
        trace,sidecar = fixture_trace([("crossed",crossed,False)])
        self.assertEqual(diagnostic(trace,sidecar,units=permitted)["arms"]["off"]["stage"],"raw_miss")

    def test_missing_axis_can_never_be_filled_from_report_label_or_number(self):
        unknown = {**GOLD,"anchor":None,"file_name":"private-known-report.pdf","value":"425"}
        trace,sidecar = fixture_trace([("unknown",unknown,False)])
        self.assertEqual(diagnostic(trace,sidecar)["arms"]["off"]["stage"],"raw_scope_unknown")
        known_wrong = {**unknown,"endpoint":"different-endpoint"}
        trace,sidecar = fixture_trace([("wrong",known_wrong,False)])
        result = diagnostic(trace,sidecar)
        self.assertEqual(result["arms"]["off"]["stage"],"raw_miss")
        self.assertEqual(result["raw"]["partial_metadata"],1)
        self.assertEqual(result["raw"]["potential_scope_unknown"],0)

    def test_selected_unknown_is_distinct_from_clear_selection_drop(self):
        rows = FIXTURE["cases"][2][2]
        trace,sidecar = fixture_trace(rows)
        sidecar.pop(1)
        result = diagnostic(trace,sidecar)
        self.assertEqual(result["arms"]["off"]["stage"],"selected_scope_unknown")
        self.assertEqual(result["arms"]["on"]["stage"],"selected_exact")

    def test_invalid_gold_and_forged_candidate_ranks_fail_closed(self):
        trace,sidecar = fixture_trace(FIXTURE["cases"][0][2])
        for kind,units in (
            ("absent",[GOLD]),
            ("unscorable",[GOLD]),
            ("answerable",[]),
            ("answerable",[{**GOLD,"anchor":None}]),
        ):
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                diagnostic(trace,sidecar,kind,units)
        with self.assertRaises(ValueError):
            diagnostic(trace,{**sidecar,99:GOLD})
        damaged = deepcopy(trace)
        damaged["on"]["selected"][0]["alias"] = 99
        with self.assertRaises(ValueError):
            diagnostic(damaged,sidecar)


if __name__ == "__main__":
    unittest.main()
