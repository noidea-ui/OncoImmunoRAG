"""Opt-in geometry-only HR table candidates. No network, OCR, or source text output."""

from __future__ import annotations

import math
import re
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from statistics import median
from typing import Any

Box = tuple[float, float, float, float]
NUMBER = r"(?:[0-9]{1,6}(?:\.[0-9]{1,8})?|\.[0-9]{1,8})"
CI_UNIT = r"(?:CI\b|confidence\s+interval\b)"
CI_LEVEL = re.compile(rf"(?<![\d.,+\-−])([0-9]{{1,3}}(?:\.[0-9]{{1,4}})?)\s*%\s*{CI_UNIT}", re.I)
VALUE = re.compile(
    rf"^\s*({NUMBER})\s*[\[(]\s*(?:[0-9]{{1,3}}(?:\.[0-9]{{1,4}})?\s*%\s*"
    rf"{CI_UNIT}\s*[:=,]?\s*)?({NUMBER})\s*(?:,|[-–—−]|\bto\b)\s*"
    rf"({NUMBER})\s*[\])]\s*$", re.I
)
NUMBERED_MARK = r"(?:[1-9](?:\s*,\s*[1-9]){0,3}|[⁰¹²³⁴⁵⁶⁷⁸⁹](?:\s*,\s*[⁰¹²³⁴⁵⁶⁷⁸⁹]){0,3})"
SYMBOL_MARK = r"(?:[†‡*¶§#Þß]+(?:\s*,\s*[†‡*¶§#Þß]+){0,3}|\^[a-z])"
MARK = rf"(?:{NUMBERED_MARK}|{SYMBOL_MARK})"
HR = re.compile(
    rf"^(?:hazard\s+ratio|HR)\s*(?:{MARK}|[a-z])?"
    rf"(?:\s*\([^()]{{1,60}}\)\s*(?:{MARK}|[a-z])?)?$",
    re.I,
)
OTHER_METRIC = re.compile(r"^(?:median|p[- ]?value|events|death|response|rate)\b", re.I)
ARM_EVIDENCE = re.compile(r"(?:\bn\s*=\s*\d+|\b\d+(?:\.\d+)?\s*mg\b|\bplacebo\b)", re.I)
DOSE = re.compile(r"\b(\d+(?:\.\d+)?)\s*mg\s*/\s*(kg|m[²2])\b", re.I)
FREQUENCY = re.compile(r"\b(?:every\s+|q\s*)(\d+)\s*(?:weeks?\b|w\b)", re.I)
REF = re.compile(r"^[-–—−\s]+$")
CAPTION = re.compile(
    r"^[ \t\u00a0]*Table[ \t\u00a0]+([0-9]{1,4}[A-Za-z]?)[ \t\u00a0]*(?::|\.(?![ \t\u00a0]*[0-9]))",
    re.I,
)
HSPACE = r"[ \t\u00a0]"
TRIAL = re.compile(
    rf"(?<![A-Za-z0-9-])([A-Z]{{3,15}}(?:-[A-Z]{{2,15}}){{0,2}})"
    rf"{HSPACE}*-?{HSPACE}*([0-9]{{2,5}})\b"
)
TRIAL_REG = re.compile(
    rf"{TRIAL.pattern}{HSPACE}*(?:(?P<paren>\()|\[){HSPACE}*"
    rf"NCT{HSPACE}*(?P<registry>[0-9]{{8}}){HSPACE}*(?(paren)\)|\])"
)
POP = re.compile(r"\bTPS\s*(?:≥|>=|⩾|at least)\s*(\d{1,3})\s*%", re.I)
POP_ALL = re.compile(r"\ball\s+randomi[sz]ed\b|\bintention[- ]to[- ]treat\b|\bITT\b", re.I)
COMPARE = re.compile(
    r"(?:hazard\s+ratio|\bHR\b)\s*\(\s*([A-Za-z][A-Za-z0-9 +.-]{0,40}?)\s+"
    r"compared\s+(?:to|with)\s+([A-Za-z][A-Za-z0-9 +.-]{0,40}?)\s*\)", re.I
)
ENDPOINT_BANDS = {
    key: re.compile(
        rf"^(?:{short}\s*(?:{MARK})?|{name}(?:\s*\(\s*{short}\s*\))?"
        rf"\s*(?:{MARK}|[a-z])?)$",
        re.I,
    )
    for key, short, name in (
        ("os", "OS", r"Overall Survival"),
        ("pfs", "PFS", r"Progression[- ]Free Survival"),
        ("dfs", "DFS", r"Disease[- ]Free Survival"),
        ("efs", "EFS", r"Event[- ]Free Survival"),
    )
}
NON_HR_BAND = re.compile(
    r"^(?:Objective Response Rate|Overall Response Rate|Duration of Response|"
    r"Pathologic Complete Response|Safety)(?:\s*\((?:ORR|DOR|pCR)\))?"
    rf"\s*(?:{MARK}|[a-z])?$",
    re.I,
)
STANDALONE_N = re.compile(r"^N\s*=\s*[1-9][0-9]{0,8}$", re.I)
ALIGN_TOLERANCE = 1.5
PFS_ASSESSOR = re.compile(
    r"(?:\bPFS\b|progression[- ]free\s+survival)[^.]{0,70}?"
    r"(?:assessed|reviewed)\s+by\s+(?:an?\s+)?(?:BICR\b|blinded independent central review\b)", re.I
)


