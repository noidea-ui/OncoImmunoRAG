"""Known-dev structural navigation only; no source content or hierarchy inference."""
import contextlib, io, json, runpy
from collections import Counter
from pathlib import Path
with contextlib.redirect_stdout(io.StringIO()):
    prior=runpy.run_path("tests/protocol_catalog_top3.py")
rank,choose=(prior[k] for k in ("top3","choose"))
f=json.loads(Path("tests/protocol_hierarchy_cases.json").read_text())
units=[((doc,"1",sec),cat,Counter(label.split())) for doc,sec,cat,label,anc,p in f["rows"]]
# Match authorized metadata to the frozen source, version and local path.
meta={(doc,"1",sec):(f["sources"][doc],tuple(anc),tuple(p)) for doc,sec,cat,label,anc,p in f["rows"]}
assert len(units)==len(meta)==6
for child,parent in (("Sec4","Sec2"),("Sec8","Sec7")):
    ck=("PMC12335778","1",child)
    pk=("PMC12335778","1",parent)
    assert meta[ck][2][:-1]==meta[pk][2]
rank.__globals__.update(units=units, avg=sum(t.total() for _,_,t in units)/len(units), df=Counter(w for _,_,t in units for w in t))

def hierarchy(pool,doc,category,wanted,registered,expected_sha):
    candidates=[(s,i,t) for s,i,t in pool if i[:2]==(doc,"1") and t in (category,"unknown")]
    if any(t=="unknown" or i not in registered or registered[i][0]!=expected_sha for _,i,t in candidates):
        return None
    if wanted is not None:
        candidates=[(s,i,t) for s,i,t in candidates if registered[i][1]==tuple(wanted)]
    return candidates[0][1][2] if len(candidates)==1 else None

stats=[Counter(),Counter()]
for code,doc,cat,wanted,query,raw in f["cases"]:
    gold=None if raw=="none" else raw
    pool=rank(query)
    hit=any(i==(doc,"1",gold) for _,i,_ in pool)
    outcomes=[choose(pool,doc,"1",cat,True),hierarchy(pool,doc,cat,wanted,meta,f["sources"][doc])]
    for counter,out in zip(stats,outcomes):
        counter["correct_location" if gold and gold==out else "wrong_location" if gold and out else "false_abstention" if gold else "false_emission" if out else "correct_abstention"]+=1
        if gold: counter["top3_miss"]+=not hit
    print(code,hit,outcomes)
# Synthetic integrity mutations use the real shortlist interface but do not alter the scored catalogue.
pool=rank("objectives and endpoints")
key=("PMC12335778","1","Sec2")
assert hierarchy(pool,key[0],"endpoint",[],meta,"invalid_snapshot") is None
missing={k:v for k,v in meta.items() if k!=key}
assert hierarchy(pool,key[0],"endpoint",[],missing,f["sources"][key[0]]) is None
assert hierarchy([],key[0],"endpoint",[],meta,f["sources"][key[0]]) is None
print("known-dev navigation only, fixed BM25 top3, synthetic integrity: 3 rejected:",*map(dict,stats))
