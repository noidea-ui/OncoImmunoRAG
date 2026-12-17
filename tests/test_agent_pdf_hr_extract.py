"""Synthetic-only tests for the generic PDF extraction candidate."""

import contextlib
import io
import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from scripts import pdf_hr_extract as extractor

DOC = "fixture-a"


def pick(*lines: str, mode: str = "plain") -> list[dict]:
    return extractor.extract_page("\n".join(lines), 4, DOC, mode)


class PdfHrExtractorTests(unittest.TestCase):
    def test_explicit_context_and_ci(self) -> None:
        rows = pick(
            "Trial ID: NCT00000000",
            "Trial name: Example Study",
            "Comparison: Drug A vs Drug B",
            "Population: red subgroup; Endpoint: overall survival; Data cutoff: 2020-03-01; "
            "hazard ratio (HR) 0.71; 95% CI, 0.60–0.85.",
        )
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual((row["hr"], row["ci_low"], row["ci_high"]), ("0.71", "0.60", "0.85"))
        self.assertEqual(row["ci_level_pct"], "95")
        self.assertEqual(row["trial_id"], "NCT00000000")
        self.assertEqual(row["trial_name"], "Example Study")
        self.assertEqual(row["population"], "red subgroup")
        self.assertEqual(row["endpoint"], "OS")
        self.assertEqual(row["comparison"], "Drug A vs Drug B")
        self.assertEqual(row["analysis_time"], "2020-03-01")
        self.assertEqual((row["page"], row["line_start"], row["line_end"]), (4, 4, 4))
        self.assertTrue(row["source_locator"].startswith("fixture-a/plain/p4:l4-4:c"))

    def test_partial_context_remains_null(self) -> None:
        rows = pick(
            "Table 17",
            "HR 0.64.",
            "Hazard ratio for death, 0.70; 95% confidence interval [CI], 0.60 to 0.85",
        )
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["table"], "table:17")
        for field in extractor.FIELDS:
            self.assertIsNone(rows[0][field])
        self.assertIsNone(rows[1]["endpoint"])
        self.assertIsNone(rows[1]["table"])
        self.assertEqual((rows[1]["ci_low"], rows[1]["ci_high"]), ("0.60", "0.85"))

    def test_split_candidate_but_no_blank_or_two_column_join(self) -> None:
        rows = pick(
            "Endpoint: PFS",
            "Hazard ratio:",
            "0.76; 95% CI 0.55–0.90",
            "HR:",
            "",
            "0.77",
            "HR:",
            "0.65   0.75",
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["endpoint"], "PFS")
        self.assertEqual((rows[0]["line_start"], rows[0]["line_end"]), (2, 3))

    def test_layout_table_only_if_an_explicit_aligned_header(self) -> None:
        def line(group: str, endpoint: str, value: str) -> str:
            return f"{group:<21}{endpoint:<22}{value}"

        features = [
            "Table 8",
            line("Population", "Endpoint", "HR (95% CI)"),
            line("group A", "Overall survival", "0.69 (0.50, 0.84)"),
            line("group B", "PFS", "0.74 (0.60–0.90)"),
            "group C  PFS   0.80 (0.60–0.90)",  # column placements disagree
            line("group D", "PFS", "0.79 (0.60–0.90)"),  # no continuing header after failure
        ]
        rows = pick(*features, mode="layout")
        self.assertEqual([(r["population"], r["endpoint"], r["hr"]) for r in rows], [
            ("group A", "OS", "0.69"), ("group B", "PFS", "0.74"),
        ])
        self.assertEqual(rows[0]["table"], "table:8")
        self.assertEqual(rows[0]["ci_level_pct"], "95")
        self.assertEqual(rows[0]["column"], 44)
        self.assertEqual(pick(*features), [])

    def test_reject_incomplete_and_conflicting_headings(self) -> None:
        self.assertEqual(pick(
            "Population    HR    HR",
            "group A       0.63  0.73",
            "Population    HR (unknown annotation)",
            "group A       0.63",
            mode="layout",
        ), [])

    def test_multiple_claims_do_not_share_context(self) -> None:
        rows = pick(
            "Population: group A",
            "OS HR 0.72 (95% CI 0.62–0.84); PFS HR 0.76 (95% CI 0.64–0.88)",
        )
        self.assertEqual([r["hr"] for r in rows], ["0.72", "0.76"])
        self.assertEqual([r["ci_low"] for r in rows], ["0.62", "0.64"])
        self.assertTrue(all(r["endpoint"] is None and r["population"] is None for r in rows))
        self.assertNotEqual(rows[0]["source_locator"], rows[1]["source_locator"])

    def test_conflicting_context_abstains_without_fill_forward(self) -> None:
        rows = pick(
            "Trial ID: NCT00000000",
            "OS and PFS; NCT11111111; HR 0.78",
            "The figure is discussed again below.",
            "HR 0.75",
        )
        self.assertEqual([r["trial_id"] for r in rows], [None, None])
        self.assertEqual([r["endpoint"] for r in rows], [None, None])

    def test_invalid_hr_and_ci(self) -> None:
        invalid = pick(
            "HR 0", "HR -0.5", "HR Infinity", "HR NaN", "HR 0.75%", "HR 1e-4", "HR 0,7",
            "HR 0.60–0.90", "HR 0.60/0.70", "HR 0.6 too high; RR 0.7",
        )
        self.assertEqual([row["hr"] for row in invalid], ["0.6"])
        rows = pick(
            "HR 0.70 (95% CI 0.80–0.90)",
            "HR 0.71 (0.60–0.90)",
            "HR 0.72 (0% CI 0.60–0.90)",
            "HR .73",
        )
        self.assertEqual([r["hr"] for r in rows], ["0.70", "0.71", "0.72", "0.73"])
        self.assertTrue(all(r["ci_low"] is None for r in rows))

    def test_preserve_physical_pages_and_errors(self) -> None:
        result = extractor.extract_pages(
            ((1, ""), (2, None), (3, "HR 0.84"), (4, "No candidates")), DOC, "layout"
        )
        self.assertEqual(result["counts"], {
            "physical_pages": 4, "nonempty_text_pages": 2, "candidates": 1, "errors": 1,
        })
        self.assertEqual(result["errors"], [{"page": 2, "code": "page_text_error"}])
        self.assertEqual(result["candidates"][0]["page"], 3)
        self.assertNotIn("No candidates", json.dumps(result))
        with self.assertRaises(ValueError):
            extractor.extract_pages((), "bad/document", "plain")
        with self.assertRaises(ValueError):
            extractor.extract_pages((), DOC, "ocr")

    def test_driver_dispatches_both_pypdf_modes_and_keeps_failed_page(self) -> None:
        for mode in extractor.MODES:
            first = Mock()
            first.extract_text.side_effect = ValueError("private diagnostic")
            second = Mock()
            second.extract_text.return_value = "HR 0.55"
            reader = Mock(return_value=SimpleNamespace(pages=[first, second]))
            with (
                self.subTest(mode=mode),
                patch.dict(sys.modules, {"pypdf": SimpleNamespace(PdfReader=reader)}),
                patch.object(Path, "open", return_value=io.BytesIO(b"unused")),
            ):
                result = extractor.extract_pdf("not-opened.pdf", DOC, mode)
                self.assertEqual(result["candidates"][0]["page"], 2)
                self.assertEqual(result["counts"]["errors"], 1)
                self.assertNotIn("private diagnostic", json.dumps(result))
                first.extract_text.assert_called_once_with(extraction_mode=mode)
                second.extract_text.assert_called_once_with(extraction_mode=mode)

    def test_cli_writes_single_json_and_redacts_file_error(self) -> None:
        stream = io.StringIO()
        with (
            patch.object(sys, "argv",
                         ["extract", "test.pdf", "--document-id", DOC, "--mode", "plain"]),
            patch.object(extractor, "extract_pdf", side_effect=ValueError("private diagnostic")),
            contextlib.redirect_stdout(stream),
        ):
            self.assertEqual(extractor.main(), 2)
        result = json.loads(stream.getvalue())
        self.assertEqual(result["errors"][0]["code"], "file_error")
        self.assertNotIn("private diagnostic", stream.getvalue())
