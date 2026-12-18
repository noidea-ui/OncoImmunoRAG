"""Executable fictional retrieval ablation. No patients, model weights or network.
Fixed top two, same verifier; oracle is an intervention, not deployable retrieval."""
import json
from collections import Counter
# (source, searchable title, indexed scope, verified anchor). All fictional.
docs=[("r1","north north signal update","early","A"),("r2","north signal update","mid","B"),
      ("r3","north followup","late","C"),("r4","south signal","early","D"),
      ("r5","south followup","late",None)]
# Gold is used by evaluation and the oracle only. r5 is intentionally missing
# anchor metadata: retrieving the right report is necessary, not sufficient.
cases=[("north signal","early","r1"),("north signal","mid","r2"),
       ("north signal","late","r3"),("south signal","early","r4"),
       ("south followup","late","r5"),("north signal","other",None),
       ("south signal","mid",None)]
def rank(query,scope,scope_first=False):
    terms=query.split(); family=terms[0]
    def key(d):
        return (scope_first and d[1].split()[0]==family and d[2]==scope,
                sum(Counter(d[1].split())[t] for t in terms))
    return sorted(docs,key=key,reverse=True)[:2]
def verify(query,scope,packet):
    hits=[d for d in packet if d[1].split()[0]==query.split()[0] and d[2]==scope and d[3]]
    return hits[0][0] if len(hits)==1 else None
def run():
    results={}
    for arm in ("lexical","scope_first","oracle"):
        metric=Counter(); rows=[]
        for query,scope,gold in cases:
            packet=rank(query,scope,arm=="scope_first")
            if arm=="oracle" and gold and not any(d[0]==gold for d in packet):
                packet[-1]=next(d for d in docs if d[0]==gold)
            assert len(packet)==len({d[0] for d in packet})==2
            ids=[d[0] for d in packet]; answer=verify(query,scope,packet)
            metric["recall_hits"]+=bool(gold and gold in ids)
            metric["correct_positive"]+=bool(gold and answer==gold)
            metric["wrong_positive"]+=bool(gold and answer and answer!=gold)
            metric["false_on_absent"]+=bool(not gold and answer)
            metric["withheld_despite_hit"]+=bool(gold in ids and not answer)
            rows.append([query,scope,ids,answer])
        results[arm]={"metrics":dict(metric),"rows":rows}
    assert [results[a]["metrics"]["correct_positive"] for a in results]==[3,4,4]
    assert [results[a]["metrics"]["recall_hits"] for a in results]==[4,5,5]
    assert all(v["metrics"]["false_on_absent"]==v["metrics"]["wrong_positive"]==0 for v in results.values())
    assert results["oracle"]["rows"][-2:]==results["lexical"]["rows"][-2:]
    print(json.dumps({"k":2,"answerable":5,"absent":2,"fixture_only":True,"arms":results}))
if __name__=="__main__":run()
