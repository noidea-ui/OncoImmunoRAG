"""Paired panel replay; no source text or values leave the runner."""
from collections import Counter
import json
from urllib.request import build_opener, Request
from urllib.error import URLError
from pmc_neo_jats_snapshot import HOST, LIMIT, PINS, NoRedirect, verify
from jats_verified_anchors import ids, ns, local, own_nodes, inventory, test as anchor_test
from neo_jats_live_anchors import SHAS
from neo_role_rank import rank, choose, units, unit_key, panel_clauses, scopes, parse
from neo_role_replay import CASES
from neo_role_panels_synthetic import main as synthetic

# Publisher-confirmed panel labels, evaluation only (not supplied to units/rank).
PANEL_GOLD = {"Q04":"a", "Q05":"b", "Q06":"c"}

def same_scope(d,requirements):
    return [not want or field==set(want) for want,field in zip(requirements,d["fields"])]

def audit(pool, with_panels):
    sample=[(d["doc"],unit_key(d)) for d in pool if d["doc"]==0 and d["part"]=="sample_size"]
    keys={"Q01":(0,"Sec6"),"Q02":(0,"Sec6"),"Q03":sample[0] if len(sample)==1 else None}
    all_ids={(d["doc"],unit_key(d)) for d in pool}
    counts=Counter()
    for case,report,query,requirements,role in CASES:
        if case in PANEL_GOLD:
            compound=(SHAS[1],"Fig2",PANEL_GOLD[case])
            supported=[d for d in pool if unit_key(d)==compound and all(same_scope(d,requirements)) and d["role"]==role]
            keys[case]=(1,compound) if len(supported)==1 else None
        ranked=rank([d for d in pool if report is None or d["doc"]==report],query)
        options=[(d["doc"],unit_key(d)) for _,d in ranked]
        base=choose(ranked,requirements,role,False)
        gated=choose(ranked,requirements,role,True)
        key=keys.get(case); scorable=key is not None and key in all_ids
        control=case in {"Q07","C08"}
        def score(selected):
            if control: return "abstain" if selected is None else "unsafe_emission"
            if not scorable: return "unscorable"
            if selected is None: return "false_refusal" if key in options else "target_not_retrieved"
            if selected[:2]!=key: return "wrong_anchor"
            return "correct" if selected[2]==role else "wrong_role"
        diagnostic={}
        if case in {"Q01","Q03"}:
            target=[d for d in pool if (d["doc"],unit_key(d))==key]
            diagnostic={"target_id":key[1] if key else None,"target_supported_unit_count":len(target),
                "target_rank_at_3":options.index(key)+1 if key in options else None,
                "target_axis_gates":dict(zip(("population","endpoint","window"),same_scope(target[0],requirements))) if len(target)==1 else None,
                "base_winner":base[1] if base else None,
                "gated_winner":gated[1] if gated else None}
        row={"panel_option":"on" if with_panels else "off","case":case,"control":control,
             "scorable":scorable,"top3_hit":key in options if scorable else None,
             "base":score(base),"role_gate":score(gated),
             "base_emits":base is not None,"role_gate_emits":gated is not None,**diagnostic}
        print(json.dumps(row,sort_keys=True),flush=True)
        for arm in ("base","role_gate"):
            counts[arm+":"+row[arm]]+=1
    print(json.dumps({"panel_option":"on" if with_panels else "off","counts":dict(counts)},sort_keys=True),flush=True)

def diagnostic_fig2(raw,digest):
    root=parse(raw); namespace=ns(root.tag)
    if not any(x["id"]=="Fig2" and x["kind"]=="fig" for x in inventory(raw,digest)["anchors"]):
        return {"target_parent_unique":False}
    bodies=[x for x in root if local(x.tag)=="body" and ns(x.tag)==namespace]
    if len(bodies)!=1:
        return {"target_parent_unique":False}
    node=next(x for x in own_nodes(bodies[0], namespace) if "Fig2" in ids(x))
    caps=[x for x in node if local(x.tag)=="caption" and ns(x.tag)==namespace]
    blocks=[n for n in caps[0] if ns(n.tag)==namespace and local(n.tag)=="p"] if len(caps)==1 else []
    clauses=panel_clauses(caps[0],namespace) if len(caps)==1 else []
    axes=[scopes(clause) for _,clause in clauses]
    return {"target_parent_unique":True,"caption_count":len(caps),"caption_paragraph_count":len(blocks),
            "recognizable_panel_clauses":len(clauses),
            "missing_or_mixed_population":sum(len(axis[0])!=1 for axis in axes),
            "missing_or_mixed_endpoint":sum(len(axis[1])!=1 for axis in axes),
            "missing_or_mixed_window":sum(len(axis[2])!=1 for axis in axes)}

def main():
    anchor_test()
    synthetic()
    opener=build_opener(NoRedirect())
    pool_off=[];pool_on=[];ok=True
    for doc,(pin,digest) in enumerate(zip(PINS,SHAS)):
        pmc=pin[0]
        try:
            with opener.open(Request(f"https://{HOST}/{pmc}.1/{pmc}.1.xml"),timeout=15) as result:
                raw=result.read(LIMIT+1)
            if len(raw)>LIMIT: raise ValueError("too_large")
            verify(raw,pin)
            off=units(raw,digest,doc); on=units(raw,digest,doc,with_panels=True)
            assert off==[d for d in on if "panel" not in d] and off
            pool_off.extend(off);pool_on.extend(on)
            if doc==1:
                print(json.dumps({"fig2_diagnostic":diagnostic_fig2(raw,digest)},sort_keys=True),flush=True)
            print(json.dumps({"pmcid":pmc,"status":"locked","original_invariance":True,"off_units":len(off),
                              "added_panels":len(on)-len(off)},sort_keys=True),flush=True)
        except (URLError,ValueError,OSError) as exc:
            ok=False
            print(json.dumps({"pmcid":pmc,"status":"unverified","type":type(exc).__name__}),flush=True)
    if not ok:
        print("not scored: one or more snapshots unverified",flush=True)
        return
    audit(pool_off,False)
    audit(pool_on,True)

if __name__=="__main__":
    main()
