"""Known navigation metadata and separate fictional completeness controls."""
import contextlib, io, json, runpy
from collections import Counter
from pathlib import Path
with contextlib.redirect_stdout(io.StringIO()):
    prior=runpy.run_path("tests/protocol_catalog_top3.py")
rank=prior["top3"]
real=json.loads(Path("tests/protocol_hierarchy_cases.json").read_text())
fixture=json.loads(Path("tests/protocol_uniqueness_synthetic.json").read_text())

def directory(rows):
    units=[((doc,"1",sec),cat,Counter(label.split())) for doc,sec,cat,label,path in rows]
    mapping={(doc,"1",sec):(cat,tuple(path)) for doc,sec,cat,label,path in rows}
    assert len(mapping)==len(units)
    rank.__globals__.update(units=units, avg=sum(t.total() for _,_,t in units)/len(units), df=Counter(w for _,_,t in units for w in t))
    return mapping

def choose(pool, doc, cat, path, meta, complete):
    ids=[i for _,i,_ in pool if i[:2]==(doc,"1")]
    if any(i not in meta or meta[i][0]=="unknown" for i in ids):
        return None,None,None
    cats=[i for i in ids if meta[i][0]==cat]
    restricted=[i for i in cats if path is None or meta[i][1]==tuple(path)]
    a=cats[0][2] if len(cats)==1 else None
    b=restricted[0][2] if len(restricted)==1 else None
    if not complete:
        return a,b,"not_evaluated_incomplete"
    global_matches=[i for i,(tag,anc) in meta.items() if i[:2]==(doc,"1")
                    and (tag=="unknown" or (tag==cat and (path is None or anc==tuple(path))))]
    # Directory metadata can only veto; the sole output was already produced in top3 by B.
    return a,b,b if len(global_matches)==1 else None

def measure(stats,mode,gold,found,result):
    for k,out in zip("ABC",result):
        if out=="not_evaluated_incomplete":
            stats[k]["not_evaluated_incomplete"]+=1
            continue
        stats[k]["correct_location" if gold and gold==out else "wrong_location" if gold and out
                 else "false_abstention" if gold else "false_emission" if out else "correct_abstention"]+=1
        if gold: stats[k]["top3_miss"]+=not found

m=directory([row[:-1] for row in real["rows"]])
assert {i[0] for i in m}==set(real["sources"]) and fixture["known_catalog_completeness"]=="unverified"
counts={k:Counter() for k in "ABC"}
for name,doc,cat,path,query,raw in real["cases"]:
    gold=None if raw=="none" else raw
    p=rank(query)
    found=any(i==(doc,"1",gold) for _,i,_ in p)
    out=choose(p,doc,cat,path,m,False)
    measure(counts,name,gold,found,out)
    print("known-development",name,"hit",found,out)
print("A(category+unique) B(+declared ancestor) C(+complete-directory veto):",dict(counts))
s=fixture["synthetic"]
stats={k:Counter() for k in "ABC"}
for name,coverage,query,path,status,gold in s["cases"]:
    rows=s["rows"]+([s["extra_miss_row"]] if gold else [])
    m=directory(rows)
    p=rank(query)
    all_units=rank.__globals__["units"]
    # For the rank-4 control exactly four rows have positive lexical overlap.
    # Shared top3 returned three, so the sole overlapping excluded row is rank 4.
    if not gold:
        overlaps={i for i,_,t in all_units if set(query.split())&set(t)}
        assert len(p)==3 and overlaps-{i for _,i,_ in p}=={("FICT","1","D")}
    found=any(i==("FICT","1",gold) for _,i,_ in p)
    out=choose(p,"FICT","endpoint",path,m,coverage=="declared_complete")
    if gold:
        assert not found and out[1:] == (None,None)
    elif coverage=="declared_complete":
        assert out==("A","A",None)
    else:
        assert out==("A","A","not_evaluated_incomplete")
    measure(stats,name,gold,found,out)
    print("fictional",name,"hit",found,out)
print("fictional control confusion:",dict(stats))
