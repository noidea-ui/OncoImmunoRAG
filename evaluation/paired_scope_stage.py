"""Evaluator-only diagnostics after retrieval and selection, not an answer scorer."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping


AXES = ("trial", "report", "version", "population", "endpoint", "window", "anchor")
_STAGES = (
    "selected_exact",
    "selection_drop",
    "selected_scope_unknown",
    "raw_miss",
    "raw_scope_unknown",
    "absent_with_selected",
    "absent_without_selected",
    "unscorable",
)


def _values(row):
    if not isinstance(row, Mapping):
        return (None,) * len(AXES)

    def atom(value):
        return value if type(value) is str and value and value.strip() == value else None

    return tuple(atom(row.get(axis)) for axis in AXES)


def _ordinals(rows, limit):
    if not isinstance(rows, list) or len(rows) > limit:
        raise ValueError("Invalid candidate-stage list")
    result = []
    for position, row in enumerate(rows, 1):
        if not isinstance(row, Mapping):
            raise ValueError("Invalid candidate-stage row")
        rank, alias = row.get("rank"), row.get("alias")
        if type(rank) is not int or rank != position or type(alias) is not int or alias < 1:
            raise ValueError("Invalid candidate-stage order or alias")
        result.append(alias)
    if len(set(result)) != len(result):
        raise ValueError("Duplicate candidate-stage alias")
    return result


def _classify(row, gold_units):
    possible = False
    for gold in gold_units:
        unequal = [v is not None and v != g for v, g in zip(row, gold, strict=True)]
        if any(unequal):
            continue
        if None not in row:
            return "exact"
        possible = True
    # A missing axis means ambiguity only if some complete reference is still compatible.
    return "potentially_exact_but_unknown" if possible else "different"


def score_candidate_stages(trace, candidate_metadata, *, reference_status, reference_units):
    """Score one query's previously produced trace. Nothing returned can route candidates."""
    raw = _ordinals(trace.get("raw"), 25)
    if raw != list(range(1, len(raw) + 1)):
        raise ValueError("Invalid raw alias domain")
    selected = {}
    for arm in ("off", "on"):
        ordered = _ordinals(trace[arm].get("ordered"), 25)
        selected[arm] = _ordinals(trace[arm].get("selected"), 5)
        if set(ordered) != set(raw) or any(n not in raw for n in selected[arm]):
            raise ValueError("Compared arm does not use the fixed input pool")
        if arm == "off" and ordered != raw:
            raise ValueError("Unexpected change to OFF input order")

    if reference_status not in {"answerable", "absent", "unscorable"}:
        raise ValueError("Unrecognized evaluator case status")
    if not isinstance(candidate_metadata, Mapping) or any(
        type(k) is not int or k not in raw for k in candidate_metadata
    ):
        raise ValueError("Candidate annotations must use only the current raw alias domain")

    def counts(aliases, states, partial, missing):
        return {
            "has_exact": any(states[n] == "exact" for n in aliases),
            "potential_scope_unknown": sum(states[n] == "potentially_exact_but_unknown" for n in aliases),
            "partial_metadata": sum(n in partial for n in aliases),
            "missing_metadata": sum(n in missing for n in aliases),
        }

    if reference_status == "unscorable":
        if reference_units:
            raise ValueError("Unscorable case cannot have a scored reference")
        return {"case_status": "unscorable", "arms": {a:{"stage":"unscorable"} for a in selected}}
    gold_units = tuple(_values(unit) for unit in reference_units)
    if not gold_units or any(None in unit for unit in gold_units):
        raise ValueError("A scorable case requires at least one complete reference scope")
    annotations = {n: _values(candidate_metadata.get(n)) for n in raw}
    states = {n: _classify(row, gold_units) for n, row in annotations.items()}
    missing = {n for n, row in annotations.items() if not any(row)}
    partial = {n for n, row in annotations.items() if None in row and n not in missing}
    summary_raw = counts(raw, states, partial, missing)
    if reference_status == "absent" and summary_raw["has_exact"]:
        raise ValueError("A labelled absence conflicts with an exact raw candidate annotation")
    summary_arms = {}
    for arm, aliases in selected.items():
        diag = counts(aliases, states, partial, missing)
        if reference_status == "absent":
            stage = "absent_with_selected" if aliases else "absent_without_selected"
        elif not summary_raw["has_exact"]:
            stage = "raw_scope_unknown" if summary_raw["potential_scope_unknown"] else "raw_miss"
        elif diag["has_exact"]:
            stage = "selected_exact"
        else:
            stage = "selected_scope_unknown" if diag["potential_scope_unknown"] else "selection_drop"
        # Selected candidates are not asserted answers. Count explicit known mismatches
        # on the same trial/report, including version mismatches, without joining rows.
        axis_mismatches = Counter()
        for n in aliases:
            row = annotations[n]
            related = [g for g in gold_units if row[:2] == g[:2]]
            if related and states[n] == "different":
                for pos, axis in enumerate(AXES):
                    if row[pos] is not None and all(row[pos] != g[pos] for g in related):
                        axis_mismatches[axis] += 1
        summary_arms[arm] = {"stage":stage, **diag, "known_same_report_axis_mismatches":dict(axis_mismatches)}
    return {"case_status":reference_status, "raw":summary_raw, "arms":summary_arms}


def aggregate(diagnostics):
    cases = Counter()
    raw = Counter()
    arm_counts = {arm:{stage:0 for stage in _STAGES} for arm in ("off","on")}
    selected_metadata = {arm:Counter() for arm in arm_counts}
    near_miss = {arm:Counter() for arm in arm_counts}
    raw_exact = 0
    selected_exact = dict.fromkeys(arm_counts, 0)
    for result in diagnostics:
        kind = result["case_status"]
        cases[kind] += 1
        if kind == "answerable":
            raw_exact += int(result["raw"]["has_exact"])
        if kind != "unscorable":
            for key in ("partial_metadata","missing_metadata","potential_scope_unknown"):
                raw[key] += result["raw"][key]
        for arm, diag in result["arms"].items():
            arm_counts[arm][diag["stage"]] += 1
            if kind != "unscorable":
                for key in ("partial_metadata","missing_metadata","potential_scope_unknown"):
                    selected_metadata[arm][key] += diag[key]
                near_miss[arm].update(diag["known_same_report_axis_mismatches"])
            if kind == "answerable":
                selected_exact[arm] += int(diag["has_exact"])
    return {
        "cases":{k:cases[k] for k in ("answerable","absent","unscorable")},
        "known_exact_in_raw":{"n":raw_exact,"d":cases["answerable"]},
        "known_exact_in_selected":{
            arm:{"n":n,"d":cases["answerable"]} for arm,n in selected_exact.items()
        },
        "stages":arm_counts,
        "raw_candidate_metadata_counts":dict(raw),
        "selected_candidate_metadata_counts":{a:dict(v) for a,v in selected_metadata.items()},
        "same_report_selected_known_mismatch_axis_counts":{a:dict(v) for a,v in near_miss.items()},
    }
