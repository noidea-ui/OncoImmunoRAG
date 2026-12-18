"""Offline synthetic operator flow; no participant handling or new scoring rules."""
from collections import Counter
import hashlib
import json
import re
from receiver_handoff_pilot_allocation import synthetic as allocation_test

CODES=re.compile(r"[A-Za-z0-9._:/-]{1,48}")
GRADE={"exact","correct_abstention","wrong_scope","unsupported","false_abstention"}
LIFECYCLE={"submitted","timeout","not_started","fault"}
MS=120000

def coded(value):
    return isinstance(value,str) and CODES.fullmatch(value) is not None

def exact_keys(obj,allowed):
    return type(obj) is dict and set(obj)==set(allowed)

def timestamp(value):
    return type(value) is int and value>=0

def allocate_shape(rows):
    if not rows or any(not exact_keys(r,("task","row","adjudication")) or not coded(r["row"])
        or not coded(r["task"]) or r["adjudication"] not in ("answerable","unanswerable","unscorable") for r in rows):
        raise ValueError("invalid_preallocation")
    table={r["row"]:dict(r) for r in rows}
    if len(table)!=len(rows):
        raise ValueError("duplicate_row")
    return table

def answer_shape(answer):
    if not exact_keys(answer,("decision","source","anchor","scope")) or answer["decision"] not in ("located","abstain"):
        return False
    if answer["decision"]=="abstain":
        return answer["source"] is None and answer["anchor"] is None and answer["scope"]==[]
    return (coded(answer["source"]) and coded(answer["anchor"]) and type(answer["scope"]) is list
            and 0<len(answer["scope"])<=12 and all(coded(value) for value in answer["scope"]))

def clock_state(event, closed_ms):
    if event is None:
        return "not_started"
    if not exact_keys(event,("start_ms","submit_ms","fault","answer")) or type(event["fault"]) is not bool:
        raise ValueError("invalid_event_shape")
    start,submit=event["start_ms"],event["submit_ms"]
    if start is not None and (not timestamp(start) or start>closed_ms):
        raise ValueError("invalid_start")
    if submit is not None and (not timestamp(submit) or start is None or not(start<=submit<=closed_ms)):
        raise ValueError("invalid_submit")
    if event["fault"]:
        if submit is not None or event["answer"] is not None:
            raise ValueError("fault_submission_conflict")
        return "fault"
    if (submit is None)!=(event["answer"] is None):
        raise ValueError("submission_answer_pair")
    if start is None:
        return "not_started"
    if submit is None:
        if closed_ms-start<MS:
            raise ValueError("period_not_closed")
        return "timeout"
    if submit-start>MS:
        return "timeout"
    if not answer_shape(event["answer"]):
        raise ValueError("untrusted_answer_schema")
    return "submitted"

class BlindBatch:
    def __init__(self, allocations, trusted_timer_packets, *, closed_ms):
        if not timestamp(closed_ms):
            raise ValueError("invalid_freeze")
        self.alloc=allocate_shape(allocations)
        if type(trusted_timer_packets) is not dict or set(trusted_timer_packets)-set(self.alloc):
            raise ValueError("unallocated_events")
        self._states={}
        self._blind={}
        for row,meta in self.alloc.items():
            packet=trusted_timer_packets.get(row)
            state=clock_state(packet,closed_ms)
            self._states[row]=state
            if state=="submitted" and meta["adjudication"]!="unscorable":
                # Only coded choices reach the grader: no timer/UI/assignment metadata.
                self._blind[row]={"task":meta["task"],"submission":row,"coded_response":{
                    **packet["answer"],"scope":list(packet["answer"]["scope"])}}
        self._lock=None
        self._grade=None

    def grading_rows(self):
        return json.loads(json.dumps(list(self._blind.values())))

    def lock_scores(self, rows):
        if self._lock is not None or any(not exact_keys(r,("submission","declared_score"))
                or not coded(r["submission"]) or r["declared_score"] not in GRADE for r in rows):
            raise ValueError("invalid_score_lock")
        keyed={r["submission"]:r["declared_score"] for r in rows}
        if len(keyed)!=len(rows) or set(keyed)!=set(self._blind):
            raise ValueError("missing_or_extra_scores")
        for code,score in keyed.items():
            adjudication=self.alloc[code]["adjudication"]
            abstains=self._blind[code]["coded_response"]["decision"]=="abstain"
            allowed=({"false_abstention"} if abstains else {"exact","wrong_scope","unsupported"}) if adjudication=="answerable" else ({"correct_abstention"} if abstains else {"unsupported"})
            if score not in allowed:
                raise ValueError("score_incompatible_with_completion")
        # Score labels come from the independent existing grader, never inferred
        # from chosen codes here; assertions only validate completion category.
        buf=json.dumps({"allocated":self.alloc,"states":self._states,"scores":keyed},
                       sort_keys=True,separators=(",",":")).encode()
        self._grade=dict(keyed)
        self._lock=hashlib.sha256(buf).hexdigest()
        return self._lock

    def reconcile(self, allocation_phase, *, supplied_lock):
        if self._lock is None or supplied_lock!=self._lock:
            raise ValueError("scores_not_locked")
        if any(not exact_keys(r,("row","arm","packet","period")) or not coded(r["row"])
            or r["arm"] not in ("A","B") or r["packet"] not in ("P","Q") or type(r["period"]) is not int
            or r["period"] not in (1,2) for r in allocation_phase):
            raise ValueError("invalid_assignment")
        mapping={r["row"]:r for r in allocation_phase}
        if len(mapping)!=len(allocation_phase) or set(mapping)!=set(self.alloc):
            raise ValueError("incomplete_assignment")
        groups={}
        for row,state in self._states.items():
            phase=mapping[row]
            group=groups.setdefault((phase["arm"],phase["packet"],phase["period"]),Counter())
            group["allocated"]+=1
            adjudication=self.alloc[row]["adjudication"]
            group["unscorable" if adjudication=="unscorable" else "adjudicable"]+=1
            group[state]+=1
            if row in self._grade:
                grade=self._grade[row]
                group[grade]+=1
                group["primary_success"]+=grade in {"exact","correct_abstention"}
        assert sum(g["allocated"] for g in groups.values())==len(self.alloc)
        assert all(g["allocated"]==g["adjudicable"]+g["unscorable"]==sum(g[k] for k in LIFECYCLE)
                   for g in groups.values())
        return groups

