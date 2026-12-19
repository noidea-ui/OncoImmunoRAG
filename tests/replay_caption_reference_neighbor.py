"""Synthetic-only no-ID query -> scoped BM25 seeds -> one provisional page proposal."""

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re

from scripts.pdf_grid_on_demand import candidate
from tests.replay_explicit_caption_page_synthetic import CaptionShapeIndex
from tests.replay_fda_auto_page import K, PageRank, trusted_page_texts
from tests.replay_pdf_grid_on_demand import pdf, rules


FIXTURE = Path(__file__).with_name("caption_reference_neighbor_frozen.json")
LABELS = Path(__file__).with_name("caption_reference_neighbor_gold.json")
NEAR = 2
ID = r"[0-9]{1,4}[A-Za-z]?"
# Deliberately local and finite: plural only, two IDs or comma/and list of three,
# ending a text clause. Never query this on non-seed pages. No ranges or inferred references.
GROUP = re.compile(
    rf"\bTables[ \t]+(?P<labels>{ID}(?:[ \t]*,[ \t]*{ID})?[ \t]*,?[ \t]+and[ \t]+{ID})(?=[ \t]*(?:[.!?;:]|$))",
    re.I | re.ASCII,
)


def text_stream(lines,has_grid):
    outgoing=[]
    for n,line in enumerate(lines):
        if line is None:
            continue
        if not re.fullmatch(r"[a-zA-Z0-9:., -]+",line):
            raise ValueError("Invalid synthetic fixture text")
        outgoing.append(f"BT /F1 12 Tf 72 {700-17*n} Td ({line}) Tj ET")
    if has_grid:
        outgoing.append(rules(655))
    return "\n".join(outgoing)


def fixture(rows):
    # The source document is invented; tags are independently supplied constraints.
    # This is not a method to infer article, version, or section from arbitrary PDFs.
    data=pdf([text_stream((line,other),has_grid) for _,_,_,line,other,has_grid in rows])
    digest=sha256(data).hexdigest()
    texts=trusted_page_texts(data,digest,len(rows))
    return data,digest,texts,[tuple(r[:3]) for r in rows]


def plural_refs(text):
    # Multiple conflicting groups in one same-scope seed are also returned separately.
    groups=[]
    for line in text.splitlines():
        for match in GROUP.finditer(line):
            IDs=[label.upper() for label in re.findall(ID,match["labels"],re.ASCII)]
            if 2 <= len(IDs) <= 3 and len(set(IDs))==len(IDs):
                groups.append(frozenset(IDs))
    return groups


def lexical_seed(ranker,question,authorized):
    return [authorized[local_page-1] for local_page in ranker.rank(question)]


def propose(original, question_scope, texts, meta, authorized):
    report_version = question_scope[:2]
    base = list(original)
    seeds=[p for p in base if meta[p-1]==question_scope]
    actions={"pages":base,"seed_scans":len(seeds),"caption_index_pages":0,"consistent_refs":[],
             "candidate":None,"displaced":None}
    if not seeds:
        return {**actions,"policy":"no_scoped_seed"}
    scanned=[(p,group) for p in seeds for group in plural_refs(texts[p-1])]
    if not scanned:
        return {**actions,"policy":"no_plural_refs"}
    alternatives={group for _,group in scanned}
    if len(alternatives)!=1:
        return {**actions,"policy":"conflicting_seed_refs"}

    # Check explicit caption metadata over permitted report/version only;
    # outside-shortlist pages cannot provide seed references here.
    index=CaptionShapeIndex([texts[p-1] for p in authorized],
                           scope=report_version,expected_page_count=len(authorized))
    actions["caption_index_pages"]=len(authorized)
    if not index.complete:
        return {**actions,"policy":"incomplete_caption_inventory"}
    labels=next(iter(alternatives))
    seed_pages=sorted({p for p,_ in scanned},key=base.index)
    supported=[]
    for label in sorted(labels):
        shaped=[
            (authorized[local_page-1],line)
            for local_page,line in index.label_positions.get(label,())
            if meta[authorized[local_page-1]-1]==question_scope
        ]
        if len(shaped)>1:
            return {**actions,"policy":"duplicate_caption_shape"}
        if not shaped:
            continue
        page,_=shaped[0]
        reachable=[p for p in seed_pages if 0 < abs(page-p) <= NEAR]
        if reachable:
            p=reachable[0]
            supported.append({"table_id":label,"page":page,"seed_page":p,"seed_rank":base.index(p)+1})
    actions["consistent_refs"]=supported
    if len(supported)>1:
        return {**actions,"policy":"multiple_consistent_refs"}
    if not supported:
        return {**actions,"policy":"no_consistent_neighbor"}
    sole=supported[0]
    page=sole["page"]
    if page in base:
        return {**actions,"policy":"only_consistent_page_already_present"}
    tail=base[-1] if len(base)==K else None
    return {
        **actions,"pages":base[:K-1]+[page],"candidate":sole,"displaced":tail,
        "policy":"one_consistent_neighbor",
    }


