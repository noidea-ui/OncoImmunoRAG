"""Synthetic-only comparison with the unchanged file-level subgroup pilot."""

import json
import unittest
from dataclasses import replace
from decimal import Decimal

from grading.evidence_matcher import EvidenceRow, EvidenceScope, MatchDecision, verify
from grading.provenance import EvidenceSourceError, select_source_chunks
from test_agent_subgroup_pilot import CASES, CHUNKS, SOURCE_LABELS, TARGET

RED = EvidenceScope(
    trial_id="T1", document_id=TARGET, report_version="v1", subgroup_id="red",
    endpoint_id="E", timepoint_id="week24", comparison_id="X-vs-Y", metric="HR",
)
RED_ROW = EvidenceRow(RED, f"{TARGET}/v1/cell1", Decimal("0.60"))
BLUE_ROW = EvidenceRow(
    replace(RED, subgroup_id="blue"), f"{TARGET}/v1/cell2", Decimal("0.80")
)
FOREIGN_ROW = EvidenceRow(
    replace(RED, document_id="synthetic_other"), "synthetic_other/v1/cell1", Decimal("0.95")
)
ROWS = (RED_ROW, BLUE_ROW, FOREIGN_ROW)


class EvidenceMatcherTests(unittest.TestCase):
    def assert_withheld(self, decision: MatchDecision, reason: str) -> None:
        self.assertEqual((decision.status, decision.reason), ("withheld", reason))

    def test_exact_finite_decimal_match(self) -> None:
        self.assertEqual(
            verify(RED, RED_ROW.anchor_id, Decimal("0.6"), ROWS),
            MatchDecision("matched", "exact_match"),
        )

    def test_same_document_wrong_subgroup_anchor_and_wrong_value(self) -> None:
        self.assert_withheld(
            verify(RED, BLUE_ROW.anchor_id, BLUE_ROW.value, ROWS), "anchor_mismatch"
        )
        self.assert_withheld(verify(RED, RED_ROW.anchor_id, BLUE_ROW.value, ROWS), "value_mismatch")
        self.assert_withheld(
            verify(RED, RED_ROW.anchor_id, Decimal("0.600000001"), ROWS), "value_mismatch"
        )

    def test_same_value_different_scope_is_not_an_exact_row(self) -> None:
        variations = {
            "trial_id": "T2", "document_id": "other", "report_version": "v2",
            "subgroup_id": "blue", "endpoint_id": "F", "timepoint_id": "week48",
            "comparison_id": "Y-vs-X",
        }
        for field, altered in variations.items():
            with self.subTest(field=field):
                scope = replace(RED, **{field: altered})
                anchor = f"{scope.document_id}/{scope.report_version}/cell2"
                row = EvidenceRow(scope, anchor, RED_ROW.value)
                self.assert_withheld(
                    verify(RED, anchor, RED_ROW.value, (row,)), "scope_not_found"
                )
                self.assert_withheld(
                    verify(RED, anchor, RED_ROW.value, (RED_ROW, row)), "anchor_mismatch"
                )

    def test_same_locator_in_another_document_or_version_is_not_the_same_anchor(self) -> None:
        for scope in (replace(RED, document_id="other"), replace(RED, report_version="v2")):
            anchor = f"{scope.document_id}/{scope.report_version}/cell1"
            row = EvidenceRow(scope, anchor, RED_ROW.value)
            with self.subTest(anchor=anchor):
                self.assert_withheld(
                    verify(RED, anchor, RED_ROW.value, (RED_ROW, row)), "anchor_mismatch"
                )
                forged = replace(row, anchor_id=RED_ROW.anchor_id)
                self.assert_withheld(
                    verify(RED, RED_ROW.anchor_id, RED_ROW.value, (RED_ROW, forged)),
                    "invalid_catalog",
                )

    def test_scope_and_anchor_ambiguity_and_absence(self) -> None:
        self.assert_withheld(verify(RED, RED_ROW.anchor_id, RED_ROW.value, ()), "scope_not_found")
        for extra in (RED_ROW, replace(RED_ROW, anchor_id=f"{TARGET}/v1/cell3")):
            with self.subTest(extra=extra):
                self.assert_withheld(
                    verify(RED, RED_ROW.anchor_id, RED_ROW.value, (*ROWS, extra)),
                    "ambiguous_scope",
                )
        extra = replace(BLUE_ROW, anchor_id=RED_ROW.anchor_id)
        self.assert_withheld(
            verify(RED, RED_ROW.anchor_id, RED_ROW.value, (*ROWS, extra)), "duplicate_anchor"
        )

    def test_malformed_scope_and_metric(self) -> None:
        for invalid in (
            replace(RED, trial_id=""), replace(RED, document_id=" "), replace(RED, metric="hr"),
            replace(RED, metric="OR"), replace(RED, subgroup_id="red "), None,
        ):
            with self.subTest(scope=invalid):
                self.assert_withheld(
                    verify(invalid, RED_ROW.anchor_id, RED_ROW.value, ROWS),
                    "invalid_expected_scope",
                )
        self.assert_withheld(
            verify(replace(RED, subgroup_id="Red"), RED_ROW.anchor_id, RED_ROW.value, ROWS),
            "scope_not_found",
        )

    def test_malformed_anchor_or_catalog(self) -> None:
        for anchor in ("", "cell1", f"{TARGET}/v1/cell1 ", f"{TARGET}//cell1", None):
            with self.subTest(anchor=anchor):
                self.assert_withheld(
                    verify(RED, anchor, RED_ROW.value, ROWS), "invalid_proposal"
                )
                bad_row = replace(RED_ROW, anchor_id=anchor)
                self.assert_withheld(
                    verify(RED, RED_ROW.anchor_id, RED_ROW.value, (bad_row,)), "invalid_catalog"
                )
        self.assert_withheld(
            verify(RED, RED_ROW.anchor_id, RED_ROW.value, (object(),)), "invalid_catalog"
        )

    def test_reject_invalid_values_as_proposal_and_catalog(self) -> None:
        for value in (
            None, 1, "0.60", 0.6, Decimal("NaN"), Decimal("sNaN"), Decimal("Inf"),
            Decimal("-Inf"), Decimal("0"), Decimal("-0"), Decimal("-0.60"),
        ):
            with self.subTest(value=value):
                self.assert_withheld(
                    verify(RED, RED_ROW.anchor_id, value, ROWS), "invalid_proposal"
                )
                bad_row = replace(RED_ROW, value=value)
                self.assert_withheld(
                    verify(RED, RED_ROW.anchor_id, RED_ROW.value, (bad_row,)), "invalid_catalog"
                )

    def test_structured_comparison_against_pilot(self) -> None:
        selection = select_source_chunks(CHUNKS, TARGET, SOURCE_LABELS)
        baseline: list[str] = []
        structured: list[str] = []
        for (case_id, hr, desired), row in zip(CASES, ROWS, strict=True):
            claim = f"At week 24 for endpoint E, red subgroup HR {hr}"
            try:
                selection.reject_foreign_only_hr(claim)
            except EvidenceSourceError:
                before = "withheld"
            else:
                before = "not_blocked"
            decision = verify(RED, row.anchor_id, Decimal(hr), ROWS)
            after = "not_blocked" if decision.status == "matched" else "withheld"
            baseline.append(before)
            structured.append(after)
            print(
                json.dumps(
                    {
                        "pilot": "exact_scope_comparison", "case_id": case_id, "desired": desired,
                        "file_only": before, "structured": after, "reason": decision.reason,
                        "not_blocked_is_validated": False,
                    },
                    sort_keys=True,
                ),
                flush=True,
            )
        self.assertEqual(baseline, ["not_blocked", "not_blocked", "withheld"])
        self.assertEqual(structured, ["not_blocked", "withheld", "withheld"])
