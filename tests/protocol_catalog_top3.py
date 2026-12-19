"""Paired navigation only: fixed top3 BM25 over existing public headings."""
import json,re,math
from collections import Counter
from pathlib import Path
src=Path("demo/evidence-review/protocol-section.js").read_text()
units=[]
for source,version,entries in re.findall(r'\["(PMC\d+)",Object\.freeze\(\{version:"(\d+)",.*?sections:Object\.freeze\((\[[^\]]+\])',src,re.S):
    for entry in json.loads(entries):
        name,anchor=entry.split(" · ")
        tag="population" if "population" in name.lower() else "endpoint" if re.search(r"outcome|endpoint",name,re.I) else "unknown"
        units.append(((source,version,anchor),tag,Counter(re.findall(r"[a-z]+",name.lower()))))
assert len(units)==4 and len({u[0] for u in units})==4
avg=sum(t.total() for _,_,t in units)/len(units)
df=Counter(w for _,_,t in units for w in t)
def top3(query):
    q=set(re.findall(r"[a-z]+",query.lower()))
    def score(t):
        return sum(math.log1p((len(units)-df[w]+.5)/(df[w]+.5))*t[w]*2.2/(t[w]+1.2*(.25+.75*t.total()/avg)) for w in sorted(q) if t[w])
    rank=sorted([(score(t),identity,tag) for identity,tag,t in units],key=lambda u:(-u[0],u[1]))
    return [(s,i,t) for s,i,t in rank[:3] if s>0]

def choose(pool,source,version,requested,checked):
    same=[(s,i,t) for s,i,t in pool if i[:2]==(source,version)]
    if checked:
        # Sole treatment: equality to independently supplied heading-class intent.
        if any(t=="unknown" for _,_,t in same): return None
        same=[(s,i,t) for s,i,t in same if t==requested]
    if not same or (len(same)>1 and math.isclose(same[0][0],same[1][0],abs_tol=1e-12)):return None
    return same[0][1][2]

cases=json.loads(Path("tests/protocol_catalog_top3_cases.json").read_text())
counts=[Counter(),Counter()]
for code,source,version,requested,query,raw in cases:
    want=None if raw=="none" else raw
    pool=top3(query)
    hit=any(i==(source,version,want) for _,i,_ in pool)
    result=[choose(pool,source,version,requested,checked) for checked in (False,True)]
    for c,out in zip(counts,result):
        c["correct" if out==want else "refused" if out is None else "wrong"]+=1
        if want is not None:
            c["positive"]+=1
            c["hit3"]+=hit
            c["positive_correct"]+=out==want
        else:
            c["negative"]+=1
            c["false_output"]+=out is not None
    print(code, "gold_in_top3",hit,"baseline/checked",result)
assert counts[0]["hit3"]==counts[1]["hit3"] and counts[0]["positive"]==4 and counts[1]["negative"]==3
print("fixed lexical top3; source+version gate common; category supplied, not parsed:",*[dict(c) for c in counts])