@dataclass(frozen=True)
class Cell:
    box: Box
    text: str


@dataclass(frozen=True)
class Arm:
    box: Box
    label: str
    key: str


def compact(text: str) -> str:
    return " ".join(text.split())


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def endpoint(text: str) -> str | None:
    text = compact(text)
    return next((key for key, pattern in ENDPOINT_BANDS.items() if pattern.match(text)), None)


def width(box: Box) -> float:
    return box[2] - box[0]


def overlap(a: Box, b: Box) -> float:
    return max(0.0, min(a[2], b[2]) - max(a[0], b[0]))


def row_lines(cells: Iterable[Cell]) -> list[list[Cell]]:
    out: list[list[Cell]] = []
    for cell in sorted(cells, key=lambda item: (item.box[1], item.box[0])):
        if not out or abs(out[-1][0].box[1] - cell.box[1]) > 1.5:
            out.append([cell])
        else:
            out[-1].append(cell)
    return [sorted(row, key=lambda item: item.box[0]) for row in out]


def arm_key(text: str, index: int) -> str:
    dose = DOSE.search(text)
    frequency = FREQUENCY.search(text)
    if dose and frequency:
        number = format(Decimal(dose[1]).normalize(), "f")
        unit = dose[2].lower().replace("²", "2")
        return f"dose-{number}mg-{unit}-q{frequency[1]}w"
    return f"arm-{index}"


def header_arms(rows: list[list[Cell]], table_box: Box) -> list[Arm]:
    for row in rows:
        if any(endpoint(cell.text) or HR.match(compact(cell.text)) for cell in row[:1]):
            break
        # A header has distinct arm boxes with named treatment plus enrollment/dose markers.
        options = [cell for cell in row if cell.box[0] > table_box[0] + 1
                   and ARM_EVIDENCE.search(compact(cell.text))
                   and re.search(r"[a-z]{3}", cell.text, re.I)]
        if len(options) < 2 or any(overlap(a.box, b.box) > 1 for a, b in zip(options, options[1:])):
            continue
        arms = [Arm(cell.box, compact(cell.text), arm_key(compact(cell.text), pos))
                for pos, cell in enumerate(options, 1)]
        if len({arm.key for arm in arms}) == len(arms):
            return arms
    return []


