"""Development-only paired replay on fixed navigation metadata. No raw file access beyond checked-in test fixtures."""
import ast
import json
import math
import re
from collections import Counter
from pathlib import Path
from protocol_bilingual_grammar import features, norm, anyof, OBS, NEG

def load(path): return json.loads(Path(path).read_text(encoding="utf-8"))
rows = load("tests/protocol_hierarchy_cases.json")["rows"]
meta = {(d,"1",sid):(cat,path) for d,sid,cat,title,path,_ in rows}
units = [((d,"1",sid),cat,Counter(title.split())) for d,sid,cat,title,path,_ in rows]
assert len(units)==len(meta)==6
# Reuse the exact existing BM25 function without running its historical fixtures or scoring keys.
existing = ast.parse(Path("tests/protocol_catalog_top3.py").read_text())
fn, = [node for node in existing.body if isinstance(node,ast.FunctionDef) and node.name=="top3"]
ns = dict(math=math,re=re,units=units,avg=sum(t.total() for _,_,t in units)/len(units),df=Counter(w for _,_,t in units for w in t))
exec(compile(ast.Module(body=[fn],type_ignores=[]), "<existing-bm25-heading-ranker>", "exec"), ns)
rank=ns["top3"]

def select(pool, p, ancestor):
    if p["status"]!="eligible":
        return ("clarify" if p["status"] in ("clarify","conflict") else "block", None)
    if ancestor and p["path"] is None: return "clarify",None
    ids=[i for _,i,_ in pool if i[:2]==(p["doc"],p["version"])]
    if any(i not in meta or meta[i][0]=="unknown" for i in ids):return "block",None
    compatible=[i for i in ids if meta[i][0]==p["category"] and (not ancestor or meta[i][1]==p["path"])]
    if len(compatible)>1:return "clarify",None
    if not compatible:return "no_match",None
    return "locate",compatible[0]

def predict(question):
    slots,lex=features(question)
    pool=rank(lex)
    A=select(pool,slots,False)
    B=select(pool,slots,True)
    return slots, pool, A,B

items=load("tests/protocol_bilingual_cases.json")["cases"]
counts={k:Counter() for k in ("category","path","reference")}
slotcounts=Counter()
rowlog=[]
strict=Counter()
for cid,question,doc,version,category,path,state,target in items:
    slots,pool,A,B=predict(question)  # No annotation enters either predictor or ranking.
    gold=(doc,version,target) if target else None
    ids=[i for _,i,_ in pool]
    hit=gold in ids if gold else None
    # Structural reference uses scorer-provided slots/status, never the target section ID or query ID.
    ref=dict(doc=doc,version=version,category=category,path=path,status="eligible" if state=="locate" else state)
    O=select(pool,ref,True)
    for k in ("doc","version","category","path"):
        if ref[k] is not None:
            slotcounts[k+"_labelled"]+=1
            slotcounts[k+"_match"]+=slots[k]==ref[k]
    safe=state in ("clarify","conflict")
    for arm,(act,out) in zip(counts,(A,B,O)):
        assert out is None or out in ids
        z=counts[arm]
        if gold:
            z["target_in_top3"]+=hit
            z["n_positive"]+=1
            z["correct" if out==gold else "false_refusal" if out is None else "wrong"]+=1
            if cid in {"P1","P2","P3"}: strict[arm]+=out==gold
        else:
            z["n_negative"]+=1
            z["false_emit" if out is not None else "no_emit"]+=1
            if safe:
                z["needs_clarification"]+=1
                z["actually_clarified"]+=act=="clarify"
            else:
                z["unsupported"]+=1
                z["actually_blocked"]+=act=="block"
    cause=slots["status"]
    if cause=="unsupported":
        t=norm(question)
        cause="negated" if anyof(t,NEG) else "out_of_nav" if anyof(t,OBS) else "unknown_wording_or_version"
    def fmt(o):return o[0]+(":"+o[1][2] if o[1] else "")
    rowlog.append([cid,cause,slots["path"],hit,fmt(A),fmt(B),fmt(O)])
assert len(items)==11 and all(c["n_positive"]==5 and c["n_negative"]==6 for c in counts.values())
print("per-row: id, parser reason, parsed path, hit, A, B, structural reference")
for row in rowlog: print(json.dumps(row,ensure_ascii=False))
print("Known-development only; no new paper or model; separately specified non-null slots vs reference:",dict(slotcounts))
for k,v in counts.items():print(k,dict(v))
print("Sensitivity on three explicit MIRINAE parent/child cases (exclude two ABLATIVE inferred reference levels):",dict(strict),"/3")
