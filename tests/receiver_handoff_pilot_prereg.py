"""Synthetic-only preregistered adapter. Trusted plan file is operator-held, not an auth token."""
from collections import Counter
import hashlib
import json
from receiver_handoff_pilot_allocation import BLOCK
from receiver_handoff_pilot_blind_flow import BlindBatch, allocate_shape, clock_state, exact_keys

def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",",":"))

def seal(rows, slots, tasks):
    table=allocate_shape(rows)
    if type(slots) is not list or type(tasks) is not dict or set(tasks)!={"P","Q"}:
        raise ValueError("invalid_plan")
    if any(type(t) is not str for t in tasks.values()) or len(set(tasks.values()))!=2:
        raise ValueError("invalid_tasks")
    mapping={}
    seen=set()
    for entry in slots:
        if not exact_keys(entry,("row","slot","period")):
            raise ValueError("plan_schema")
        row,s,p=(entry[k] for k in ("row","slot","period"))
        if type(row) is not str or row not in table or row in mapping or type(s) is not int or type(p) is not int or not(0<=s<4 and 1<=p<=2) or (s,p) in seen:
            raise ValueError("plan_cell")
        seen.add((s,p))
        arm,packet=BLOCK[s][p-1]
        if table[row]["task"]!=tasks[packet]:
            raise ValueError("task_packet_mismatch")
        mapping[row]=dict(row=row,arm=arm,packet=packet,period=p)
    if len(seen)!=8 or set(mapping)!=set(table):
        raise ValueError("plan_coverage")
    return canonical(dict(rows=table,mapping=mapping))

# Controlled fixture-only vocabulary; wrong-scope options are intentionally legal.
BOOK={
    "T01": ({"D1","D2"},{"S1","S2"},{("planned",),("observed",)},{"no_matching_scope","not_enough_provenance"}),
    "T02": ({"D2","D3"},{"S2","S3"},{("planned",),("secondary",)},{"no_matching_scope","not_enough_provenance"}),
}

def admissible(task, response, reason):
    docs,anchors,scopes,reasons=BOOK[task]
    if response["decision"]=="abstain":
        return type(reason) is str and reason in reasons
    return reason is None and response["source"] in docs and response["anchor"] in anchors and tuple(response["scope"]) in scopes

class PreregisteredBatch:
    def __init__(self, rows, packets, *, presealed, closed_ms):
        self._plan=json.loads(presealed)
        table=allocate_shape(rows)
        if table!=self._plan["rows"] or any(m["task"] not in BOOK for m in table.values()):
            raise ValueError("preregistered_rows_mismatch")
        self._checksum=hashlib.sha256(presealed.encode()).hexdigest()
        if type(packets) is not dict or set(packets)-set(table):
            raise ValueError("unallocated_events")
        filtered={}
        reasons={}
        for row,event in packets.items():
            raw=event.get("answer") if type(event) is dict else None
            if type(raw) is dict:
                entry=dict(event,answer={k:v for k,v in raw.items() if k!="reason"})
            else:
                entry=event
            if clock_state(entry,closed_ms)=="submitted":
                if not exact_keys(raw,("decision","source","anchor","scope","reason")) or not admissible(table[row]["task"],entry["answer"],raw["reason"]):
                    raise ValueError("answer_not_in_codebook")
                reasons[row]=raw["reason"]
            filtered[row]=entry
        self._blind=BlindBatch(rows,filtered,closed_ms=closed_ms)
        self._reasons=reasons
        self._lock=None

    def grading_rows(self):
        rows=self._blind.grading_rows()
        for row in rows:
            row["coded_response"]["reason"]=self._reasons[row["submission"]]
        return rows

    def lock_scores(self, rows):
        lock=self._blind.lock_scores(rows)
        self._lock=hashlib.sha256(canonical([lock,self._checksum,self.grading_rows()]).encode()).hexdigest()
        self._inner=lock
        return self._lock

    def reconcile(self, plan, mapping, *, lock):
        if self._lock is None or lock!=self._lock:
            raise ValueError("scores_not_locked")
        if type(plan) is not str or hashlib.sha256(plan.encode()).hexdigest()!=self._checksum:
            raise ValueError("preregistered_plan_mismatch")
        if type(mapping) is not list or any(not exact_keys(r,("row","arm","packet","period")) or type(r["row"]) is not str for r in mapping):
            raise ValueError("mapping_schema")
        actual={r["row"]:r for r in mapping}
        if len(actual)!=len(mapping) or canonical(actual)!=canonical(self._plan["mapping"]):
            raise ValueError("preregistered_mapping_mismatch")
        return self._blind.reconcile(mapping,supplied_lock=self._inner)