def split_header_arms(rows: list[list[Cell]], table_box: Box) -> list[Arm]:
    """Pair only immediately adjacent name cells and first endpoint N cells."""
    first = next((i for i, row in enumerate(rows) if row
                  and row[0].box[0] - table_box[0] <= ALIGN_TOLERANCE
                  and endpoint(row[0].text)), None)
    if first is None or first == 0:
        return []
    band = rows[first]
    titles = [cell for cell in rows[first - 1] if cell.box[0] > table_box[0] + ALIGN_TOLERANCE]
    counts = band[1:]
    if len(titles) < 2 or len(titles) != len(counts):
        return []
    labels = [compact(cell.text) for cell in titles]
    if (len({label.casefold() for label in labels}) != len(labels)
            or any(not re.search(r"[A-Za-z]{3}", label) or HR.match(label)
                   or endpoint(label) or STANDALONE_N.fullmatch(label) for label in labels)
            or any(not STANDALONE_N.fullmatch(compact(cell.text)) for cell in counts)):
        return []
    for group in (titles, counts):
        if (any(width(cell.box) <= 2 * ALIGN_TOLERANCE for cell in group)
                or any(overlap(a.box, b.box) > 0 for a, b in zip(group, group[1:]))):
            return []
    if any(overlap(band[0].box, item.box) > 0 for item in counts):
        return []
    arms = []
    for index, (title, count, label) in enumerate(zip(titles, counts, labels, strict=True), 1):
        aligned = [
            other for other in counts
            if abs(title.box[0] - other.box[0]) <= ALIGN_TOLERANCE
            and abs(title.box[2] - other.box[2]) <= ALIGN_TOLERANCE
            and abs(title.box[3] - other.box[1]) <= ALIGN_TOLERANCE
        ]
        if len(aligned) != 1 or aligned[0] is not count:
            return []
        arms.append(Arm(title.box, label, arm_key(label, index)))
    return arms if len({arm.key for arm in arms}) == len(arms) else []


def assign_arm(box: Box, arms: list[Arm]) -> str | None:
    if not arms or width(box) <= 0:
        return None
    covered = [arm for arm in arms if overlap(box, arm.box) > 2]
    if len(covered) == len(arms) and all(
        overlap(box, arm.box) >= 0.8 * width(arm.box) for arm in arms
    ):
        return "shared"
    if len(covered) == 1 and overlap(box, covered[0].box) >= 0.8 * width(box):
        return covered[0].key
    return None


def values(text: str) -> tuple[str, str, str] | None:
    if match := VALUE.fullmatch(text):
        estimate, lower, upper = [Decimal(x) for x in match.groups()]
        if 0 < lower <= estimate <= upper:
            return str(estimate), str(lower), str(upper)
    return None


def caption_number(text: str) -> str | None:
    match = CAPTION.match(text)
    return match[1] if match else None


def confidence_level(row_label: str, cell_text: str) -> str | None:
    levels = {Decimal(m[1]) for text in (row_label, cell_text) for m in CI_LEVEL.finditer(text)}
    if len(levels) != 1:
        return None
    level = levels.pop()
    return format(level.normalize(), "f") if 0 < level < 100 else None


def find_trial(
    caption: str, registry_lines: Iterable[tuple[int, str]], table_page: int,
) -> tuple[str | None, str | None, int | None]:
    candidates = {f"{m[1]}-{m[2]}" for m in TRIAL.finditer(caption)}
    if len(candidates) != 1:
        return None, None, None
    trial = candidates.pop()
    refs: dict[str, set[int]] = {}
    for page, source in registry_lines:
        if type(page) is not int or page < max(1, table_page - 2) or page > table_page:
            continue
        for line in source.splitlines():
            for match in TRIAL_REG.finditer(line):
                if f"{match[1]}-{match[2]}" == trial:
                    refs.setdefault("NCT" + match["registry"], set()).add(page)
    if len(refs) != 1:
        return trial, None, None
    registry, pages = next(iter(refs.items()))
    return trial, registry, max(pages)


def population(caption: str) -> str | None:
    thresholds = {m[1] for m in POP.finditer(caption)}
    if len(thresholds) == 1:
        return f"tps-ge-{thresholds.pop()}"
    return "itt" if not thresholds and POP_ALL.search(caption) else None


