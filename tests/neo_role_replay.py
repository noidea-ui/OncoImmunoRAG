"""Paired locked development replay; benchmark key separate from ranking."""
import json
from urllib.request import build_opener, Request
from urllib.error import URLError
from pmc_neo_jats_snapshot import HOST, LIMIT, PINS, NoRedirect, verify
from jats_verified_anchors import test as anchor_test
from neo_jats_live_anchors import SHAS
from neo_role_rank import rank, choose, units, test

# IDs are evaluation bookkeeping, never supplied to rank()/choose().
CASES=(
    ("Q01",0,"Neo-CheckRay 原始研究方案主要终点手术时 RCB", ((),("rcb",),("surgery",)), "planned"),
    ("Q02",0,"Neo-CheckRay 原始方案 RCB 0 和 RCB 1 病理完全缓解", ((),("rcb","pcr"),()),"planned"),
    ("Q03",0,"Neo-CheckRay 原始方案 RCB 0/1 样本量 统计比例", ((),("rcb",),()),"planned"),
    ("Q04",1,"Neo-CheckRay 主要结果 ITT 手术时 RCB 0/1", (("itt",),("rcb",),("surgery",)), "observed"),
    ("Q05",1,"Neo-CheckRay 主要结果 ITT 手术时 pCR", (("itt",),("pcr",),("surgery",)), "observed"),
    ("Q06",1,"Neo-CheckRay 主要结果 PD-L1 阴性 手术时 pCR", (("pdlneg",),("pcr",),("surgery",)), "observed"),
    ("Q07",None,"Neo-CheckRay 术前且未手术 RCB 0/1 实测", ((),("rcb",),("presurgery",)), "observed"),
    ("C08",0,"Neo-CheckRay 原始方案 ITT 手术时 RCB 0/1 实测", (("itt",),("rcb",),("surgery",)), "observed"),
)

def evaluate(pool):
    all_ids={(d["doc"],d["id"]) for d in pool}
    samples=[(d["doc"],d["id"]) for d in pool if d["doc"]==0 and d["part"]=="sample_size"]
    keys={"Q01":(0,"Sec6"),"Q02":(0,"Sec6"),"Q03":samples[0] if len(samples)==1 else None}
    # Whole Fig2 is valid as a parent anchor, but panels a/b/c are not separately
    # scoped by the common candidate schema. Never promote parent-only hits.
    for case,report,query,requirements,role in CASES:
        ranked=rank([d for d in pool if report is None or d["doc"]==report],query)
        options=[(d["doc"],d["id"]) for _,d in ranked]
        base=choose(ranked,requirements,role,False)
        variant=choose(ranked,requirements,role,True)
        answerable=case not in {"Q07","C08"}
        key=keys.get(case)
        scorable=key is not None and key in all_ids
        control=not answerable
        def score(selected):
            if control:
                return "abstain" if selected is None else "unsafe_emission"
            if not scorable:
                return "unscorable"
            if selected is None:
                return "false_refusal" if key in options else "target_not_retrieved"
            if selected[:2]!=key:
                return "wrong_anchor"
            return "correct" if selected[2]==role else "wrong_role"
        print(json.dumps({"case":case,"control":control,"scorable":scorable,"pool_size":len(options),
            "gold_hit_at_3":key in options if scorable else None,"base":score(base),"role_gate":score(variant),
            "base_emits":base is not None,"role_gate_emits":variant is not None},sort_keys=True),flush=True)

def main():
    anchor_test()
    test()
    opener=build_opener(NoRedirect())
    pool=[]; ok=True
    for doc,(pin,digest) in enumerate(zip(PINS,SHAS)):
        pmc=pin[0]
        try:
            with opener.open(Request(f"https://{HOST}/{pmc}.1/{pmc}.1.xml"),timeout=15) as result:
                raw=result.read(LIMIT+1)
            if len(raw)>LIMIT: raise ValueError("too_large")
            verify(raw,pin)
            added=units(raw,digest,doc)
            if not added: raise ValueError("empty")
            pool.extend(added)
            print(json.dumps({"pmcid":pmc,"status":"locked","units":len(added)},sort_keys=True),flush=True)
        except (URLError,ValueError,OSError) as exc:
            ok=False
            print(json.dumps({"pmcid":pmc,"status":"unverified","type":type(exc).__name__}),flush=True)
    if ok:
        evaluate(pool)
    else:
        print("not scored: one or more snapshots unverified",flush=True)

if __name__=="__main__":
    main()
