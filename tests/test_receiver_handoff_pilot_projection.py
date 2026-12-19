"""Execute fixed fictional responses through existing timer and blind scoring flow."""
from collections import Counter
import json
from pathlib import Path
import unittest

from receiver_handoff_pilot_blind_flow import BlindBatch
from receiver_handoff_pilot_projection import CommittedBlindBatch, plan_commitment

HERE = Path(__file__).parent / "fixtures"


def fixture():
    data = json.loads((HERE / "receiver_handoff_commitment_fixture.json").read_text())
    rows, events = [], {}
    for receiver, arm, packet, period, labels in data["phases"]:
        tasks = [task for task, details in data["catalog"].items() if details["packet"] == packet]
        for task, label in zip(tasks, labels, strict=True):
            i = len(rows)
            raw = f"privateRow{i:02}"
            rows.append(dict(receiver=receiver, arm=arm, packet=packet, period=period, task=task,
                             row=raw, assessor_alias=data["opaque_submission_codes_in_fixture_private_row_order"][i]))
            if label == "not_started":
                continue
            start, submit, fault, answer = 500, 3000, False, None
            if label == "fault":
                start, submit, fault = None, None, True
            elif label == "empty_by_deadline":
                submit = None
            elif label in {"abstain", "late"}:
                answer = dict(decision="abstain", source=None, anchor=None, scope=[])
                if label == "late":
                    submit = start + data["deadline_ms"] + 1
            else:
                index = {"exact_boundary": 0, "exact": 0, "wrong_scope": 1, "unsupported": -1}[label]
                source, anchor, *scope = data["catalog"][task]["choices"][index]
                answer = dict(decision="located", source=source, anchor=anchor, scope=scope)
                if label == "exact_boundary":
                    submit = start + data["deadline_ms"]
            events[raw] = dict(start_ms=start, submit_ms=submit, fault=fault, answer=answer)
    return data, rows, events


def synthetic_assessor(packet):
    # Closed fictional fixture judge, not a medical scorer. Judges see neutral
    # responses, then an independent key file; neither sees timer, plan or routes.
    key = json.loads((HERE / "receiver_handoff_commitment_key_demo.json").read_text())
    grades = []
    for row in json.loads(packet):
        expected = key[row["task"]]
        answer = row["coded_response"]
        if answer["decision"] == "abstain":
            grade = "false_abstention" if expected["disposition"] == "answerable" else "correct_abstention"
        elif expected["disposition"] != "answerable":
            grade = "unsupported"
        else:
            actual = [answer["source"], answer["anchor"], *answer["scope"]]
            target = expected["target"]
            grade = "exact" if actual == target else "wrong_scope" if actual[:2] == target[:2] else "unsupported"
        grades.append(dict(submission=row["submission"], declared_score=grade))
    return grades