def names_in_direction(foot: str, arms: list[Arm], key: str) -> str | None:
    comparisons = set()
    for match in COMPARE.finditer(compact(foot)):
        numerator, denominator = [
            slug(re.sub(r"^(?:intravenous|oral)\s+", "", value.strip(), flags=re.I))
            for value in match.groups()
        ]
        if not numerator or not denominator or numerator == denominator:
            continue
        numerator_arms = [a for a in arms if f"-{numerator}-" in f"-{slug(a.label)}-"]
        denominator_arms = [a for a in arms if f"-{denominator}-" in f"-{slug(a.label)}-"]
        if any(a.key == key for a in numerator_arms) and len(denominator_arms) == 1:
            if denominator_arms[0].key != key:
                comparisons.add(f"{numerator}>{denominator}")
    return next(iter(comparisons)) if len(comparisons) == 1 else None


def cell_pairs(row: list[Cell], next_row: list[Cell]) -> Iterable[tuple[Cell, tuple[str, ...]]]:
    """Accept an exact estimate and bracketed interval in one cell or vertically wrapped."""
    for cell in row[1:]:
        if REF.fullmatch(cell.text):
            continue
        if result := values(cell.text):
            yield cell, result
            continue
        if not re.fullmatch(rf"\s*{NUMBER}\s*", cell.text):
            continue
        aligned = [other for other in next_row
                   if abs(cell.box[0] - other.box[0]) < 2 and abs(cell.box[2] - other.box[2]) < 2
                   and -1 <= other.box[1] - cell.box[3] <= 3]
        if len(aligned) == 1 and (result := values(cell.text + " " + aligned[0].text)):
            other = aligned[0]
            yield Cell((cell.box[0], cell.box[1], cell.box[2], other.box[3]),
                       cell.text + " " + other.text), result


def parse_table(
    cells: list[Cell], box: Box, document: str, page: int, table: str, caption: str,
    context: str = "", foot: str = "", registry_lines: Iterable[tuple[int, str]] = (),
    stages: dict[str, int | str] | None = None,
) -> list[dict[str, Any]]:
    rows = row_lines(cells)
    arms = header_arms(rows, box)
    header_mode = "same_row" if arms else "none"
    if not arms:
        arms = split_header_arms(rows, box)
        if arms:
            header_mode = "split_row"
    stage = {"header_mode": header_mode, "header_arms": len(arms), "endpoint_rows": 0,
             "hr_labeled_rows": 0, "hr_banded_rows": 0, "ci_cells": 0, "arm_bound_cells": 0}
    trial, registry, registry_page = find_trial(caption, registry_lines, page)
    cohort = population(caption)
    band = None
    out = []
    for i, row in enumerate(rows):
        if not row or row[0].box[0] - box[0] > 4:
            continue
        label = compact(row[0].text)
        if recognized := endpoint(label):
            band = recognized
            stage["endpoint_rows"] += 1
            continue
        if NON_HR_BAND.fullmatch(label):
            band = None
            continue
        if not HR.match(label) or OTHER_METRIC.match(label):
            continue
        stage["hr_labeled_rows"] += 1
        if not band:
            continue
        stage["hr_banded_rows"] += 1
        following = rows[i + 1] if i + 1 < len(rows) else []
        if following and (OTHER_METRIC.match(compact(following[0].text))
                          or HR.match(compact(following[0].text)) or endpoint(following[0].text)
                          or NON_HR_BAND.fullmatch(compact(following[0].text))):
            following = []
        weighted: dict[str, list[tuple[Cell, tuple[str, ...]]]] = {}
        for cell, nums in cell_pairs(row, following):
            stage["ci_cells"] += 1
            if key := assign_arm(cell.box, arms):
                stage["arm_bound_cells"] += 1
                weighted.setdefault(key, []).append((cell, nums))
        # Do not silently select one competing value for the same arm in the same row.
        for key, found in weighted.items():
            if len(found) != 1:
                continue
            cell, (hr, low, high) = found[0]
            assessor = (
                "bicr" if band == "pfs" and PFS_ASSESSOR.search(context) else None
            )
            out.append({
                "document": document, "page": page, "table": table, "arm": key,
                "endpoint": band, "assessment": assessor,
                "hr": hr, "ci_low": low, "ci_high": high,
                "ci_level_pct": confidence_level(row[0].text, cell.text),
                "trial": trial, "trial_id": registry, "trial_id_source_page": registry_page,
                "population": cohort,
                "comparison": names_in_direction(foot, arms, key),
                "analysis_time": None,
                "bbox": [round(x, 1) for x in cell.box],
            })
    if stages is not None:
        stages.update(stage)
    return out


