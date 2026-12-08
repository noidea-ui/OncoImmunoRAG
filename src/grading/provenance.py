"""Conservative source isolation for one-document extraction.

File names are caller-provided identifiers, not evidence of trial/outcome
identity. Text matching here detects explicit cross-file conflicts; it does
not certify clinical data or an extracted value.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

_EXPLICIT_HR = re.compile(
    r"(?:\b(?:HR|hazard(?:s)?\s+ratio)|风险比)"
    r"\s*[:=：]?\s*\[?\s*(\d+(?:[.·]\d+)?)(?![\w.·])",
    re.IGNORECASE,
)


class EvidenceSourceError(ValueError):
    """A selected or extracted fact could not be attributed to the target."""


@dataclass(frozen=True)
class SourceSelection:
    chunks: list[str]
    excluded: list[str]
    source: str | None
    note: str

    def reject_foreign_only_hr(self, effect_size: object) -> None:
        """Withhold a result when its explicit HR occurs only in excluded text."""
        if not self.excluded or not isinstance(effect_size, str):
            return
        reported = _hr_values([effect_size])
        if not reported:
            return
        foreign = _hr_values(self.excluded)
        target = _hr_values(self.chunks)
        if reported & (foreign - target):
            raise EvidenceSourceError(
                "提取结果的 HR 仅出现在已排除的片段中，不能归给目标文献；请核对原文后重试。"
            )


def _hr_values(chunks: Sequence[str]) -> set[Decimal]:
    return {
        Decimal(match[1].replace("·", "."))
        for chunk in chunks
        for match in _EXPLICIT_HR.finditer(chunk)
    }


def select_source_chunks(
    chunks: Sequence[str],
    canonical_file_name: str | None,
    chunk_file_names: Sequence[str | None] | None,
) -> SourceSelection:
    """Keep only labeled target chunks when parallel provenance is available."""
    if chunk_file_names is not None and len(chunk_file_names) != len(chunks):
        raise EvidenceSourceError("片段和来源数量不一致，无法核对文献归属。")

    if not canonical_file_name or chunk_file_names is None:
        nonblank = [chunk for chunk in chunks if chunk and chunk.strip()]
        if not nonblank:
            raise ValueError("grade_extraction requires at least one chunk")
        return SourceSelection(
            nonblank, [], None, "[来源未核验] 未同时提供目标文件和逐片段来源，未实施文件隔离。"
        )

    selected: list[str] = []
    excluded: list[str] = []
    for chunk, file_name in zip(chunks, chunk_file_names, strict=True):
        if not chunk or not chunk.strip():
            continue
        if file_name == canonical_file_name:
            selected.append(chunk)
        else:
            excluded.append(chunk)

    if not selected:
        raise EvidenceSourceError("缺少能归到目标文献的非空片段；请确认检索结果的来源后重试。")
    note = (
        f"[跨文献检索] 已排除 {len(excluded)} 段其他或未知来源的文本；"
        if excluded
        else "[文件来源] "
    )
    note += (
        f"仅以 {canonical_file_name!r} 标记的 {len(selected)} 段文本作为输入；"
        "尚未核验研究、亚组或结局归属。"
    )
    return SourceSelection(selected, excluded, canonical_file_name, note)
