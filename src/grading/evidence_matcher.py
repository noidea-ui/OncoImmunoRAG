"""Opt-in exact matching of synthetic, curated HR evidence. Not a clinical validator."""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}")
Reason = Literal[
    "exact_match", "invalid_expected_scope", "invalid_catalog", "scope_not_found",
    "ambiguous_scope", "duplicate_anchor", "invalid_proposal",
    "anchor_mismatch", "value_mismatch",
]


@dataclass(frozen=True, slots=True)
class EvidenceScope:
    trial_id: str
    document_id: str
    report_version: str
    subgroup_id: str
    endpoint_id: str
    timepoint_id: str
    comparison_id: str
    metric: str


@dataclass(frozen=True, slots=True)
class EvidenceRow:
    scope: EvidenceScope
    anchor_id: str
    value: Decimal


@dataclass(frozen=True, slots=True)
class MatchDecision:
    status: Literal["matched", "withheld"]
    reason: Reason


def _valid_id(value: object) -> bool:
    return type(value) is str and _ID.fullmatch(value) is not None


def _valid_scope(scope: object) -> bool:
    return (
        type(scope) is EvidenceScope
        and type(scope.metric) is str
        and scope.metric == "HR"
        and all(
            _valid_id(value)
            for value in (
                scope.trial_id, scope.document_id, scope.report_version, scope.subgroup_id,
                scope.endpoint_id, scope.timepoint_id, scope.comparison_id,
            )
        )
    )


def _anchor_parts(anchor: object) -> tuple[str, str, str] | None:
    if type(anchor) is not str:
        return None
    parts = anchor.split("/")
    if len(parts) != 3 or not all(_valid_id(part) for part in parts):
        return None
    return parts[0], parts[1], parts[2]


def _valid_value(value: object) -> bool:
    return type(value) is Decimal and value.is_finite() and value > 0


def _valid_row(row: object) -> bool:
    if type(row) is not EvidenceRow or not _valid_scope(row.scope) or not _valid_value(row.value):
        return False
    parts = _anchor_parts(row.anchor_id)
    return parts is not None and parts[:2] == (row.scope.document_id, row.scope.report_version)


def _withhold(reason: Reason) -> MatchDecision:
    return MatchDecision("withheld", reason)


def verify(
    expected: EvidenceScope,
    proposed_anchor: str,
    proposed_value: Decimal,
    curated_rows: tuple[EvidenceRow, ...],
) -> MatchDecision:
    """Match only the proposal to the one curated row for a trusted exact scope.

    The caller, not the proposal or its generator, owns the expected scope and
    immutable catalog. The anchor must be document/version/atomic_locator.
    Matching curated input never certifies that it describes a real paper.
    """
    if not _valid_scope(expected):
        return _withhold("invalid_expected_scope")
    if type(curated_rows) is not tuple or not all(_valid_row(row) for row in curated_rows):
        return _withhold("invalid_catalog")

    matching = [row for row in curated_rows if row.scope == expected]
    if not matching:
        return _withhold("scope_not_found")
    if len(matching) != 1:
        return _withhold("ambiguous_scope")
    if len({row.anchor_id for row in curated_rows}) != len(curated_rows):
        return _withhold("duplicate_anchor")

    target = matching[0]
    if _anchor_parts(proposed_anchor) is None or not _valid_value(proposed_value):
        return _withhold("invalid_proposal")
    if proposed_anchor != target.anchor_id:
        return _withhold("anchor_mismatch")
    if proposed_value != target.value:
        return _withhold("value_mismatch")
    return MatchDecision("matched", "exact_match")
