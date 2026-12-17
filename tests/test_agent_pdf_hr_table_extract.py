"""Synthetic tests for cell geometry and conservative semantic attribution."""

import unittest

from scripts.pdf_hr_table_extract import (
    Cell, caption_number, caption_window, endpoint, find_trial, parse_table, values,
    word_window_scan,
)


def cell(x0, y0, x1, y1, text):
    return Cell((x0, y0, x1, y1), text)


def row(y, a, b, c, d="--"):
    return [cell(0, y, 80, y + 10, a), cell(80, y, 160, y + 10, b),
            cell(160, y, 240, y + 10, c), cell(240, y, 320, y + 10, d)]


def headers():
    return row(0, "Endpoint", "Drug A\n2 mg/kg\nevery 3 weeks\nn=20",
               "Drug A\n10 mg/kg\nevery 3 weeks\nn=19", "Drug B\n75 mg/m2\nq3w\nn=18")


CAPTION = "Table 6: all randomized patients (TPS ≥1%) in EXAMPLE-123"
CONTEXT = "EXAMPLE-123 (NCT00000000); PFS was assessed by BICR."


class TableExtractorTests(unittest.TestCase):
    def parse(self, cells, caption=CAPTION, context=CONTEXT, foot=""):
        return parse_table(
            cells, (0, 0, 320, 100), "test-doc", 12, "6", caption, context, foot, [(11, context)]
        )

    def test_explicit_multiline_dose_columns_and_comparator(self):
        rows = self.parse(
            headers() + row(20, "OS", "", "", "") + row(
                30, "Hazard Ratio (95% CI)", "0.68\n(0.50, 0.90)", "0.59 (0.40, 0.82)"
            ),
            foot="Hazard ratio (Drug A compared to Drug B) from a model",
        )
        self.assertEqual([(r["arm"], r["hr"]) for r in rows], [
            ("dose-2mg-kg-q3w", "0.68"), ("dose-10mg-kg-q3w", "0.59"),
        ])
        for r in rows:
            self.assertEqual(r["comparison"], "drug-a>drug-b")
            self.assertEqual((r["trial_id"], r["population"]), ("NCT00000000", "tps-ge-1"))
            self.assertEqual(r["trial_id_source_page"], 11)
            self.assertIsNone(r["analysis_time"])
        swapped = self.parse(headers() + row(20, "OS", "", "", "") + row(
            30, "HR", "0.59 (0.40, 0.82)", "0.68 (0.50, 0.90)"
        ))
        self.assertEqual([(r["arm"], r["hr"]) for r in swapped], [
            ("dose-2mg-kg-q3w", "0.59"), ("dose-10mg-kg-q3w", "0.68"),
        ])

    def test_single_value_spanning_both_arms_is_shared(self):
        cells = [cell(0, 0, 80, 10, ""), cell(80, 0, 160, 10, "A combination\n(n=30)"),
                 cell(160, 0, 320, 10, "B comparison\n(n=30)"),
                 cell(0, 20, 320, 30, "Progression-free Survival (PFS)"),
                 cell(0, 30, 80, 50, "Hazard ratio\n(95% CI)"),
                 cell(80, 30, 320, 50, "0.74\n(0.51, 0.88)")]
        rows = self.parse(cells)
        self.assertEqual([(r["arm"], r["endpoint"], r["assessment"]) for r in rows],
                         [("shared", "pfs", "bicr")])
        self.assertIsNone(rows[0]["comparison"])

    def test_same_hr_keeps_distinct_anchors(self):
        rows = self.parse(headers() + row(20, "OS", "", "", "") +
                          row(30, "HR", "0.67 (0.40, 0.90)", "0.67 (0.50, 0.91)"))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["hr"], rows[1]["hr"])
        self.assertNotEqual(rows[0]["bbox"], rows[1]["bbox"])
        self.assertTrue(all(r["comparison"] is None for r in rows))

    def test_unqualified_and_partial_spans_not_assigned(self):
        base = headers() + row(20, "OS", "", "", "") + [cell(0, 30, 80, 40, "HR")]
        self.assertEqual(self.parse(base + [cell(120, 30, 190, 40, "0.60 (0.35, 0.95)")]), [])
        unchecked = base[:1] + base[4:] + [cell(80, 30, 160, 40, "0.60 (0.35, 0.95)")]
        self.assertEqual(self.parse(unchecked), [])

    def test_vertical_wrap_and_no_carry_from_other_metrics(self):
        cells = headers() + row(20, "OS", "", "", "") + [
            cell(0, 30, 80, 55, "HR"), cell(80, 30, 160, 42, "0.74"),
            cell(80, 42, 160, 55, "(0.51, 0.88)"),
        ] + row(56, "Median", "0.82 (0.6, 0.9)", "0.78 (0.4, 0.9)")
        self.assertEqual([(r["arm"], r["hr"], r["bbox"][3]) for r in self.parse(cells)],
                         [("dose-2mg-kg-q3w", "0.74", 55)])
        self.assertEqual(self.parse(headers() + row(30, "HR", "0.74 (0.5, 0.9)", "-")), [])

    def test_caption_context_not_borrowed_from_other_trial(self):
        rows = self.parse(
            headers() + row(20, "OS", "", "", "") + row(30, "HR", "0.70 (0.5, 0.9)", "-"),
            caption="Table 6: subgroup at TPS ≥50% in SECOND-234", context=CONTEXT,
        )
        self.assertEqual(rows[0]["trial"], "SECOND-234")
        self.assertIsNone(rows[0]["trial_id"])
        self.assertEqual(rows[0]["population"], "tps-ge-50")

    def test_endpoint_band_ends_at_footnote_mark(self):
        rows = self.parse(
            headers() + row(20, "OS", "", "", "") + row(30, "HR", "0.66 (0.50, 0.9)", "-")
            + row(40, "Progression-free Survivala", "", "", "")
            + row(50, "HR", "0.63 (0.51, 0.85)", "-")
        )
        self.assertEqual([(r["endpoint"], r["hr"]) for r in rows], [
            ("os", "0.66"), ("pfs", "0.63"),
        ])

    def test_registry_spacing_and_nearest_duplicate_source_page(self):
        for space in ("", " ", " \t ", "\u00a0"):
            with self.subTest(space=space):
                rows = [(17, "EXAMPLE-123 (NCT87654321)"),
                        (18, "EXAMPLE 123 [NCT12345678]"),
                        (19, f"EXAMPLE-123 (NCT{space}12345678)")]
                self.assertEqual(find_trial(CAPTION, rows, 20), ("EXAMPLE-123", "NCT12345678", 19))

    def test_registry_no_line_or_page_join_and_no_unlinked_ids(self):
        rows = [
            (18, "EXAMPLE-123 (NCT"), (19, "12345678)"),
            (19, "EXAMPLE-123 (NCT\n12345678)"),
            (19, "EXAMPLE-123\n(NCT12345678)"),
            (19, "OTHER-123 (NCT12345678)"),
            (19, "OTHER-EXAMPLE-123 (NCT12345678)"),
            (19, "(NCT12345678) EXAMPLE-123"),
            (19, "EXAMPLE-123 (NCT1234567)"),
            (19, "EXAMPLE-123 (NCT123456789)"),
            (19, "EXAMPLE-123 (NCT12345678]"),
        ]
        for pair in rows:
            with self.subTest(pair=pair):
                self.assertEqual(find_trial(CAPTION, [pair], 20), ("EXAMPLE-123", None, None))
        self.assertEqual(find_trial(CAPTION, rows, 20), ("EXAMPLE-123", None, None))

    def test_conflicting_registry_and_ambiguous_trial_caption_withhold(self):
        pairs = [(18, "EXAMPLE-123 (NCT12345678)"), (19, "EXAMPLE 123 (NCT 87654321)")]
        self.assertEqual(find_trial(CAPTION, pairs, 20), ("EXAMPLE-123", None, None))
        self.assertEqual(find_trial("Table 6: EXAMPLE-123 and OTHER-456", pairs, 20),
                         (None, None, None))

    def test_anchored_colon_and_period_captions_only(self):
        for text, number in ((" Table 12. Results", "12"), ("\u00a0Table 9A: Results", "9A")):
            with self.subTest(text=text):
                self.assertEqual(caption_number(text), number)
        for text in ("See Table 12. Results", "Table 12.3 Results", "Table 12. 3 Results",
                     "Table 9 Tables", "Reference ID: 123Table 5: Results"):
            with self.subTest(text=text):
                self.assertIsNone(caption_number(text))

    def test_explicit_efs_bands_and_no_prose_context(self):
        for text in ("EFS", "EFS*", "Event-Free Survival (EFS)†", "Event-free survival^a"):
            with self.subTest(text=text):
                self.assertEqual(endpoint(text), "efs")
        for text in ("Other EFS endpoints", "EFS in a later analysis", "EFS-like", "EFSA"):
            with self.subTest(text=text):
                self.assertIsNone(endpoint(text))
        rows = self.parse(
            headers() + row(20, "EFS*", "", "", "")
            + row(30, "Hazard Ratio (95% CI)†", "0.68 (0.50, 0.90)", "-")
        )
        self.assertEqual([(r["endpoint"], r["ci_level_pct"]) for r in rows], [("efs", "95")])
        self.assertEqual(self.parse(
            headers() + row(20, "EFS in a later analysis", "", "", "")
            + row(30, "HR", "0.68 (0.50, 0.90)", "-")
        ), [])

    def test_ci_level_only_from_bound_hr_label_or_cell(self):
        base = headers() + row(20, "OS", "", "", "")
        for label, estimate, expected in (
            ("HR", "0.68 (0.50, 0.90)", None),
            ("HR", "0.68 (90% confidence interval: 0.50, 0.90)", "90"),
            ("HR (95% CI)", "0.68 (95.0% CI: 0.50, 0.90)", "95"),
            ("HR (95% CI)", "0.68 (90% CI: 0.50, 0.90)", None),
            ("HR (100% CI)", "0.68 (0.50, 0.90)", None),
            ("HR (95% power)", "0.68 (0.50, 0.90)", None),
        ):
            with self.subTest(label=label, estimate=estimate):
                rows = self.parse(base + row(25, "Median (97.5% CI)", "", "", "")
                                  + row(40, label, estimate, "-"))
                self.assertEqual([r["ci_level_pct"] for r in rows], [expected])

    def test_split_header_binds_only_adjacent_exact_columns(self):
        cells = row(0, "", "Treatment Alpha", "Treatment Beta", "Comparator Gamma")
        cells += row(10, "Overall Survival1", "N=21", "N=22", "N=23")
        cells += row(20, "Hazard ratio3 (95% CI)", "0.66 (0.50, 0.90)", "-", "-")
        cells += row(30, "Progression-Free Survival1,2", "N=21", "N=22", "N=23")
        cells += row(40, "Hazard ratio³ (95% CI)", "-", "0.75 (0.60, 0.90)", "-")
        stages = {}
        out = parse_table(cells, (0, 0, 320, 100), "test-doc", 12, "6", "Unknown scope", stages=stages)
        self.assertEqual([(r["arm"], r["endpoint"], r["hr"]) for r in out],
                         [("arm-1", "os", "0.66"), ("arm-2", "pfs", "0.75")])
        self.assertEqual(stages["header_mode"], "split_row")
        self.assertEqual((stages["endpoint_rows"], stages["ci_cells"], stages["arm_bound_cells"]),
                         (2, 2, 2))
        for r in out:
            for field in ("trial", "trial_id", "population", "comparison"):
                self.assertIsNone(r[field])

    def test_split_header_refuses_missing_misaligned_collapsed_or_extra_columns(self):
        header = row(0, "", "Treatment Alpha", "Treatment Beta", "Comparator Gamma")
        counts = row(10, "Overall Survival", "N=21", "N=22", "N=23")
        values = row(20, "Hazard ratio3", "0.66 (0.50, 0.90)", "-", "-")
        for bad in (
            header + row(10, "Overall Survival", "N=21", "-", "N=23"),
            header + row(10, "Overall Survival", "N=21", "N=0", "N=23"),
            header + [counts[0], cell(82, 10, 160, 20, "N=21"), *counts[2:]],
            header + [counts[0], cell(80, 10, 240, 20, "N=21 N=22"), counts[3]],
            header + [*counts, cell(320, 10, 390, 20, "N=24")],
            [*header[:2], cell(160, 0, 320, 10, "Treatment Beta and Gamma")] + counts,
            [*header[:2], cell(158, 0, 240, 10, "Treatment Beta"), header[3]] + counts,
            header + [cell(0, 7, 80, 8, "unrelated subtitle")] + counts,
            header + row(13, "Overall Survival", "N=21", "N=22", "N=23"),
        ):
            with self.subTest(bad=bad):
                self.assertEqual(self.parse(bad + values), [])

    def test_unrelated_group_stops_band_and_prose_is_not_a_label(self):
        cells = headers() + row(15, "Overall Survival2", "", "", "")
        cells += row(25, "Hazard ratio 2025", "0.66 (0.50, 0.90)", "-", "-")
        cells += row(35, "Hazard ratio improved in this group", "0.66 (0.50, 0.90)", "-", "-")
        cells += row(45, "Median", "0.50 (0.40, 0.70)", "-", "-")
        cells += row(55, "Hazard ratio³", "0.62 (0.50, 0.90)", "-", "-")
        cells += row(65, "Objective Response Rate1,2,7", "", "", "")
        cells += row(75, "Hazard ratio3", "0.77 (0.50, 0.90)", "-", "-")
        cells += row(85, "Progression-Free Survival1,2", "", "", "")
        cells += row(95, "Hazard ratio3", "0.73 (0.50, 0.90)", "-", "-")
        self.assertEqual([(r["endpoint"], r["hr"]) for r in self.parse(cells)],
                         [("os", "0.62"), ("pfs", "0.73")])
        self.assertIsNone(endpoint("Overall survival improved"))
        self.assertIsNone(endpoint("OS2025"))
        self.assertEqual(endpoint("EFS¹,²"), "efs")

    def test_word_window_rejects_straddling_words_and_stops_before_figure(self):
        lines = [
            {"text": " Table 9. Trial results", "top": 4, "bottom": 10},
            {"text": "Overall Survival", "top": 15, "bottom": 20},
            {"text": "Figure 2. Later analysis", "top": 50, "bottom": 58},
        ]
        window = caption_window(lines, 0, (0, 0, 320, 100))
        self.assertEqual(window, (0, 10, 320, 50))

        def word(text, left, right, y, bottom=None):
            return {"text": text, "x0": left, "x1": right,
                    "top": y, "bottom": y + 5 if bottom is None else bottom}

        words = [
            word("caption", 12, 49, 8, 11),
            word("Overall", 10, 45, 15), word("Survival", 47, 76, 15),
            word("Hazard", 10, 44, 27), word("ratio", 47, 68, 27),
            word("0.68", 170, 192, 27), word("(0.50,", 197, 224, 27), word("0.90)", 227, 256, 27),
            word("beyond", 12, 46, 48, 51),
        ]
        counters, obs = word_window_scan(words, window, [(0, 10, 100, 25)])
        self.assertEqual((counters["word_count"], counters["row_count"]), (7, 2))
        self.assertEqual(counters["endpoint_inside_cells"], 1)
        self.assertEqual(counters["hr_outside_cells"], 1)
        self.assertEqual(counters["same_line_hr_ci"], 1)
        self.assertEqual(obs, [{"hr": "0.68", "ci_low": "0.50", "ci_high": "0.90",
                                "has_preceding_explicit_band": True}])
        self.assertFalse(counters["two_bands_confirmed"])
        self.assertEqual(word_window_scan(words, None, [])[0]["scan_status"], "invalid_boundary")

    def test_word_bands_require_repeated_disjoint_count_alignment(self):
        def word(text, left, right, y):
            return {"text": text, "x0": left, "x1": right, "top": y, "bottom": y + 5}

        words = [
            word("Compound Alpha", 110, 179, 10), word("Compound Beta", 220, 279, 10),
            word("OS", 10, 27, 21), word("N=22", 122, 150, 21), word("N=20", 235, 260, 21),
            word("PFS", 10, 30, 42), word("N=22", 123, 151, 42), word("N=20", 235, 260, 42),
        ]
        bounds = (0, 0, 320, 100)
        self.assertTrue(word_window_scan(words, bounds, [])[0]["two_bands_confirmed"])
        self.assertFalse(word_window_scan(words[:5], bounds, [])[0]["two_bands_confirmed"])
        shifted = [*words[:-1], word("N=20", 242, 267, 42)]
        self.assertFalse(word_window_scan(shifted, bounds, [])[0]["two_bands_confirmed"])

    def test_word_observation_without_explicit_band_or_same_line_is_withheld(self):
        def word(text, left, right, y):
            return {"text": text, "x0": left, "x1": right, "top": y, "bottom": y + 5}

        words = [word("HR", 10, 32, 27), word("0.68 (0.50, 0.90)", 170, 223, 27)]
        bounds = (0, 0, 320, 100)
        stage, observations = word_window_scan(words, bounds, [])
        self.assertEqual(stage["same_line_hr_ci"], 1)
        self.assertEqual(observations, [])
        split = [word("OS", 10, 34, 15), word("HR", 10, 32, 27),
                 word("0.68 (0.50, 0.90)", 170, 223, 36)]
        stage, observations = word_window_scan(split, bounds, [])
        self.assertEqual(stage["same_line_hr_ci"], 0)
        self.assertEqual(observations, [])

    def test_strict_value_syntax(self):
        self.assertEqual(values("1.2 [1.01 to 2.3]"), ("1.2", "1.01", "2.3"))
        for raw in ("nan (0.1, 0.9)", "0.6 (0.7, 0.9)", "0.0 (0.0, 0.9)", "0.5 (0.2, 0.6)%"):
            with self.subTest(raw=raw):
                self.assertIsNone(values(raw))
