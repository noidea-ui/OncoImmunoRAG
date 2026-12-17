"""A curated-reference pilot over public aggregate HR facts; no article ingestion."""

import json
import unittest
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from grading.evidence_matcher import EvidenceRow, EvidenceScope, verify
from grading.provenance import EvidenceSourceError, select_source_chunks

FIXTURE = Path(__file__).with_name("fixtures") / "public-literature-hr.json"


@dataclass(frozen=True)
class CaseRow:
    row_id: str
    evidence: EvidenceRow


def case_rows() -> tuple[CaseRow, ...]:
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    rows = []
    for report in fixture["reports"]:
        document = report["document_id"]
        version = report["report_version"]
        for row in report["rows"]:
            scope = EvidenceScope(
                trial_id=report["trial_id"],
                document_id=document,
                report_version=version,
                subgroup_id=row["subgroup_id"],
                endpoint_id=row["endpoint_id"],
                timepoint_id=report["timepoint_id"],
                comparison_id=report["comparison_id"],
                metric="HR",
            )
            anchor = f"{document}/{version}/{row['atomic_locator']}"
            rows.append(CaseRow(row["row_id"], EvidenceRow(scope, anchor, Decimal(row["hr"]))))
    return tuple(rows)


def swap_category(target: EvidenceScope, source: EvidenceScope) -> str:
    if target.trial_id != source.trial_id:
        return "different_trial"
    if (target.document_id, target.report_version) != (source.document_id, source.report_version):
        return "same_trial_different_report"
    if target.subgroup_id != source.subgroup_id:
        if target.endpoint_id == source.endpoint_id:
            return "subgroup_only"
        return "subgroup_and_endpoint"
    if target.endpoint_id != source.endpoint_id:
        return "endpoint_only"
    raise AssertionError("indistinguishable scopes in the reference catalog")


class PublicLiteratureHRPilotTests(unittest.TestCase):
    def test_exact_facts_fixture_has_two_trials_and_three_reports(self) -> None:
        rows = case_rows()
        self.assertEqual(len(rows), 8)
        self.assertEqual(len({case.row_id for case in rows}), 8)
        self.assertEqual(len({case.evidence.scope for case in rows}), 8)
        self.assertEqual(len({case.evidence.anchor_id for case in rows}), 8)
        documents = Counter(
            (case.evidence.scope.trial_id, case.evidence.scope.document_id) for case in rows
        )
        self.assertEqual(Counter(trial for trial, _ in documents), {
            "NCT04223856": 1, "NCT02632409": 2,
        })
        self.assertEqual(sorted(documents.values()), [2, 2, 4])
        self.assertEqual(
            [case.row_id for case in rows if case.evidence.value == Decimal("0.47")],
            ["ev302-liver-present-os", "ev302-liver-absent-os"],
        )

    def test_all_reference_rows_and_directed_swaps(self) -> None:
        rows = case_rows()
        catalog = tuple(case.evidence for case in rows)
        # Both mechanisms get the same eight numeric values and document labels.
        # The file-only inputs are reconstructed numerals, not passages from papers.
        chunks = tuple(f"HR {row.value}" for row in catalog)
        labels = tuple(row.scope.document_id for row in catalog)
        categories: Counter[str] = Counter()
        file_only_counts = Counter({
            "false_blocks": 0, "missed_blocks": 0, "correct_blocks": 0,
        })
        structured_counts = file_only_counts.copy()
        equal_value_swaps = []

        for target in rows:
            expected = target.evidence.scope
            selection = select_source_chunks(chunks, expected.document_id, labels)
            for source in rows:
                proposal = source.evidence
                positive = target.row_id == source.row_id
                same_file = expected.document_id == proposal.scope.document_id
                try:
                    selection.reject_foreign_only_hr(f"HR {proposal.value}")
                except EvidenceSourceError:
                    old_block = True
                else:
                    old_block = False

                decision = verify(expected, proposal.anchor_id, proposal.value, catalog)
                new_block = decision.status == "withheld"
                case_label = {"target": target.row_id, "proposed": source.row_id}
                with self.subTest(**case_label):
                    self.assertEqual(old_block, not same_file, "file-only guard")
                    self.assertEqual(new_block, not positive, "structured matcher")
                    self.assertEqual(
                        decision.reason, "exact_match" if positive else "anchor_mismatch"
                    )

                if positive:
                    count = "false_blocks"
                    file_only_counts[count] += old_block
                    structured_counts[count] += new_block
                else:
                    category = swap_category(expected, proposal.scope)
                    categories[category] += 1
                    file_only_counts["correct_blocks" if old_block else "missed_blocks"] += 1
                    structured_counts["correct_blocks" if new_block else "missed_blocks"] += 1
                    if proposal.value == target.evidence.value:
                        equal_value_swaps.append({
                            **case_label,
                            "hr": str(proposal.value),
                            "category": category,
                            "file_only_withheld": old_block,
                            "structured_withheld": new_block,
                        })

        self.assertEqual(categories, {
            "subgroup_only": 8, "endpoint_only": 4, "subgroup_and_endpoint": 4,
            "same_trial_different_report": 8, "different_trial": 32,
        })
        self.assertEqual(file_only_counts, {
            "false_blocks": 0, "missed_blocks": 16, "correct_blocks": 40,
        })
        self.assertEqual(structured_counts, {
            "false_blocks": 0, "missed_blocks": 0, "correct_blocks": 56,
        })
        self.assertEqual(len(equal_value_swaps), 2)
        for swap in equal_value_swaps:
            self.assertEqual(swap["hr"], "0.47")
            self.assertEqual(swap["category"], "subgroup_only")
            self.assertFalse(swap["file_only_withheld"])
            self.assertTrue(swap["structured_withheld"])

        print(
            json.dumps({
                "pilot": "public_literature_curated_reference",
                "exact_positives": len(rows),
                "directed_swaps": sum(categories.values()),
                "swap_categories": categories,
                "file_only": file_only_counts,
                "structured": structured_counts,
                "equal_value_swaps_included_in_subgroup_only": equal_value_swaps,
            }, sort_keys=True),
            flush=True,
        )