WORD_LIMIT = 5000
WINDOW_WORD_LIMIT = 3500
WINDOW_ROW_LIMIT = 240
OBSERVATION_LIMIT = 24
WORD_BASELINE_TOLERANCE = 2.5
WORD_SEGMENT_GAP = 10.0
SECTION_BOUNDARY = re.compile(
    r"^\s*(?:(?:Figure|Fig\.?)\s+[0-9]{1,4}[A-Za-z]?\s*[:.]|"
    r"(?:Section|Chapter)\s+[0-9]+\b|[1-9][0-9]?(?:\.[0-9]{1,2})?\s+[A-Z][A-Z -]{4,}$|"
    r"Footnotes?\s*:)", re.I
)


def contains(outer: Box, inner: Box) -> bool:
    return outer[0] <= inner[0] < inner[2] <= outer[2] and outer[1] <= inner[1] < inner[3] <= outer[3]


def extent(cells: list[Cell]) -> Box:
    return (min(c.box[0] for c in cells), min(c.box[1] for c in cells),
            max(c.box[2] for c in cells), max(c.box[3] for c in cells))


def caption_window(
    lines: list[dict[str, Any]], caption_index: int, page_box: Box,
) -> Box | None:
    start = lines[caption_index]["bottom"]
    end = page_box[3]
    for line in lines[caption_index + 1:]:
        if line["top"] >= start and (
            caption_number(line["text"]) is not None or SECTION_BOUNDARY.match(line["text"])
        ):
            end = min(end, line["top"])
            break
    if not (math.isfinite(start) and math.isfinite(end) and page_box[1] <= start < end):
        return None
    return page_box[0], float(start), page_box[2], float(end)


def _word_lines(words: list[Cell]) -> list[list[Cell]]:
    out: list[list[Cell]] = []
    for cell in sorted(words, key=lambda x: (x.box[3], x.box[1], x.box[0])):
        if (not out or cell.box[3] - out[-1][0].box[3] > WORD_BASELINE_TOLERANCE
                or abs(cell.box[1] - out[-1][0].box[1]) > WORD_BASELINE_TOLERANCE):
            out.append([cell])
        else:
            out[-1].append(cell)
    return [sorted(row, key=lambda x: x.box[0]) for row in out]


def _word_segments(words: list[Cell]) -> list[list[Cell]]:
    segments: list[list[Cell]] = []
    for word in words:
        if not segments or word.box[0] - segments[-1][-1].box[2] >= WORD_SEGMENT_GAP:
            segments.append([word])
        else:
            segments[-1].append(word)
    return segments


def _words_text(words: list[Cell]) -> str:
    return compact(" ".join(word.text for word in words))


def _endpoint_anchor(words: list[Cell]) -> tuple[list[Cell], tuple[Box, ...]] | None:
    # Separate N counts only by observed horizontal gaps, not visual rank or proximity.
    groups = _word_segments(words)
    if not groups or endpoint(_words_text(groups[0])) is None:
        return None
    trailing = groups[1:]
    if trailing and not all(STANDALONE_N.fullmatch(_words_text(group)) for group in trailing):
        return None
    return groups[0], tuple(extent(group) for group in trailing)


def _hr_anchor(words: list[Cell]) -> tuple[list[Cell], tuple[str, str, str] | None] | None:
    labels = [i for i in range(1, min(len(words), 14) + 1) if HR.fullmatch(_words_text(words[:i]))]
    if not labels:
        return None
    # Prefer the complete label, including explicit CI/footnote tokens, if present.
    n = labels[-1]
    result = values(_words_text(words[n:])) if n < len(words) else None
    return words[:n], result