class ProjectionTest(unittest.TestCase):
    def setUp(self):
        self.data, self.rows, self.events = fixture()
        self.catalog = self.data["catalog"]
        self.training = self.data["training_family"]
        self.seal = self.commit(self.rows)

    def commit(self, rows, catalog=None, training=None):
        return plan_commitment(rows, self.catalog if catalog is None else catalog,
                               training_family=self.training if training is None else training)

    def batch(self, rows=None, events=None, catalog=None, seal=None):
        return CommittedBlindBatch(self.rows if rows is None else rows,
                                   self.catalog if catalog is None else catalog,
                                   self.events if events is None else events,
                                   training_family=self.training,
                                   independently_kept_pregrade_seal=self.seal if seal is None else seal,
                                   closed_ms=self.data["closed_ms"])

    def legacy(self, rows):
        return BlindBatch([dict(task=r["task"], row=r["row"],
                                adjudication=self.catalog[r["task"]]["adjudication"]) for r in rows],
                          self.events, closed_ms=self.data["closed_ms"])

    def test_exact_metrics_and_deadline(self):
        b = self.batch()
        grades = synthetic_assessor(b.assessor_packet())
        cells = b.reconcile(self.rows, supplied_score_seal=b.lock_scores(grades))
        self.assertEqual(len(cells), 8)
        self.assertTrue(all(c["allocated"] == 2 for c in cells.values()))
        totals = Counter()
        for cell in cells.values():
            totals.update(cell)
        totals["assigned"] = totals["allocated"]  # existing clock counter uses "allocated"
        self.assertEqual({k: totals[k] for k in self.data["measure"]}, self.data["measure"])
        lookup = {r["submission"]: r["declared_score"] for r in grades}
        self.assertEqual(lookup[self.rows[0]["assessor_alias"]], "exact")  # exactly 120000 ms
        self.assertNotIn(self.rows[5]["assessor_alias"], lookup)  # 120001 ms
        print("frozen totals: assigned=16 adjudicable=16 timely_submissions=12 exact=3 "
              "wrong_scope=2 unsupported=2 false_abstention=1 correct_abstention=4 "
              "timeout=2 fault=1 not_started=1 primary_success=7", flush=True)

    def test_legacy_valid_arm_swap_after_lock_now_rejected(self):
        swapped = [dict(r, arm={"A":"B","B":"A"}[r["arm"]]) if r["receiver"] in
                   {"FictionalTeam0", "FictionalTeam1"} else r for r in self.rows]
        swapped_seal = self.commit(swapped)  # actually valid and revalidated.
        self.assertNotEqual(swapped_seal, self.seal)
        batch = self.batch()
        same_projection = self.batch(rows=swapped, seal=swapped_seal)
        self.assertEqual(batch.assessor_packet(), same_projection.assessor_packet())
        self.assertEqual(synthetic_assessor(batch.assessor_packet()),
                         synthetic_assessor(same_projection.assessor_packet()))
        scores = synthetic_assessor(batch.assessor_packet())
        aliases = {r["assessor_alias"]: r["row"] for r in self.rows}
        legacy = self.legacy(self.rows)
        legacy_lock = legacy.lock_scores([dict(s, submission=aliases[s["submission"]]) for s in scores])
        phases = lambda rows: [{k:r[k] for k in ("row","arm","packet","period")} for r in rows]
        old_normal = legacy.reconcile(phases(self.rows), supplied_lock=legacy_lock)
        old_swapped = legacy.reconcile(phases(swapped), supplied_lock=legacy_lock)
        self.assertNotEqual(old_normal, old_swapped)  # both accepted by legacy.
        new_lock = batch.lock_scores(scores)
        self.assertEqual(batch.reconcile(self.rows, supplied_score_seal=new_lock), old_normal)
        self.assertNotEqual(new_lock, same_projection.lock_scores(scores))
        with self.assertRaisesRegex(ValueError, "pregrade_assignment_changed"):
            self.batch(rows=swapped)  # divergent plan also rejected before grading.
        with self.assertRaisesRegex(ValueError, "pregrade_assignment_changed"):
            batch.reconcile(swapped, supplied_score_seal=new_lock)
        print("balanced swap: legacy accepted changed attribution, committed reconciliation refused; "
              "separate valid counterbalance gave identical assessor bytes", flush=True)

    def test_projection_order_invariance_and_only_coded_affordances(self):
        b = self.batch()
        other_catalog = {t: {**a, "choices": a["choices"][::-1]}
                         for t,a in reversed(list(self.catalog.items()))}
        self.assertEqual(self.seal, self.commit(self.rows[::-1], other_catalog))
        b2 = self.batch(rows=self.rows[::-1], catalog=other_catalog,
                        events=dict(reversed(list(self.events.items()))))
        packet = b.assessor_packet()
        self.assertEqual(packet, b2.assessor_packet())
        scores = synthetic_assessor(packet)
        lock1, lock2 = b.lock_scores(scores), b2.lock_scores(scores[::-1])
        self.assertEqual(lock1, lock2)
        self.assertEqual(b.reconcile(self.rows, supplied_score_seal=lock1),
                         b2.reconcile(self.rows[::-1], supplied_score_seal=lock2))
        rows = json.loads(packet)
        self.assertEqual([r["submission"] for r in rows], sorted(r["submission"] for r in rows))
        for r in rows:
            self.assertEqual(set(r), {"submission", "task", "coded_response"})
            self.assertEqual(set(r["coded_response"]), {"decision", "source", "anchor", "scope"})
        for forbidden in ("FictionalTeam", "privateRow", "start_ms", "submit_ms", "period", "packet",
                          "elapsed", "role_lock", "adjudication", "expected", "template", self.seal):
            self.assertNotIn(forbidden.encode(), packet)
        wrong_row = next(r for r in rows if r["submission"] == self.rows[2]["assessor_alias"])
        self.assertEqual(wrong_row["coded_response"]["scope"], ["role:observed"])

    def test_out_of_task_choices_never_enter_projection(self):
        row = self.rows[0]["row"]
        unchanged = self.events[row]
        for changed in (dict(unchanged["answer"], source="SilverManual"),
                        dict(unchanged["answer"], anchor="VaneNotes"),
                        dict(unchanged["answer"], scope=["arm:B"]),
                        dict(unchanged["answer"], scope=["role:observed", "role:planned"]),
                        dict(unchanged["answer"], extraneous="copied-from-structured")):
            with self.subTest(changed=changed), self.assertRaisesRegex(
                    ValueError, "response_outside_task_choices|untrusted_answer_schema"):
                self.batch(events={**self.events, row: {**unchanged, "answer": changed}})

    def test_bad_pregrade_plan_or_score_packet(self):
        for rows, catalog, training in (
            ([dict(self.rows[0], assessor_alias=self.rows[1]["assessor_alias"])] + self.rows[1:],
             self.catalog, self.training),
            (self.rows[1:], self.catalog, self.training),
            (self.rows, self.catalog, "Demo-Cinder"),
            ([dict(self.rows[0], arm="B")]+self.rows[1:], self.catalog, self.training),
            (self.rows, {**self.catalog,
                         "SilverNone": dict(self.catalog["SilverNone"], family="Demo-Cinder")},
             self.training),
        ):
            with self.assertRaises(ValueError):
                self.commit(rows, catalog, training)
        with self.assertRaisesRegex(ValueError, "pregrade_assignment_changed"):
            self.batch(seal="0" * 64)
        b = self.batch()
        scores = synthetic_assessor(b.assessor_packet())
        with self.assertRaisesRegex(ValueError, "scores_not_locked"):
            b.reconcile(self.rows, supplied_score_seal=None)
        for incorrect in (scores[:-1], scores + [scores[0]],
                          [dict(scores[0], submission=self.rows[0]["row"])] + scores[1:],
                          [dict(scores[0], arm="A")] + scores[1:]):
            with self.assertRaises(ValueError):
                b.lock_scores(incorrect)
        seal = b.lock_scores(scores)
        with self.assertRaisesRegex(ValueError, "scores_not_locked"):
            b.reconcile(self.rows, supplied_score_seal="1"*64)
        with self.assertRaisesRegex(ValueError, "invalid_score_packet"):
            b.lock_scores(scores)
        self.assertEqual(len(b.reconcile(self.rows, supplied_score_seal=seal)), 8)


if __name__ == "__main__":
    unittest.main(verbosity=2)
