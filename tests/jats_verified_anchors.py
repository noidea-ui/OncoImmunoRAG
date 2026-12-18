"""Offline JATS structural inventory. IDs are internal, never guessed URLs."""
from collections import Counter
import hashlib
import json
import re
import sys
from pmc_neo_jats_snapshot import LIMIT, parse, local

XML_ID = "{http://www.w3.org/XML/1998/namespace}id"
XLINK = "{http://www.w3.org/1999/xlink}href"
NCT = re.compile(r"NCT[0-9]{8}")
REG_URL = re.compile(r"https://(?:www\.)?clinicaltrials\.gov/(?:study|ct2/show)/(NCT[0-9]{8})/?")
SAFE_ID = re.compile(r"[A-Za-z_][A-Za-z0-9._:-]{0,127}")
STOP = {"sub-article","article","response","ref-list","ref","back","app-group","app","supplementary-material","related-article","element-citation","mixed-citation"}
ANCHORS = {"sec","fig","table-wrap"}

def ids(node):
    return set(filter(None,(node.get("id"),node.get(XML_ID))))

def ns(tag):
    return tag.partition('}')[0][1:] if tag.startswith('{') else ''

def own_nodes(root, namespace):
    for child in root:
        kind = local(child.tag)
        if kind in STOP or ns(child.tag) != namespace:
            continue
        yield child
        yield from own_nodes(child, namespace)

def registration(node):
    kind=local(node.tag)
    if kind=="related-object":
        if (node.get("source-type")!="clinical-trials-registry"
                or node.get("document-id-type")!="clinical-trial-number"):
            return None
        value=node.get("document-id","")
        link=node.get(XLINK)
        if not NCT.fullmatch(value):
            return None
        if link:
            parsed=REG_URL.fullmatch(link)
            if not parsed or parsed[1]!=value:
                return None
        return value
    if kind=="ext-link" and node.get("ext-link-type") in {"clinical-trial","clinical-trials-registry"}:
        match=REG_URL.fullmatch(node.get(XLINK,""))
        return match[1] if match else None
    return None

def inventory(raw, source_sha):
    if (len(raw)>LIMIT or not re.fullmatch(r"[a-f0-9]{64}",source_sha) or
            hashlib.sha256(raw).hexdigest()!=source_sha):
        raise ValueError("unverified_snapshot")
    root=parse(raw)
    if local(root.tag)!="article":
        raise ValueError("not_an_article")
    namespace=ns(root.tag)
    counts=Counter(x for node in root.iter() for x in ids(node))
    registration_roots=[node for node in root if ns(node.tag)==namespace and local(node.tag) in {"front","body"}]
    trials=sorted({trial for subtree in registration_roots for node in own_nodes(subtree, namespace)
                   if (trial:=registration(node))})
    bodies=[node for node in root if ns(node.tag)==namespace and local(node.tag)=="body"]
    anchors=[]
    for node in own_nodes(bodies[0], namespace) if len(bodies)==1 else ():
        kind=local(node.tag)
        ident=ids(node)
        if kind not in ANCHORS or len(ident)!=1:
            continue
        value=next(iter(ident))
        if SAFE_ID.fullmatch(value) and counts[value]==1:
            anchors.append({"source_sha256":source_sha,"id":value,"kind":kind})
    status="unique" if len(trials)==1 else "competing" if trials else "missing"
    return {"anchors":anchors,"registration_status":status,"nct":trials[0] if status=="unique" else None,
            "structured_registration_count":len(trials),"duplicate_identifier_count":sum(n>1 for n in counts.values())}

def tested(xml):
    raw=xml.encode()
    return inventory(raw,hashlib.sha256(raw).hexdigest())

def test():
    reg='<related-object source-type="clinical-trials-registry" document-id-type="clinical-trial-number" document-id="NCT03875573"/>'
    other=reg.replace("03875573","12345678")
    pre='<article xmlns="urn:jats" xmlns:xlink="http://www.w3.org/1999/xlink">'
    fixture=pre+'<front>'+reg+'</front><body><sec xml:id="kept"/><fig id="clash"/><fig/><table-wrap id="first" xml:id="second"/><table-wrap id="both" xml:id="both"/><response>'+other+'<fig id="foreign"/></response></body><back><ref id="clash">'+other+'</ref></back></article>'
    a=tested(fixture)
    assert a["nct"]=="NCT03875573" and a["duplicate_identifier_count"]==1
    assert [(x["kind"],x["id"]) for x in a["anchors"]]==[("sec","kept"),("table-wrap","both")]
    assert tested(pre+'<body>'+reg+other+'</body></article>')["registration_status"]=="competing"
    for entry in ("<p>NCT03875573</p>", '<ext-link ext-link-type="clinical-trial" xlink:href="https://evil.example/study/NCT03875573"/>', '<ext-link xlink:href="https://clinicaltrials.gov/study/NCT03875573"/>', '<ref-list><ref>'+reg+'</ref></ref-list>'):
        assert tested(pre+'<body>'+entry+'</body></article>')["nct"] is None
    link='<ext-link ext-link-type="clinical-trial" xlink:href="https://clinicaltrials.gov/study/NCT03875573"/>'
    assert tested(pre+'<body>'+link+'</body></article>')["nct"]=="NCT03875573"
    try:
        inventory(b"<article/>","0"*64)
    except ValueError as exc:
        assert str(exc)=="unverified_snapshot"
    else:
        raise AssertionError("incorrect digest")
    mixed=pre+'<body><sec xmlns="urn:fake" id="foreign"><fig xmlns="urn:jats" id="nested"/>'+other+'</sec><fig xmlns="urn:fake" id="collision"/><fig id="collision"/><sec id="keep"/>'+reg+'</body></article>'
    m=tested(mixed)
    assert [a["id"] for a in m["anchors"]]==["keep"] and m["nct"]=="NCT03875573"
    print("synthetic: namespaces, unique and colliding IDs, structured registrations, wrong origin/hash rejected")

def main():
    if sys.argv[1:]==["--self-test"]:
        test()
        return
    if len(sys.argv)!=2:
        raise SystemExit("usage: jats_verified_anchors.py <snapshot-sha256> < article.xml")
    try:
        result=inventory(sys.stdin.buffer.read(LIMIT+1),sys.argv[1])
    except Exception:
        raise SystemExit("unverified JATS snapshot") from None
    print(json.dumps(result,sort_keys=True))

if __name__=="__main__":
    main()