def inspect(data,digest,pages,meta,scope):
    if (len(pages)>K or len(set(pages))!=len(pages)
            or any(type(p) is not int or p<1 or p>len(meta) or meta[p-1][:2]!=scope[:2] for p in pages)):
        raise ValueError("Invalid inspection shortlist")
    invoked=[]
    found={}
    for p in pages:
        invoked.append(p)
        observed=candidate(data,digest,p)
        found[p]=observed["status"]
    assert invoked==pages
    return found,invoked


def predict(data,digest,texts,meta,question,scope):
    authorized=[p for p,b in enumerate(meta,1) if b[:2]==scope[:2]]
    ranker=PageRank([texts[p-1] for p in authorized])
    base=lexical_seed(ranker,question,authorized)
    treatment=propose(base,scope,texts,meta,authorized)
    off,off_calls=inspect(data,digest,base,meta,scope)
    on,on_calls=inspect(data,digest,treatment["pages"],meta,scope)
    assert treatment["displaced"] not in on_calls
    assert len(set(on_calls)-set(off_calls))<=1
    assert all(meta[p-1]==scope for p in set(on_calls)-set(off_calls))
    # Do not choose a heading/grid as a verified answer; preserve rank lineage for review.
    return {"baseline":base,"treatment":treatment,"off_inspected":off_calls,
            "on_inspected":on_calls,"off_grid_status":off,"on_grid_status":on}


def evaluate(predictions,references):
    basic=Counter()
    policy=Counter()
    for fixture_id,row in predictions.items():
        key=references[fixture_id]
        arm=row["treatment"]
        c=arm["candidate"]
        proposed=c["page"] if c is not None else None
        assert proposed==key["proposal_page"], (fixture_id,proposed,key)
        assert arm["policy"]==key["policy"],(fixture_id,arm["policy"],key)
        policy[arm["policy"]]+=1
        if fixture_id=="multiple_valid_refs_one_in_budget":
            eligible={x["page"] for x in arm["consistent_refs"]}
            assert eligible=={1,4} and 1 in row["baseline"] and 4 not in row["baseline"]
        if fixture_id=="duplicate_outside_budget_and_neighborhood":
            assert 4 not in row["baseline"] and 6 not in row["baseline"]
        if key.get("must_drop_tail"):
            assert len(row["baseline"])==K and arm["displaced"]==row["baseline"][-1]
        if fixture_id=="good_baseline_tail_displaced":
            assert row["baseline"][-1]==key["target"]==3 and arm["displaced"]==3
            assert row["off_grid_status"][3]=="unverified_grid_candidate" and 3 not in row["on_inspected"]
        if key.get("proposal_grid"):
            assert row["on_grid_status"][proposed]==key["proposal_grid"]
            assert arm["displaced"] not in row["on_inspected"]
        if key.get("target") is not None:
            gold=key["target"]
            before=gold in row["baseline"]
            after=gold in arm["pages"]
            assert before==key["base_hit"] and after==key["candidate_hit"],fixture_id
            basic["with_topic_locators"]+=1
            basic["bm25_hit_at_3"]+=before
            basic["candidate_hit_at_3"]+=after
            basic["wrong_injected_neighbors"]+=int(proposed is not None and gold!=proposed)
            basic["baseline_correct_displaced"]+=int(before and not after)
        basic["case_count"]+=1
        basic["proposals_total"]+=int(c is not None)
        basic["off_grid_calls"]+=len(row["off_inspected"])
        basic["on_grid_calls"]+=len(row["on_inspected"])
        basic["treatment_scoped_seed_pages_scanned"]+=arm["seed_scans"]
        basic["treatment_caption_index_pages"]+=arm["caption_index_pages"]
        print("PROVISIONAL_SYNTHETIC_LINEAGE "+json.dumps({"case":fixture_id,**row},sort_keys=True))
    print("SYNTHETIC_REFERENCE_NEIGHBOR_COUNTS "+json.dumps({"work_and_outcomes":dict(basic),"policies":dict(policy),"maximum_pages_per_arm":K},sort_keys=True))


def main():
    frozen=json.loads(FIXTURE.read_text(encoding="utf-8"))
    scope=tuple(frozen["scope"])
    results={}
    for name,q,rows in frozen["probes"]:
        assert not re.search(r"\d",q)
        data,digest,texts,meta=fixture(rows)
        results[name]=predict(data,digest,texts,meta,q,scope)
    refs=json.loads(LABELS.read_text(encoding="utf-8"))["labels"]
    assert len(results)==18 and set(results)==set(refs)
    evaluate(results,refs)


if __name__=="__main__":
    main()