def synthetic():
    from receiver_handoff_pilot_blind_flow import synthetic as old
    old()
    rows=[]; slots=[]
    for i, sequence in enumerate(BLOCK):
        for p,(_,packet) in enumerate(sequence,1):
            row=f"X{i}{p}"
            slots.append(dict(row=row,slot=i,period=p))
            rows.append(dict(row=row,task={"P":"T01","Q":"T02"}[packet],
                             adjudication={"X01":"unanswerable","X11":"unscorable"}.get(row,"answerable")))
    plan=seal(rows,slots,{"P":"T01","Q":"T02"})
    mapping=list(json.loads(plan)["mapping"].values())
    assert all(v==1 for v in Counter((r["arm"],r["packet"],r["period"]) for r in mapping).values())
    answer=dict(decision="abstain",source=None,anchor=None,scope=[],reason="no_matching_scope")
    located=dict(decision="located",source="D1",anchor="S1",scope=["planned"],reason=None)
    def event(a,t=1000): return dict(start_ms=0,submit_ms=t,fault=False,answer=a)
    packets={"X01":event(answer),"X02":event(located,120001),"X11":event(located)}
    def make(ps=packets,rs=rows): return PreregisteredBatch(rs,ps,presealed=plan,closed_ms=200000)
    batch=make()
    assert batch.grading_rows()==[dict(task="T01",submission="X01",coded_response=answer)]
    def reject(f):
        try: f()
        except ValueError: return
        raise AssertionError("invalid path accepted")
    reject(lambda:batch.reconcile(plan,mapping,lock=None))
    lock=batch.lock_scores([dict(submission="X01",declared_score="correct_abstention")])
    checks=[
        lambda:make(rs=rows[:-1]),
        lambda:make(rs=[dict(rows[0],task="T02")]+rows[1:]),
        lambda:make({**packets,"X01":event(dict(answer,reason="arm_B"))}),
        lambda:make({**packets,"X11":event(dict(located,source="D3"))}),
        lambda:make({**packets,"X11":event(dict(located,ui="B"))}),
        lambda:make({**packets,"X11":event(dict(located,reason="no_matching_scope"))}),
        lambda:batch.reconcile(plan,mapping[:-1],lock=lock),
        lambda:batch.reconcile(plan+" ",mapping,lock=lock),
        lambda:seal(rows,slots[:-1],{"P":"T01","Q":"T02"}),
    ]
    for key,value in (("arm","B"),("period",2),("period",True),("packet","Q")):
        checks.append(lambda k=key,v=value:batch.reconcile(plan,[dict(mapping[0],**{k:v})]+mapping[1:],lock=lock))
    for f in checks: reject(f)
    total=sum(batch.reconcile(plan,mapping,lock=lock).values(),Counter())
    assert (total["allocated"],total["unscorable"],total["timeout"],total["not_started"],total["primary_success"])==(8,1,1,5,1)
    print("preregistered fixture: 8 balanced arm-packet-period cells, 13 post-lock/schema/plan adverse paths denied; one premature release denied; timeout and unscorable retained")

if __name__=="__main__":
    synthetic()
