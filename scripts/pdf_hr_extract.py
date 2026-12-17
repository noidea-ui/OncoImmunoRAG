"""Conservative scalar candidates from born-digital PDF text, not evidence validation."""

from __future__ import annotations

import argparse
import json
import re
from collections.abc import Iterable
from decimal import Decimal
from pathlib import Path
from typing import Any

MODES = ("plain", "layout")
FIELDS = ("trial_id", "trial_name", "population", "endpoint", "comparison", "analysis_time")
NUM = r"(?:[0-9]{1,6}(?:\.[0-9]{1,8})?|\.[0-9]{1,8})(?![\w]|[.,][0-9]|\s*%)"
# Apply the word boundary to the label, not after a possible closing parenthesis.
HR_LABEL = r"(?:\bhazard[ \t]+ratio\b(?:[ \t]*\([ \t]*HR[ \t]*\))?|\bHR\b)"
HR_VALUE = re.compile(
    rf"{HR_LABEL}(?:[ \t]+for[ \t]+(?P<outcome>[A-Za-z][A-Za-z -]{{0,42}}?))?"
    rf"[ \t]*[,=:]?[ \t]*(?P<hr>{NUM})",
    re.I,
)
HR_END = re.compile(rf"{HR_LABEL}[ \t]*[,=:]?[ \t]*$", re.I)
SCALAR = re.compile(rf"(?P<hr>{NUM})")
CI_KEY = r"(?:confidence[ \t]+interval(?:[ \t]*\[[ \t]*CI[ \t]*\])?|\bCI\b)"
CI = re.compile(
    rf"^[ \t,;(\[]*(?:(?P<level>[0-9]{{1,2}}(?:\.[0-9]+)?)\s*%\s*)?"
    rf"{CI_KEY}[ \t:=,\[(]*(?P<lo>{NUM})\s*(?:to|[-,–—−])\s*(?P<hi>{NUM})",
    re.I,
)
CI_BARE = re.compile(rf"^[ \t]*[(\[](?P<lo>{NUM})\s*(?:to|[-,–—−])\s*(?P<hi>{NUM})", re.I)
CI_HEADER = re.compile(rf"(?:(?P<level>[0-9]{{1,2}}(?:\.[0-9]+)?)\s*%\s*)?{CI_KEY}", re.I)
TRIAL = re.compile(r"\bNCT[0-9]{8}\b", re.I)
DOC = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}\Z")
TABLE = re.compile(r"^\s*(Table|Figure|Fig\.?)\s+([A-Za-z]?[0-9]+[A-Za-z]?)\b", re.I)
LABELED = {
    "trial_id": ("trial id", "registration", "registry id"),
    "trial_name": ("trial name", "study name", "trial", "study"),
    "population": ("population", "subgroup", "analysis set"),
    "endpoint": ("endpoint", "outcome"),
    "comparison": ("comparison", "treatment comparison"),
    "analysis_time": ("data cutoff", "data cut-off", "analysis time", "follow-up", "follow up"),
}
LABEL_FIELD = {label: field for field, names in LABELED.items() for label in names}
LABEL_PATTERN = "|".join(re.escape(s) for s in sorted(LABEL_FIELD, key=len, reverse=True))
LABEL = re.compile(rf"(?<!\w)(?P<label>{LABEL_PATTERN})\s*:\s*(?P<value>[^;|\n]+)", re.I)
OUTCOMES = {
    "OS": r"(?i:\boverall survival\b)|\bOS\b",
    "PFS": r"(?i:\bprogression[- ]free survival\b)|\bPFS\b",
    "DFS": r"(?i:\bdisease[- ]free survival\b)|\bDFS\b",
    "EFS": r"(?i:\bevent[- ]free survival\b)|\bEFS\b",
    "RFS": r"(?i:\brecurrence[- ]free survival\b)|\bRFS\b",
}
POPULATION = re.compile(
    r"\b(?:intention[- ]to[- ]treat|ITT|per[- ]protocol|all randomized patients"
    r"|overall population|safety population|full analysis set)\b",
    re.I,
)
COMPARISON = re.compile(r"[A-Za-z0-9][\w .+()/:-]{0,38}\s+(?:vs\.?|versus)\s+"
                        r"[A-Za-z0-9][\w .+()/:-]{0,38}\Z", re.I)
RANGE_TAIL = re.compile(r"^[ \t]*(?:to\b|[-–—−/])[ \t]*[0-9.]", re.I)
CELLS = re.compile(r"[ \t]{2,}|\|")
TABLE_HR_HEADER = re.compile(r"^(?:hazard ratio|HR)(?:\s*\(([^()]*)\))?$", re.I)
MODAL_HEADERS = {**LABEL_FIELD, "trial registry": "trial_id", "time point": "analysis_time"}


