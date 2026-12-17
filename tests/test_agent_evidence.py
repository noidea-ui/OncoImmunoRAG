"""Synthetic checks of existing file-level guards, not clinical validation."""

import unittest
from types import SimpleNamespace

from grading.provenance import EvidenceSourceError, select_source_chunks
from retrieval.selector import select_diverse_top_k


class EvidenceTests(unittest.TestCase):
    def test_foreign_only_value_blocked(self) -> None:
        selection = select_source_chunks(["HR 0.6", "HR 0.8"], "A", ["A", "B"])
        self.assertEqual(selection.chunks, ["HR 0.6"])
        self.assertEqual(selection.excluded, ["HR 0.8"])
        selection.reject_foreign_only_hr("HR 0.60")
        with self.assertRaises(EvidenceSourceError):
            selection.reject_foreign_only_hr("HR 0.80")

    def test_identical_values_are_not_foreign_only(self) -> None:
        selection = select_source_chunks(["HR 0.6", "HR 0.60"], "A", ["A", "B"])
        selection.reject_foreign_only_hr("HR 0.60")

    def test_missing_target_and_mismatched_labels(self) -> None:
        for labels in (["B"], ["A", "B"], [None]):
            with self.subTest(labels=labels), self.assertRaises(EvidenceSourceError):
                select_source_chunks(["HR 0.6"], "A", labels)

    def test_absent_provenance_is_not_verified(self) -> None:
        self.assertIsNone(select_source_chunks(["HR 0.6"], "A", None).source)

    def test_diverse_selection_caps_and_deduplicates_by_file_and_node(self) -> None:
        hits = [
            SimpleNamespace(metadata={"file_name": name}, node_id=node_id)
            for name, node_id in [
                ("", "z"), ("A", "1"), ("A", "1"), ("A", "2"), ("A", "3"), ("B", "1")
            ]
        ]
        self.assertEqual(select_diverse_top_k(hits, 4), [hits[1], hits[3], hits[5]])
        self.assertEqual(select_diverse_top_k(hits, 3), [hits[1], hits[3], hits[5]])
        self.assertEqual(select_diverse_top_k(hits, 0), [])
