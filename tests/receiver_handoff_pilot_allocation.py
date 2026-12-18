"""Synthetic structural checks only; no recruitment, sources, timing or scoring."""
from collections import Counter
import re

BLOCK=(
    (("A","P"),("B","Q")), (("B","P"),("A","Q")),
    (("A","Q"),("B","P")), (("B","Q"),("A","P")),
)
SCHEMAS={
    "training": frozenset({"task_id","family","instruction_code"}),
    "participant": frozenset({"task_id","family","difficulty","prompt_packet","report_access_code","budget_seconds"}),
    "grader": frozenset({"task_id","submission_id","answer_packet","key_packet"}),
    "allocation": frozenset({"team_id","block_slot"}),
}
SAFE_TEAM=re.compile(r"P[0-9A-Z]{3,8}")

def validate(rows,role):
    # Strict envelope only: opaque packet contents require separate manual review.
    if role not in SCHEMAS or any(frozenset(r)!=SCHEMAS[role] for r in rows):
        raise ValueError("role_envelope")
    if role=="allocation":
        names=[r["team_id"] for r in rows]
        if (len(rows)!=4 or {r["block_slot"] for r in rows}!={0,1,2,3}
            or any(type(r["block_slot"]) is not int for r in rows)
            or len(set(names))!=len(names) or not all(SAFE_TEAM.fullmatch(n) for n in names)):
            raise ValueError("allocation")

def partitions(training,p,q):
    for rows,role in ((training,"training"),(p,"participant"),(q,"participant")):
        validate(rows,role)
    if not training or not p or not q:
        raise ValueError("empty_material")
    for field in ("family","task_id"):
        sets=[{item[field] for item in rows} for rows in (training,p,q)]
        if any(sets[i]&sets[j] for i,j in ((0,1),(0,2),(1,2))):
            raise ValueError("split_overlap")
    if Counter(r["difficulty"] for r in p)!=Counter(r["difficulty"] for r in q):
        raise ValueError("difficulty")
    durations={r["budget_seconds"] for r in p+q}
    if durations!={120}:
        raise ValueError("unequal_budget")

def synthetic():
    training=[dict(task_id="T1",family="train-family",instruction_code="demo")]
    synthetic_row=lambda i,group,level:dict(task_id=i,family=group,difficulty=level,prompt_packet="opaque-prompt",
                     report_access_code="shared-snapshot",budget_seconds=120)
    p=[synthetic_row("P1","p-family","near_miss"),synthetic_row("P2","p-family","absence")]
    q=[synthetic_row("Q1","q-family","near_miss"),synthetic_row("Q2","q-family","absence")]
    allocate=[dict(team_id=name,block_slot=i) for i,name in enumerate(("P7K2","P9UQ","P2HF","P8ZW"))]
    graders=[dict(task_id="P1",submission_id="opaque-submission",answer_packet="for-grader",key_packet="sealed-key-fixture")]
    partitions(training,p,q)
    validate(allocate,"allocation")
    validate(graders,"grader")
    for period in (0,1):
        assert Counter(s[period] for s in BLOCK)==Counter({("A","P"):1,("B","P"):1,("A","Q"):1,("B","Q"):1})
    errors=[
        lambda:partitions(training,p,[dict(q[0],family="p-family"),q[1]]),
        lambda:partitions(training,p,[dict(q[0],family="train-family"),q[1]]),
        lambda:partitions(training,p,[dict(q[0],task_id="T1"),q[1]]),
        lambda:partitions(training,p,[dict(q[0],difficulty="different"),q[1]]),
        lambda:partitions(training,p,[dict(q[0],budget_seconds=90),q[1]]),
        lambda:partitions([dict(training[0],key_packet="mistake")],p,q),
        lambda:validate([dict(p[0],key_packet="mistake")],"participant"),
        lambda:validate([dict(graders[0],arm="B")],"grader"),
        lambda:validate([dict(graders[0],team_id="P7K2")],"grader"),
        lambda:validate([replace_id(allocate[0],allocate[1])]+allocate[1:],"allocation"),
    ]
    for bad in errors:
        try:
            bad()
        except ValueError:
            continue
        raise AssertionError("invalid synthetic allocation or envelope accepted")
    print("synthetic: four balanced arm/packet/period cells, disjoint families, equal budgets, separate role envelopes; 10 adverse cases refused",flush=True)

def replace_id(row,other):
    return dict(row,team_id=other["team_id"])

if __name__=="__main__":
    synthetic()
