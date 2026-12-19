"""Fixed k=3 same existing rank/selector, fictional stress controls only."""
import contextlib, io, json, runpy
from collections import Counter
from pathlib import Path
with contextlib.redirect_stdout(io.StringIO()):
    prior=runpy.run_path("tests/protocol_catalog_top3.py")
rank,choose=(prior[k] for k in ("top3","choose"))
f=json.loads(Path("tests/protocol_category_falsification.json").read_text())
units=[((doc,ver,anchor),tag,Counter(label.lower().split())) for doc,ver,anchor,tag,label in f["entries"]]
rank.__globals__.update(units=units, avg=sum(t.total() for _,_,t in units)/len(units), df=Counter(w for _,_,t in units for w in t))
counts=[Counter(),Counter()]
for name,doc,ver,category,query,kind,want in f["cases"]:
    pool=rank(query)
    # Query field occupies slot five; label and expected output are evaluator only.
    hit=any(identity==(doc,ver,want) for _,identity,_ in pool)
    if name=="target-below-cap":
        assert not hit and any(identity==(doc,ver,want) and tokens["efficacy"] for identity,_,tokens in units)
    if name=="unique-population": assert hit
    if name=="same-snapshot-nontied":
        same=[s for s,i,t in pool if i[:2]==(doc,ver) and t=="endpoint"]
        assert len(same)==2 and same[0]>same[1]
    if name=="unlabelled-in-scope":
        assert any(i[:2]==(doc,ver) and t=="unknown" for _,i,t in pool)
    result=[choose(pool,doc,ver,category,checked) for checked in (False,True)]
    for c,out in zip(counts,result):
        c["correct_location" if want is not None and out==want else "wrong_location" if want is not None and out is not None else "false_abstention" if want is not None else "correct_abstention" if out is None else "false_emission"]+=1
        if want is not None: c["top3_miss"]+=not hit
    print(name,kind,"shared_top3", [i for _,i,_ in pool], "baseline/treatment",result)
print("fictional only; fixed same BM25 k=3 and no refill; unchanged category check:", *map(dict,counts))