def _positive(raw: str) -> Decimal | None:
    value = Decimal(raw)
    return value if value > 0 else None


def _ci(tail: str, hr: Decimal, column_ci: re.Match[str] | None) -> tuple[str | None, ...]:
    match = CI.match(tail)
    level = match["level"] if match else None
    if match is None and column_ci is not None:
        match = CI_BARE.match(tail)
        level = column_ci["level"]
    elif match is not None and level is None and column_ci is not None:
        level = column_ci["level"]
    if match is None:
        return None, None, None
    low, high = _positive(match["lo"]), _positive(match["hi"])
    if low is None or high is None or not low <= hr <= high:
        return None, None, None
    if level is not None and not 0 < Decimal(level) < 100:
        return None, None, None
    return str(low), str(high), level


def _value(field: str, value: str) -> str | None:
    value = " ".join(value.strip(" \t,;").split()).rstrip(".")
    if not value or len(value) > 85 or HR_VALUE.search(value):
        return None
    if field == "trial_id":
        return value.upper() if TRIAL.fullmatch(value) else None
    if field == "comparison":
        return value if COMPARISON.fullmatch(value) else None
    if field == "endpoint":
        outcomes = [name for name, expr in OUTCOMES.items() if re.search(expr, value)]
        if len(outcomes) == 1:
            return outcomes[0]
        if outcomes:
            return None
    if any(ch in value for ch in ("=", ";", "|")):
        return None
    return value


def _context(prefix: list[str], line: str) -> dict[str, str | None]:
    candidates: dict[str, set[str]] = {field: set() for field in FIELDS}
    for text in [*prefix, line]:
        for match in LABEL.finditer(text):
            field = LABEL_FIELD[match["label"].lower()]
            value = _value(field, match["value"])
            if value is not None:
                candidates[field].add(value)
        candidates["trial_id"].update(match.upper() for match in TRIAL.findall(text))
        for name, expression in OUTCOMES.items():
            if re.search(expression, text):
                candidates["endpoint"].add(name)
        for match in POPULATION.finditer(text):
            candidates["population"].add(_value("population", match[0]) or match[0])
    result = {
        field: next(iter(candidates[field])) if len(candidates[field]) == 1 else None
        for field in FIELDS
    }
    return result


def _split_cells(line: str) -> list[str]:
    return [cell.strip() for cell in CELLS.split(line.strip()) if cell.strip()]


def _starts(line: str, cells: list[str]) -> list[int]:
    offsets = []
    end = 0
    for cell in cells:
        offset = line.find(cell, end)
        offsets.append(offset)
        end = offset + len(cell)
    return offsets


def _header(line: str) -> tuple[list[str], int, re.Match[str] | None, list[int]] | None:
    cells = _split_cells(line)
    if len(cells) < 2:
        return None
    names, hr_index, column_ci = [], -1, None
    for i, cell in enumerate(cells):
        hr = TABLE_HR_HEADER.fullmatch(cell)
        if hr:
            if hr_index >= 0:
                return None
            hr_index = i
            column_ci = CI_HEADER.fullmatch(hr[1]) if hr[1] else None
            if hr[1] and column_ci is None:
                return None
            names.append("hr")
        else:
            field = MODAL_HEADERS.get(cell.lower())
            if field is None or field in names:
                return None
            names.append(field)
    return (names, hr_index, column_ci, _starts(line, cells)) if hr_index >= 0 else None


def _row(
    line: str, header: tuple[list[str], int, re.Match[str] | None, list[int]]
) -> tuple[str, str, int, dict[str, str | None]] | None:
    names, index, _, start_columns = header
    cells = _split_cells(line)
    if len(names) != len(cells):
        return None
    offsets = _starts(line, cells)
    if any(abs(actual - expected) > 8 for actual, expected in zip(offsets, start_columns)):
        return None
    match = SCALAR.match(cells[index])
    if not match:
        return None
    tail = cells[index][match.end():]
    if tail and not (tail.lstrip().startswith(("(", "[", ";")) or CI.match(tail)):
        return None
    column = offsets[index] + 1
    ctx = dict.fromkeys(FIELDS)
    for i, field in enumerate(names):
        if field != "hr":
            ctx[field] = _value(field, cells[i])
    return match["hr"], tail, column, ctx


def _record(
    document: str, mode: str, page: int, start: int, end: int, column: int, hr: Decimal,
    ci: tuple[str | None, ...], ctx: dict[str, str | None], table: str | None,
) -> dict[str, Any]:
    low, high, level = ci
    return {
        "hr": str(hr), "ci_low": low, "ci_high": high, "ci_level_pct": level,
        "page": page, "table": table, **ctx,
        "line_start": start, "line_end": end, "column": column,
        "source_locator": f"{document}/{mode}/p{page}:l{start}-{end}:c{column}",
    }


