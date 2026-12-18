"""Pinned locator audit only; no semantic gold or ranking."""
import hashlib
import json
import re
from urllib.request import build_opener, Request
from urllib.error import URLError
from pmc_neo_jats_snapshot import HOST, LIMIT, PINS, NoRedirect, parse, verify
from jats_verified_anchors import ids, inventory, local, ns, own_nodes, test

SHAS = ("94df89011e6c14da3eaa45e976c30e75ef7d6e9be3b56fc712530d96e301692e",
        "0c598a6aa8348761e7927a84cc9d8c09975f41678f34770a5f8f4bff65d8d146")
CLASSES = {"methods":"methods","materials and methods":"methods","results":"results",
           "endpoints":"endpoints","outcomes":"endpoints","objectives":"objectives",
           "study objectives":"objectives","statistical analysis":"statistics",
           "statistical considerations":"statistics","sample size":"statistics",
           "primary objective and endpoint":"endpoints","efficacy":"results","primary endpoint":"endpoints","secondary endpoints":"endpoints"}

def selected(raw,digest):
    info=inventory(raw,digest)
    root=parse(raw)
    namespace=ns(root.tag)
    bodies=[n for n in root if local(n.tag)=="body" and ns(n.tag)==namespace]
    nodes=list(own_nodes(bodies[0], namespace)) if len(bodies)==1 else []
    nodes_by_id={key:n for n in nodes for key in ids(n)}
    selected=[]
    for a in info["anchors"]:
        node=nodes_by_id[a["id"]]
        titles=[n for n in node if local(n.tag)=="title" and ns(n.tag)==namespace]
        heading=" ".join("".join(titles[0].itertext()).lower().split()) if len(titles)==1 else ""
        kind=a["kind"]
        category=CLASSES.get(heading) if kind=="sec" else kind
        if category:
            rec={"id":a["id"],"kind":kind,"class":category}
            labels=[n for n in node if local(n.tag)=="label" and ns(n.tag)==namespace]
            if kind in {"fig","table-wrap"} and len(labels)==1:
                label=" ".join("".join(labels[0].itertext()).lower().split())
                matched=re.fullmatch(r"(?:fig\.?|figure|table) ([1-9][0-9]?)\.?",label)
                if matched:
                    rec["basic_label_number"]=int(matched[1])
            selected.append(rec)
    return {"registration_status":info["registration_status"],"nct":info["nct"],
            "structured_registration_count":info["structured_registration_count"],
            "unique_ids":len(info["anchors"]),"target_count":len(selected),"targets_capped":selected[:16]}

def main():
    test()
    raw=b\'<article xmlns="urn:article"><body><sec id="s"><title>Results</title></sec><sec id="opaque"><title>Other</title></sec></body></article>\'
    assert selected(raw,hashlib.sha256(raw).hexdigest())["targets_capped"] == [{"id":"s","kind":"sec","class":"results"}]
    opener=build_opener(NoRedirect())
    for pin,digest in zip(PINS,SHAS):
        pmc=pin[0]
        record={"pmcid":pmc,"version":1,"sha256":digest}
        try:
            with opener.open(Request(f"https://{HOST}/{pmc}.1/{pmc}.1.xml"),timeout=15) as result:
                raw=result.read(LIMIT+1)
            if len(raw)>LIMIT:
                raise ValueError("too_large")
            verify(raw,pin)
            record.update(selected(raw,digest),status="surface_only")
        except URLError as exc:
            record.update(status="source_unavailable",http=getattr(exc,"code",None))
        except (ValueError,OSError) as exc:
            status=str(exc)
            record.update(status=status if status in {"md5_mismatch","too_large","unverified_snapshot",
                "unapproved_declaration","wrong_doi_or_pmid","wrong_pmcid"} else "unverified_structure")
        print(json.dumps(record,sort_keys=True),flush=True)

if __name__=="__main__":
    main()