def confirmed_word_bands(
    rows: list[list[Cell]], endpoints: list[tuple[int, tuple[Box, ...]]],
) -> bool:
    if not endpoints:
        return False
    # Only the first recognized endpoint may anchor the immediately preceding header.
    first, count_boxes = endpoints[0]
    if first < 1 or len(count_boxes) != 2:
        return False
    headings = _word_segments(rows[first - 1])
    if len(headings) != 2:
        return False
    names = [_words_text(group) for group in headings]
    if (len({name.casefold() for name in names}) != 2
            or any(not re.search(r"[A-Za-z]{3}", name) or re.search(r"[0-9]", name)
                   or endpoint(name) or HR.match(name) for name in names)):
        return False
    left, right = [extent(group) for group in headings]
    if left[2] >= right[0] or left[3] > count_boxes[0][1] or right[3] > count_boxes[1][1]:
        return False

    def inside_pairs(boxes: tuple[Box, ...]) -> bool:
        if len(boxes) != 2 or boxes[0][2] >= boxes[1][0]:
            return False
        return all(title[0] <= count[0] < count[2] <= title[2]
                   for title, count in zip((left, right), boxes, strict=True))

    if not inside_pairs(count_boxes):
        return False
    # Two distinct recognized endpoint/count rows must repeat the same two count alignments.
    return sum(
        inside_pairs(boxes) and all(
            abs(now[0] - before[0]) <= ALIGN_TOLERANCE
            and abs(now[2] - before[2]) <= ALIGN_TOLERANCE
            for now, before in zip(boxes, count_boxes, strict=True)
        )
        for _, boxes in endpoints
    ) >= 2