def extract_page(text: str, page: int, document: str, mode: str) -> list[dict[str, Any]]:
    """Extract on one physical page; preserve line/column positions within this mode."""
    lines = text.splitlines()
    result = []
    header = None
    prefix: list[str] = []
    table = None
    consumed_next = False
    for idx, line in enumerate(lines):
        start = idx + 1
        if consumed_next:
            consumed_next = False
            continue
        if not line.strip():
            header, prefix, table = None, [], None
            continue
        if heading := TABLE.match(line):
            header, prefix = None, []
            kind = "table" if heading[1].lower() == "table" else "figure"
            table = f"{kind}:{heading[2]}"
            continue
        if mode == "layout":
            if new_header := _header(line):
                header, prefix = new_header, []
                continue
            if header is not None:
                row = _row(line, header)
                if row is not None:
                    raw, tail, column, ctx = row
                    if (value := _positive(raw)) is not None:
                        result.append(_record(document, mode, page, start, start, column, value,
                                              _ci(tail, value, header[2]), ctx, table))
                    continue
                header, table = None, None
        end = start
        candidate_line = line
        if HR_END.search(line) and start < len(lines):
            # Join a split value only across an adjacent single text cell.
            following = lines[start]
            if len(_split_cells(following)) == 1 and SCALAR.match(following.lstrip()):
                candidate_line += " " + following.lstrip()
                end, consumed_next = start + 1, True
        matches = list(HR_VALUE.finditer(candidate_line))
        if matches:
            for i, match in enumerate(matches):
                value = _positive(match["hr"])
                if value is None:
                    continue
                stop = matches[i + 1].start() if i + 1 < len(matches) else len(candidate_line)
                tail = candidate_line[match.end():stop]
                if RANGE_TAIL.match(tail):
                    continue
                # Only one claim on the line can inherit nearby explicit labels.
                ctx = _context(prefix, candidate_line[:match.end()]) if len(matches) == 1 else (
                    dict.fromkeys(FIELDS)
                )
                result.append(_record(document, mode, page, start, end, match.start() + 1, value,
                                      _ci(tail, value, None), ctx, table))
            prefix, table = [], None
        elif LABEL.match(line.lstrip()) or TRIAL.fullmatch(line.strip()):
            prefix = (prefix + [line])[-3:]
        else:
            prefix, table = [], None
    return result


def extract_pages(
    pages: Iterable[tuple[int, str | None]], document_id: str, extraction_mode: str
) -> dict[str, Any]:
    """Build the JSON result from 1-indexed physical pages. None denotes a page error."""
    if not DOC.fullmatch(document_id):
        raise ValueError("invalid document ID")
    if extraction_mode not in MODES:
        raise ValueError("invalid extraction mode")
    candidates, errors = [], []
    total = nonempty = 0
    for page, page_text in pages:
        total += 1
        if page_text is None:
            errors.append({"page": page, "code": "page_text_error"})
        elif page_text.strip():
            nonempty += 1
            candidates.extend(extract_page(page_text, page, document_id, extraction_mode))
    return {
        "schema_version": 1, "document_id": document_id, "extraction_mode": extraction_mode,
        "candidates": candidates, "errors": errors,
        "counts": {"physical_pages": total, "nonempty_text_pages": nonempty,
                   "candidates": len(candidates), "errors": len(errors)},
    }


def extract_pdf(path: str | Path, document_id: str, extraction_mode: str) -> dict[str, Any]:
    """Read an existing file on the runner; never downloads or emits page text."""
    from pypdf import PdfReader

    if extraction_mode not in MODES or not DOC.fullmatch(document_id):
        raise ValueError("invalid document ID or extraction mode")

    def read_pages() -> Iterable[tuple[int, str | None]]:
        with Path(path).open("rb") as stream:
            reader = PdfReader(stream, strict=False)
            for page_num in range(1, len(reader.pages) + 1):
                try:
                    value = reader.pages[page_num - 1].extract_text(
                        extraction_mode=extraction_mode
                    )
                except Exception:
                    # Do not publish source text or exception messages.
                    yield page_num, None
                else:
                    yield page_num, value

    return extract_pages(read_pages(), document_id, extraction_mode)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--document-id", required=True)
    parser.add_argument("--mode", choices=MODES, required=True)
    args = parser.parse_args()
    if not DOC.fullmatch(args.document_id):
        parser.error("document ID must be an ASCII slug")
    try:
        result = extract_pdf(args.pdf, args.document_id, args.mode)
    except Exception as error:
        # CLI records a classified file-level error, without a path or source text.
        result = extract_pages((), args.document_id, args.mode)
        result["errors"].append({"page": None, "code": "file_error", "type": type(error).__name__})
        result["counts"]["errors"] = 1
        print(json.dumps(result, sort_keys=True))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
