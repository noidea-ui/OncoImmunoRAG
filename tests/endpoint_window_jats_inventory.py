"""Bounded in-memory structural pinning; never log source titles or values."""
from hashlib import sha256
import json
from urllib.request import build_opener, Request
from urllib.error import URLError
from xml.etree import ElementTree
from jats_verified_anchors import ids, inventory, local, ns, STOP, test as anchor_test
from pmc_neo_jats_snapshot import HOST, LIMIT, NoRedirect, parse, verify, tests

PINS=(
    ("PMC10169374","37161377","10.1186/s12885-023-10910-6","90ff9cd06f1be09416d3ca0ad40613fc"),
    ("PMC12335778","40783751","10.1186/s12885-025-14673-0","7590d70f743ffb2d654fee4a51c2adbe"),
)
CLASSES={
    "objectives and endpoints":"objectives_endpoints",
    "endpoints":"endpoints",
    "study outcomes":"study_outcomes",
    "study endpoints":"study_endpoints",
    "outcomes":"outcomes",
    "primary endpoint":"primary_endpoint",
    "secondary endpoints":"secondary_endpoints",
    "key inclusion criteria":"key_inclusion",
    "inclusion criteria":"inclusion",
    "eligibility criteria":"eligibility",
    "study population":"study_population",
}

def inspect(raw,digest):
    verified=inventory(raw,digest)
    root=parse(raw); namespace=ns(root.tag)
    bodies=[n for n in root if local(n.tag)=="body" and ns(n.tag)==namespace]
    allowed={a["id"] for a in verified["anchors"] if a["kind"]=="sec"}
    found=[]
    def walk(parent,path=(),parent_classes=()):
        for i,node in enumerate(parent,1):
            if ns(node.tag)!=namespace or local(node.tag) in STOP:
                continue
            current=path+(i,)
            titles=[n for n in node if local(n.tag)=="title" and ns(n.tag)==namespace]
            heading=" ".join("".join(titles[0].itertext()).lower().split()) if len(titles)==1 else ""
            category=CLASSES.get(heading) if local(node.tag)=="sec" else None
            if category:
                keys=ids(node)&allowed
                found.append({"id":next(iter(keys)) if len(keys)==1 else None,"class":category,
                              "sibling_path":list(current),"ancestor_classes":list(parent_classes)})
            walk(node,current,parent_classes+(category,) if category else parent_classes)
    if len(bodies)==1:
        walk(bodies[0])
    return {"body_count":len(bodies),"own_structured_registration_status":verified["registration_status"],
            "unique_own_section_ids":len(allowed),"classified_targets":len(found),"targets_capped":found[:12]}

def synthetic():
    tests()
    anchor_test()
    raw=b'<article xmlns="urn:jats"><body><sec id="s"><title>Objectives and endpoints</title><sec id="e"><title>Endpoints</title></sec><sec id="dup"><title>Inclusion criteria</title></sec><sec xmlns="urn:fake" id="fake"><title>Study outcomes</title></sec></sec></body><back><ref id="dup"/></back></article>'
    found=inspect(raw,sha256(raw).hexdigest())
    assert [r["id"] for r in found["targets_capped"]]==["s","e",None]
    assert found["targets_capped"][1]["ancestor_classes"]==["objectives_endpoints"]
    assert found["targets_capped"][1]["sibling_path"]==[1,2]
    print("synthetic: safe classified heading path, foreign namespace and global duplicate guard",flush=True)

def main():
    synthetic()
    opener=build_opener(NoRedirect())
    for pin in PINS:
        pmc=pin[0]; path=f"/{pmc}.1/{pmc}.1.xml"
        record={"pmcid":pmc,"version":1,"official_path":path}
        try:
            with opener.open(Request(f"https://{HOST}{path}"),timeout=15) as result:
                raw=result.read(LIMIT+1)
            if len(raw)>LIMIT: raise ValueError("too_large")
            before=verify(raw,pin)
            if not before["article_pmcid_present"]: raise ValueError("missing_own_pmcid")
            digest=sha256(raw).hexdigest()
            record.update(bytes=len(raw),sha256=digest,exact_own_article_identity=True,status="verified_structure")
            record.update(inspect(raw,digest))
        except URLError as exc:
            record.update(status="source_unavailable",http=getattr(exc,"code",None))
        except (ValueError,ElementTree.ParseError,OSError) as exc:
            reason=str(exc)
            record.update(status=reason if reason in {"md5_mismatch","too_large","unapproved_declaration",
                          "missing_own_pmcid","wrong_pmcid","wrong_doi_or_pmid"} else "bounded_unknown")
        print(json.dumps(record,sort_keys=True),flush=True)

if __name__=="__main__":
    main()
