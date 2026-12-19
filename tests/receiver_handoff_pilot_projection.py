"""Synthetic pilot wrapper: private pre-allocation seal and minimal assessor view.

Uses existing BlindBatch clock, grading taxonomy and reconciliation. Not an
authorization boundary, score model, participant UI or real export.
"""
from collections import Counter
import hashlib
import json
import re

from receiver_handoff_pilot_allocation import BLOCK
from receiver_handoff_pilot_blind_flow import BlindBatch, MS, coded, exact_keys

ALIAS = re.compile(r"S[0-9A-F]{6}")
ROW_FIELDS = ("row", "task", "receiver", "arm", "packet", "period", "assessor_alias")


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def _hash(obj):
    return hashlib.sha256(canonical(obj)).hexdigest()


def _normalized_plan(rows, catalog, training_family):
    if (type(catalog) is not dict or not 1 <= len(catalog) <= 24
            or not coded(training_family) or type(rows) is not list or not 1 <= len(rows) <= 96):
        raise ValueError("invalid_plan")
    family_sets = {"P": set(), "Q": set()}
    difficulties = {"P": Counter(), "Q": Counter()}
    by_packet = {"P": set(), "Q": set()}
    for task, allowed in catalog.items():
        if (not coded(task)
                or not exact_keys(allowed, ("packet", "family", "difficulty", "adjudication", "choices"))
                or allowed["packet"] not in ("P", "Q")
                or not all(coded(allowed[k]) for k in ("family", "difficulty"))
                or allowed["adjudication"] not in ("answerable", "unanswerable", "unscorable")
                or type(allowed["choices"]) is not list or not 1 <= len(allowed["choices"]) <= 12
                or any(type(c) is not list or not 3 <= len(c) <= 14
                       or not all(coded(x) for x in c) for c in allowed["choices"])):
            raise ValueError("invalid_choice_catalog")
        if len({tuple(c) for c in allowed["choices"]}) != len(allowed["choices"]):
            raise ValueError("duplicate_choice")
        packet = allowed["packet"]
        family_sets[packet].add(allowed["family"])
        difficulties[packet][allowed["difficulty"]] += 1
        by_packet[packet].add(task)
    if (not all(family_sets.values()) or family_sets["P"] & family_sets["Q"]
            or any(training_family in s for s in family_sets.values())
            or difficulties["P"] != difficulties["Q"]):
        raise ValueError("invalid_partitions")

    ids, aliases, phases = set(), set(), {}
    for row in rows:
        if (not exact_keys(row, ROW_FIELDS)
                or not all(coded(row[k]) for k in ("row", "task", "receiver", "assessor_alias"))
                or row["arm"] not in ("A", "B") or row["packet"] not in ("P", "Q")
                or type(row["period"]) is not int or row["period"] not in (1, 2)
                or not ALIAS.fullmatch(row["assessor_alias"])
                or row["task"] not in by_packet[row["packet"]]):
            raise ValueError("invalid_assigned_row")
        if row["row"] in ids or row["assessor_alias"] in aliases:
            raise ValueError("duplicate_assignment_code")
        ids.add(row["row"])
        aliases.add(row["assessor_alias"])
        phase = phases.setdefault(row["receiver"], {}).setdefault(
            row["period"], (row["arm"], row["packet"], set()))
        if phase[:2] != (row["arm"], row["packet"]) or row["task"] in phase[2]:
            raise ValueError("invalid_phase")
        phase[2].add(row["task"])
    if ids & aliases:
        raise ValueError("overlapping_identifier_namespaces")

    sequences = Counter()
    for periods in phases.values():
        if set(periods) != {1, 2} or any(p[2] != by_packet[p[1]] for p in periods.values()):
            raise ValueError("incomplete_phase_tasks")
        sequences[(periods[1][:2], periods[2][:2])] += 1
    if sequences != Counter(BLOCK):
        raise ValueError("unbalanced_sequences")
    return {
        "schema": "fictional-navigation-plan-v1",
        "training_family": training_family,
        "deadline_ms": MS,
        "catalog": {task: {**a, "choices": sorted(a["choices"])}
                    for task, a in catalog.items()},
        "rows": sorted(rows, key=lambda row: row["row"]),
    }


def plan_commitment(rows, catalog, *, training_family):
    """Call before exposure; record digest outside scorer and later reconciler."""
    return _hash(_normalized_plan(rows, catalog, training_family))


class CommittedBlindBatch:
    def __init__(self, rows, catalog, packets, *, training_family, independently_kept_pregrade_seal,
                 closed_ms):
        normalized = _normalized_plan(rows, catalog, training_family)
        if _hash(normalized) != independently_kept_pregrade_seal:
            raise ValueError("pregrade_assignment_changed")
        # Save detached private snapshots, not mutable caller objects.
        self._plan = json.loads(canonical(normalized))
        self._seal = independently_kept_pregrade_seal
        by_row = {row["row"]: row for row in self._plan["rows"]}
        self._row_by_alias = {row["assessor_alias"]: row["row"] for row in by_row.values()}
        self._batch = BlindBatch([
            {"row": r["row"], "task": r["task"],
             "adjudication": self._plan["catalog"][r["task"]]["adjudication"]}
            for r in by_row.values()
        ], packets, closed_ms=closed_ms)
        assessor = []
        for private in self._batch.grading_rows():
            response = private["coded_response"]
            expected = self._plan["catalog"][private["task"]]["choices"]
            if response["decision"] == "located":
                candidate = [response["source"], response["anchor"], *response["scope"]]
                if candidate not in expected:
                    raise ValueError("response_outside_task_choices")
            assessor.append({"task": private["task"],
                             "submission": by_row[private["submission"]]["assessor_alias"],
                             "coded_response": response})
        self._assessor = canonical(sorted(assessor, key=lambda row: row["submission"]))
        self._score_seal = self._existing_lock = None

    def assessor_packet(self):
        """Only coded task-specific response; no clock, source files, key, or arm."""
        return self._assessor

    def lock_scores(self, scores):
        if self._score_seal is not None or type(scores) is not list:
            raise ValueError("invalid_score_packet")
        for score in scores:
            if (not exact_keys(score, ("submission", "declared_score"))
                    or not coded(score["submission"]) or score["submission"] not in self._row_by_alias):
                raise ValueError("invalid_score_packet")
        self._existing_lock = self._batch.lock_scores([
            {"submission": self._row_by_alias[s["submission"]], "declared_score": s["declared_score"]}
            for s in scores
        ])
        self._score_seal = _hash({"plan": self._seal, "grade": self._existing_lock})
        return self._score_seal

    def reconcile(self, rows, *, supplied_score_seal):
        if self._score_seal is None or self._score_seal != supplied_score_seal:
            raise ValueError("scores_not_locked")
        if plan_commitment(rows, self._plan["catalog"],
                           training_family=self._plan["training_family"]) != self._seal:
            raise ValueError("pregrade_assignment_changed")
        # Only the originally captured mapping enters reconciliation.
        original = [{k: row[k] for k in ("row", "arm", "packet", "period")}
                    for row in self._plan["rows"]]
        return self._batch.reconcile(original, supplied_lock=self._existing_lock)