def synthetic():
    allocation_test()
    rows=[dict(task=f"T{i}",row=f"S{i}",adjudication=k) for i,k in enumerate(
        ("answerable","answerable","answerable","unanswerable","unscorable","answerable","answerable"))]
    valid=dict(decision="located",source="Doc1",anchor="SecA",scope=["role:planned"])
    abstain=dict(decision="abstain",source=None,anchor=None,scope=[])
    event=lambda begin,end,answer,fault=False:dict(start_ms=begin,submit_ms=end,answer=answer,fault=fault)
    packets={"S0":event(100,120100,valid),"S1":event(0,120001,abstain),
             "S3":event(0,4000,abstain),"S4":event(0,2500,valid),"S5":event(None,None,None,True),
             "S6":event(0,None,None)}
    grouping=[dict(row=r["row"],arm="A",packet="P",period=1) for r in rows]
    blind=BlindBatch(rows,packets,closed_ms=200000)
    assert [r["submission"] for r in blind.grading_rows()]==["S0","S3"]
    assert all(set(r)=={"task","submission","coded_response"} for r in blind.grading_rows())
    grades=[dict(submission="S0",declared_score="exact"),dict(submission="S3",declared_score="correct_abstention")]
    def reject(f):
        try: f()
        except ValueError: return
        raise AssertionError("invalid state accepted")
    checks=[
        lambda:blind.reconcile(grouping,supplied_lock=None),
        lambda:blind.lock_scores(grades[:1]),
        lambda:blind.lock_scores([dict(grades[0],arm="A"),grades[1]]),
        lambda:blind.lock_scores([grades[0],dict(submission="S3",declared_score="exact")]),
        lambda:BlindBatch(rows,{**packets,"S7":packets["S0"]},closed_ms=200000),
        lambda:BlindBatch([dict(rows[0],arm="A")]+rows[1:],packets,closed_ms=200000),
        lambda:clock_state(event(-1,4,valid),200000),
        lambda:clock_state(event(True,4,valid),200000),
        lambda:clock_state(event(None,4,valid),200000),
        lambda:clock_state(event(7,4,valid),200000),
        lambda:clock_state(event(7,400000,valid),200000),
        lambda:clock_state(event(7,None,valid),200000),
        lambda:clock_state(event(7,None,None),120000),
        lambda:clock_state(event(7,4,valid,True),200000),
        lambda:clock_state(event(0,4000,dict(valid,ui_variant="x")),200000),
    ]
    for f in checks: reject(f)
    lock=blind.lock_scores(grades)
    reject(lambda:blind.reconcile(grouping[:6],supplied_lock=lock))
    reject(lambda:blind.reconcile(grouping,supplied_lock="0"*64))
    reject(lambda:blind.reconcile([dict(grouping[0],identity="person")]+grouping[1:],supplied_lock=lock))
    summary=blind.reconcile(grouping,supplied_lock=lock)[("A","P",1)]
    assert {k:summary[k] for k in ("allocated","adjudicable","unscorable","submitted","timeout","fault","not_started","primary_success")}=={
        "allocated":7,"adjudicable":6,"unscorable":1,"submitted":3,"timeout":2,"fault":1,"not_started":1,"primary_success":2}
    print("synthetic: timer, blind envelope, score lock, complete reconciliation; 18 invalid flows rejected",flush=True)

if __name__=="__main__":
    synthetic()
