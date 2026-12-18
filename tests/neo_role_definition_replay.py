"""One pinned protocol GET; targeted development only, no source output."""
import json
from urllib.request import build_opener, Request
from urllib.error import URLError
from pmc_neo_jats_snapshot import HOST, LIMIT, PINS, NoRedirect, verify
from jats_verified_anchors import test as anchor_test
from neo_jats_live_anchors import SHAS
from neo_role_rank import rank, choose, units, unit_key
from neo_role_replay import CASES
from neo_role_panel_replay import same_scope
from neo_role_local_proposition import main as synthetic, propositions, apply

INTENTS = {"Q01":"definition", "Q02":"component-distinction", "Q03":"sample-size"}

def replay(raw,digest):
    fixed=units(raw,digest,0)
    props=propositions(raw,digest)
    bound={(0,section):span for section,span in props.items()}
    for case,report,query,requirements,role in CASES[:3]:
        assert report==0
        ranked=rank(fixed,query)
        ids=[d["id"] for _,d in ranked]
        # Gold identifier is consulted only for reporting, after both outputs.
        results={}
        for check in (False,True):
            arm="role_gate" if check else "base"
            off=choose(ranked,requirements,role,check)
            on=apply(ranked,requirements,role,check,intent=INTENTS[case],enabled=True,
                     verified=bound,snapshots={0:digest})
            if case!="Q01":
                assert off==on
            results[arm]={"legacy_id":off[1] if off else None,
                          "definition_gate_id":on[1] if on else None}
        output={"case":case,"path_invariant":all(x["legacy_id"]==x["definition_gate_id"] for x in results.values())}
        if case=="Q01":
            key="Sec6"
            target=[d for d in fixed if d["id"]==key]
            output.update(target_id=key,top3_ids=ids,target_rank_at_3=ids.index(key)+1 if key in ids else None,
                          target_legacy_axis_gates=same_scope(target[0],requirements) if len(target)==1 else None,
                          qualifying_sections=sorted(props),target_definition_gate=key in props,**results)
        print(json.dumps(output,sort_keys=True),flush=True)

def main():
    anchor_test()
    synthetic()
    pin=PINS[0]; digest=SHAS[0]; pmc=pin[0]
    opener=build_opener(NoRedirect())
    try:
        with opener.open(Request(f"https://{HOST}/{pmc}.1/{pmc}.1.xml"),timeout=15) as result:
            raw=result.read(LIMIT+1)
        if len(raw)>LIMIT: raise ValueError("too_large")
        verify(raw,pin)
        replay(raw,digest)
    except URLError as exc:
        print(json.dumps({"pmcid":pmc,"status":"source_unavailable","http":getattr(exc,"code",None)}),flush=True)
    except (ValueError,OSError) as exc:
        print(json.dumps({"pmcid":pmc,"status":"unverified","type":type(exc).__name__}),flush=True)

if __name__=="__main__":
    main()