def word_window_scan(
    words: list[dict[str, Any]], bounds: Box | None, grid: list[Box],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """One bounded diagnostic. Word/edge overlap cannot promote a geometry candidate."""
    stage: dict[str, Any] = {
        "scan_status": "scanned", "word_count": 0, "row_count": 0,
        "endpoint_inside_cells": 0, "endpoint_outside_cells": 0, "hr_inside_cells": 0,
        "hr_outside_cells": 0, "same_line_hr_ci": 0, "two_bands_confirmed": False,
        "observations_emitted": 0,
    }
    if bounds is None:
        stage["scan_status"] = "invalid_boundary"
        return stage, []
    if len(words) > WORD_LIMIT:
        stage["scan_status"] = "page_word_limit"
        return stage, []
    kept = []
    for word in words:
        box = (word["x0"], word["top"], word["x1"], word["bottom"])
        if all(math.isfinite(x) for x in box) and contains(bounds, box):
            kept.append(Cell(box, word["text"]))
    stage["word_count"] = len(kept)
    if len(kept) > WINDOW_WORD_LIMIT:
        stage["scan_status"] = "window_word_limit"
        return stage, []
    rows = _word_lines(kept)
    stage["row_count"] = len(rows)
    if len(rows) > WINDOW_ROW_LIMIT:
        stage["scan_status"] = "window_row_limit"
        return stage, []
    endpoints = []
    observations = []
    last_band = False
    for i, words_row in enumerate(rows):
        if details := _endpoint_anchor(words_row):
            anchor, counts = details
            slot = "inside" if any(contains(cell, extent(anchor)) for cell in grid) else "outside"
            stage[f"endpoint_{slot}_cells"] += 1
            endpoints.append((i, counts))
            last_band = True
            continue
        left = _word_segments(words_row)[0]
        if NON_HR_BAND.fullmatch(_words_text(left)):
            last_band = False
            continue
        if attached := _hr_anchor(words_row):
            anchor, scalar = attached
            slot = "inside" if any(contains(cell, extent(anchor)) for cell in grid) else "outside"
            stage[f"hr_{slot}_cells"] += 1
            if scalar is not None:
                stage["same_line_hr_ci"] += 1
                if last_band:
                    hr, low, high = scalar
                    observations.append({"hr": hr, "ci_low": low, "ci_high": high,
                                         "has_preceding_explicit_band": True})
    stage["two_bands_confirmed"] = confirmed_word_bands(rows, endpoints)
    if len(observations) > OBSERVATION_LIMIT:
        stage["scan_status"] = "observation_limit"
        return stage, []
    stage["observations_emitted"] = len(observations)
    return stage, observations


def _lines(page: Any) -> list[dict[str, Any]]:
    return page.extract_text_lines(layout=False, return_chars=False)


def page_tables(
    page: Any, nearby_pages: Iterable[Any], document: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    lines = _lines(page)
    registry_lines = [(prior.page_number, line["text"])
                      for prior in nearby_pages for line in _lines(prior)]
    context = " ".join(text for _, text in registry_lines)
    caps = []
    for idx, line in enumerate(lines):
        table_id = caption_number(line["text"])
        if table_id is not None:
            consecutive = [line["text"]]
            if idx + 1 < len(lines) and consecutive[0].count("(") > consecutive[0].count(")"):
                consecutive.append(lines[idx + 1]["text"])
            caps.append((idx, float(line["top"]), table_id, compact(" ".join(consecutive))))
    records, shapes = [], []
    selected = set()
    opened_grid_cells: dict[tuple[int, str], list[Box]] = {}
    with_semantics: set[tuple[int, str]] = set()
    candidates = page.find_tables()
    for table in sorted(candidates, key=lambda item: item.bbox[1]):
        box = table.bbox
        matches = [cap for cap in caps if -3 <= box[1] - cap[1] <= 115]
        if not matches:
            continue
        idx, _, number, caption = max(matches, key=lambda cap: cap[1])
        if (idx, number) in selected:
            continue
        selected.add((idx, number))
        table_rows = table.extract()
        cells = [Cell(cell, value or "") for row, values_row in zip(table.rows, table_rows)
                 for cell, value in zip(row.cells, values_row) if cell is not None]
        before = " ".join(line["text"] for line in lines[:idx])
        end = min((cap[1] for cap in caps if cap[0] > idx), default=box[3] + 90)
        foot = " ".join(line["text"] for line in lines if box[3] - 1 <= line["top"] < end)
        same_page_lines = [(page.page_number, line["text"]) for line in lines[:idx]]
        stages: dict[str, int | str] = {}
        result = parse_table(cells, box, document, page.page_number, number, caption,
                             context + " " + before, foot, [*registry_lines, *same_page_lines],
                             stages)
        records.extend(result)
        opened_grid_cells[(idx, number)] = [cell.box for cell in cells]
        if stages["endpoint_rows"] or stages["hr_labeled_rows"]:
            with_semantics.add((idx, number))
        groups = [len(row) for row in row_lines(cells)]
        shapes.append({
            "document": document, "page": page.page_number, "table": number,
            "grid_cells": len(cells), "grid_rows": len(groups),
            "median_cells_per_row": median(groups) if groups else 0,
            **stages,
            "records": len(result),
        })
    eligible = [(idx, number) for idx, _, number, _ in caps
                if sum(cap[2] == number for cap in caps) == 1
                and (idx, number) not in with_semantics]
    if eligible:
        words = page.extract_words(x_tolerance=2, y_tolerance=2, keep_blank_chars=False,
                                   use_text_flow=False)
        for idx, number in eligible:
            window = caption_window(lines, idx, page.bbox)
            stage, raw = word_window_scan(words, window, opened_grid_cells.get((idx, number), []))
            source = {"document": document, "page": page.page_number, "table": number}
            shapes.append({**source, **stage})
            shapes.extend({**source, "unassigned_observation": True, **row} for row in raw)
    shapes.append({"document": document, "page": page.page_number,
                   "caption_count": len(caps), "grid_count": len(candidates)})
    return records, shapes


def extract_window(
    path: Path, document: str, physical_pages: tuple[int, ...],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Extract chosen pages with nearby context only, emitting no publication text."""
    import pdfplumber

    with pdfplumber.open(path) as pdf:
        output, diagnostics = [], []
        for number in physical_pages:
            if type(number) is not int or not 1 <= number <= len(pdf.pages):
                raise ValueError("invalid physical page")
            index = number - 1
            rows, shapes = page_tables(
                pdf.pages[index], pdf.pages[max(index - 2, 0):index], document
            )
            output.extend(rows)
            diagnostics.extend(shapes)
        return output, diagnostics
