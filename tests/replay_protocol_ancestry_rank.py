"""Paired heading ranking with one existing parent field; not a query interpreter."""

import ast
import json
import math
import re
from collections import Counter
from pathlib import Path

from protocol_bilingual_grammar import features


HERE = Path(__file__).parent
K = 3
F = json.loads((HERE / "protocol_ancestry_rank_frozen.json").read_text(encoding="utf-8"))


def shared_text(value):
    # Reuse only the previously frozen lexical normalization, not role/intent/status decisions.
    return features(value)[1]


def catalogue(rows):
    by_key={(doc,ver,section):(role,title,parent) for doc,ver,role,section,title,parent in rows}
    assert len(by_key)==len(rows)
    tokens = {}
    for key,(role,title,parent) in by_key.items():
        terms = shared_text(title)
        if parent is not None:
            parent_role,parent_title,_ = by_key[(*key[:2],parent)]
            assert parent!=key[2] and parent_role==role
            extra = shared_text(parent_title)
        else:
            extra = ""
        tokens[key] = (Counter(terms.split()),Counter((terms+" "+extra).split()))
    return by_key,tokens


def verify_existing_known_catalogue(frozen):
    other = json.loads((HERE / "protocol_hierarchy_cases.json").read_text(encoding="utf-8"))
    before = {(doc,section):(title,anc,position) for doc,section,_,title,anc,position in other["rows"]}
    assert {(d,sec) for d,_,_,sec,_,_ in frozen} == set(before)
    assert {d for d,_,_,_,_,_ in frozen}==set(other["sources"])
    for doc,ver,role,section,title,parent in frozen:
        assert ver=="1" and role=="protocol"
        persisted,ancestors,position=before[(doc,section)]
        assert title==persisted
        if parent is None:
            assert not ancestors
        else:
            assert ancestors and position[:-1]==before[(doc,parent)][2]


def rank_fn():
    # Keep the precise prior BM25 equation/tokenization/tie convention;
    # import only the ranker, not the old comparison/scoring cases.
    tree=ast.parse((HERE / "protocol_catalog_top3.py").read_text(encoding="utf-8"))
    fn,=[node for node in tree.body if isinstance(node,ast.FunctionDef) and node.name=="top3"]
    return compile(ast.Module(body=[fn],type_ignores=[]),"<existing-heading-bm25>","exec")


RANK_CODE=rank_fn()


def predict(rows, question, source, version, role, requested_kind):
    out={m:{"ranked":[],"chosen":None} for m in ("title","title_and_parent")}
    labels,features_by_row=catalogue(rows)
    if requested_kind!="heading":
        return {"gate":"unscorable_nonheading","arms":out}
    if not source or not version:
        return {"gate":"missing_source","arms":out}
    if role!="protocol":
        return {"gate":"unsupported_role","arms":out}
    scope=(source,version)
    potential=[key for key,rec in labels.items() if key[:2]==scope and rec[0]==role]
    if not potential:
        return {"gate":"unsupported_version","arms":out}
    for arm, name in enumerate(out):
        # The ranker gets only known titles plus the optional one actual parent title.
        # Trial, version, role and kind gates are identical and never pull a key from outside its scope.
        units=[(key,"heading",features_by_row[key][arm]) for key in potential]
        env=dict(
            math=math,re=re,units=units,
            avg=sum(t.total() for _,_,t in units)/len(units),
            df=Counter(w for _,_,tokens in units for w in tokens),
        )
        exec(RANK_CODE,env)
        ordered=env["top3"](shared_text(question))
        assert len(ordered)<=K and all(t[1][:2]==scope for t in ordered)
        ids=[t[1][2] for t in ordered]
        chosen=ids[0] if ids and (len(ordered)==1 or not math.isclose(ordered[0][0],ordered[1][0],rel_tol=0,abs_tol=1e-12)) else None
        out[name]={"ranked":ids,"chosen":chosen}
    return {"gate":"heading_scope_only","arms":out}


def scoring(predictions,keys):
    roll={}
    for name,pairs in predictions.items():
        counters={k:Counter() for k in ("title","title_and_parent")}
        for case,report,result in pairs:
            status,gold=keys[case]
            gate=result["gate"]
            if status in {"missing_source","unsupported_role","unsupported_version","unscorable_nonheading"}:
                assert status==gate
            else:
                assert gate=="heading_scope_only"
            row={}
            for arm,x in result["arms"].items():
                c=counters[arm]
                if status=="answerable":
                    c["n_answerable"]+=1
                    hit=gold in x["ranked"]
                    c["hit_at_3"]+=hit
                    c["top1_hit"]+=x["ranked"][:1]==[gold]
                    c["chosen_exact"]+=x["chosen"]==gold
                    c["lexical_budget_miss_or_no_overlap"]+=not hit
                    c["wrong_selection"]+=x["chosen"] is not None and x["chosen"]!=gold
                    c["unselected_answerable"]+=x["chosen"] is None
                elif status=="unscorable_nonheading":
                    c["unscorable_nonheading"]+=1
                    assert x["chosen"] is None
                else:
                    c["n_controls"]+=1
                    c["controls_with_no_selection"]+=x["chosen"] is None
                    c["unsupported_selections"]+=x["chosen"] is not None
                row[arm]=x
            print(json.dumps({"group":name,"probe":case,"scope":report,"status":status,"gate":gate,"arms":row},sort_keys=True))
        roll[name]={
            arm:{k:counter[k] for k in (
                "n_answerable","hit_at_3","top1_hit","chosen_exact","lexical_budget_miss_or_no_overlap",
                "wrong_selection","unselected_answerable","n_controls","controls_with_no_selection",
                "unsupported_selections","unscorable_nonheading",
            )}
            for arm,counter in counters.items()
        }
    return roll


def main():
    verify_existing_known_catalogue(F["records"])
    predictions={"ABLATIVE-2_heading_development":[],"MIRINAE_heading_development":[],
                 "cross_source_control":[],"synthetic_separate":[]}
    by_group={
        "PMC10169374":"ABLATIVE-2_heading_development",
        "PMC12335778":"MIRINAE_heading_development",
        "":"cross_source_control",
    }
    for case,question,doc,ver,role,kind in F["inputs"]:
        result=predict(F["records"],question,doc,ver,role,kind)
        if doc=="PMC10169374":
            assert result["arms"]["title"]==result["arms"]["title_and_parent"]
        predictions[by_group[doc]].append((case,doc,result))
    for case,question,doc,ver,role,kind in F["synthetic_inputs"]:
        result=predict(F["synthetic_records"],question,doc,ver,role,kind)
        predictions["synthetic_separate"].append((case,doc,result))
        if case=="S03":
            assert all(x["chosen"] is None and len(x["ranked"])==2 for x in result["arms"].values())
    # Read answer key only AFTER every rank, positive-threshold and selection decision.
    labels=json.loads((HERE/"protocol_ancestry_labels_frozen.json").read_text(encoding="utf-8"))["reference"]
    assert {case for items in predictions.values() for case,_,_ in items}==set(labels)
    aggregate=scoring(predictions,labels)
    print("HEADING_RANK_AGGREGATE "+json.dumps(aggregate,sort_keys=True))


if __name__=="__main__":
    main()
