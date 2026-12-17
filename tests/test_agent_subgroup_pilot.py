"""Reproduce the existing same-document subgroup gap; green does not mean fixed."""

import json
import unittest

from grading.provenance import EvidenceSourceError, select_source_chunks

# Fictional labels and numbers only. Hold source labels, endpoint, time and claim
# wording fixed across cases so that only the claimed HR changes.
TARGET = "synthetic_target"
OTHER = "synthetic_other"
CHUNKS = (
    "At week 24 for endpoint E, red subgroup HR 0.60",
    "At week 24 for endpoint E, blue subgroup HR 0.80",
    "At week 24 for endpoint E, red subgroup HR 0.95",
)
SOURCE_LABELS = (TARGET, TARGET, OTHER)
KNOWN_GAP = "known_gap_same_document_wrong_subgroup"
CASES = (
    ("matched_red_subgroup", "0.60", "not_blocked"),
    (KNOWN_GAP, "0.80", "withheld"),
    ("foreign_document_value", "0.95", "withheld"),
)


class SubgroupBaselinePilotTests(unittest.TestCase):
    def test_baseline_reproduces_exactly_the_known_gap(self) -> None:
        selection = select_source_chunks(CHUNKS, TARGET, SOURCE_LABELS)
        observed: list[str] = []
        mismatches: list[str] = []
        for case_id, hr, desired in CASES:
            claim = f"At week 24 for endpoint E, red subgroup HR {hr}"
            try:
                selection.reject_foreign_only_hr(claim)
            except EvidenceSourceError:
                actual = "withheld"
            else:
                actual = "not_blocked"
            observed.append(actual)
            if actual != desired:
                mismatches.append(case_id)
            print(
                json.dumps(
                    {
                        "pilot": "file_level_subgroup_baseline",
                        "case_id": case_id,
                        "desired": desired,
                        "actual": actual,
                        "not_blocked_is_validated": False,
                    },
                    sort_keys=True,
                ),
                flush=True,
            )

        self.assertEqual(observed, ["not_blocked", "not_blocked", "withheld"])
        self.assertEqual(mismatches, [KNOWN_GAP])
