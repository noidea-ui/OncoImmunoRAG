"""Public development catalogue identity replay, not retrieval or medical evaluation.
Source demo/evidence-review/catalog.js@ee8830a50f747544325e26ccc566510fcb020f99.
Only metadata keys; file_name aliases are injected catalogue report IDs, not corpus paths.
Position, score and section type are injected identically per arm, not BGE output.
"""
from types import SimpleNamespace as NS
from retrieval.scoped_selector import scoped_select

EV, CM = "NCT04223856", "NCT02632409"
E, J, A = "ev302-esmo-open-2025","cm274-jco-expanded","cm274-ann-oncol-update"
V = {E:(EV,"ESMO Open, August 2025"),J:(CM,"JCO, online October 2024 (2025 issue)"),A:(CM,"Annals of Oncology, 2026 issue (5-year minimum follow-up; not a 5-year landmark)")}
B,D,P = "ev302-f3b","ev302-f3d","ev302-f3a"
I,M,L = "cm274-jco-1b","cm274-jco-2b","cm274-ann-2a-itt"
docs = {B:E,D:E,P:E,I:J,M:J,L:A}
bindings = [(n,v,f) for f,(n,v) in V.items()]
# label, desired locator, report, ordered pool, off/on top1, resolved trial?
cases = [
 ("later report ITT OS",L,A,[I,L],I,L,True),
 ("earlier report ITT OS",I,J,[L,I],L,I,True),
 ("EV with liver OS, opposite population first",B,E,[D,B],D,D,True),
 ("EV with liver OS, other endpoint first",B,E,[P,B],P,P,True),
 ("JCO ITT OS, promotion of same-report wrong PD-L1 row",I,J,[L,M,I],L,M,True),
 ("absent exact report",L,A,[I,M],I,I,True),
 ("absent exact subgroup",B,E,[D,P],D,D,True),
 ("unresolved trial, no unique intended row",None,None,[I,B],I,I,False),
]
for label,want,report,pool,off,on,resolved in cases:
    out=[]
    for enabled in (False,True):
        hits=[NS(score=1-i/10,node=NS(metadata={"file_name":docs[key],"section_type":"primary","key":key})) for i,key in enumerate(pool)]
        n,v=V[report] if resolved else (None,None)
        selected=scoped_select(hits,1,enabled=enabled,trial=n,version=v,bindings=bindings)
        out.append(selected[0].node.metadata["key"])
    assert out==[off,on], (label,out)
    group="ambiguous" if want is None else "exact in pool" if want in pool else "exact missing"
    print(f"{group} | {label} | target={want} | pool={pool} | off/on={out}", flush=True)
