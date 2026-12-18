"""Offline definition-only proposition test; no fetches, no medical answers."""
from hashlib import sha256
import re
from jats_verified_anchors import ids, inventory, local, ns, own_nodes, parse
from neo_role_rank import units, choose, rank, test

DECLARATION = re.compile(r"^(?:the )?primary (?:end\s?point|outcome) (?:is|was|will be)\b",re.I)

# Match a declared endpoint, not a description that merely mentions outcome
# names somewhere within the same XML section.
DEFINITION = re.compile(
    r"^(?:the )?primary (?:end\s?point|outcome) (?:is|was|will be) "
    r"(?:the (?:proportion|percentage|rate) of (?:participants|patients) "
    r"(?:with|achieving) |the rate of )?(?:residual cancer burden \(rcb\)|residual cancer burden|rcb)"
    r"\s*(?:class(?:es)?\s*)?0\s*(?:/|–|-|or)\s*1\s*"
    r"(?:(?:measured|assessed|evaluated)\s+)?(?:at (?:(?:the )?time of )?surgery|at surgical resection)$",
    re.I,
)
INLINE={"p","bold","italic","sup","sub","named-content","underline"}

def propositions(raw,digest):
    verified=inventory(raw,digest)
    root=parse(raw); namespace=ns(root.tag)
    bodies=[n for n in root if local(n.tag)=="body" and ns(n.tag)==namespace]
    if len(bodies)!=1:
        return {}
    allowed={a["id"] for a in verified["anchors"] if a["kind"]=="sec"}
    out=[]
    declared=0
    for section in own_nodes(bodies[0], namespace):
        if local(section.tag)!="sec":
            continue
        keys=ids(section)&allowed
        if len(keys)!=1:
            continue
        key=next(iter(keys))
        paragraphs=[n for n in section if local(n.tag)=="p" and ns(n.tag)==namespace]
        for i,p in enumerate(paragraphs):
            if any(ns(n.tag)!=namespace or local(n.tag) not in INLINE for n in p.iter()):
                continue
            para="".join(p.itertext())
            for sentence in re.finditer(r"[^.!?]+",para):
                normal=" ".join(sentence[0].strip().split())
                declared+=bool(DECLARATION.match(normal))
                if DEFINITION.fullmatch(normal):
                    pos=f"{digest}:{key}:{i}:{sentence.start()}:{sentence.end()}"
                    span=sha256((pos+":"+normal).encode()).hexdigest()
                    out.append({"section":key,"source_sha256":digest,"paragraph_ordinal":i+1,"span_sha256":span})
    # Explicit competing definitions, even repetitions, cannot authorize a unit.
    return {out[0]["section"]:out[0]} if len(out)==declared==1 else {}

def apply(ranked,requirements,role,check_role, *, intent, enabled=False, verified=None, snapshots=None):
    if not enabled or intent!="definition" or requirements!=((),("rcb",),("surgery",)):
        return choose(ranked,requirements,role,check_role)
    replaced=[]
    verified=verified or {}
    snapshots=snapshots or {}
    for score,unit in ranked:
        # The fixture caller binds verified propositions to (doc, section).
        # Leave other units in the same ranked pool, but out of this intent gate.
        record=verified.get((unit["doc"],unit["id"]))
        if (record and record["section"]==unit["id"] and
                record["source_sha256"]==snapshots.get(unit["doc"])):
            replaced.append((score,{**unit,"fields":(set(),{"rcb"},{"surgery"})}))
    return choose(replaced,requirements,role,check_role)

def fixture(paragraphs, tail=""):
    xml='<article xmlns="urn:jats"><body><sec id="s"><title>Primary objective and endpoint</title>'+paragraphs+'</sec></body>'+tail+'</article>'
    data=xml.encode()
    return data,sha256(data).hexdigest()

def main():
    test()
    claim='The primary endpoint is RCB class 0 or 1 assessed at surgery.'
    data,digest=fixture('<p>'+claim+'</p><p>pCR is a secondary outcome.</p>')
    props=propositions(data,digest)
    assert props["s"]["source_sha256"]==digest and len(props["s"]["span_sha256"])==64
    ranked=rank(units(data,digest,0),"原始研究主要终点 RCB 手术时")
    req=((),("rcb",),("surgery",))
    bound={(0,"s"):props["s"]}
    for check_role in (False,True):
        old=choose(ranked,req,"planned",check_role)
        assert old is None
        assert apply(ranked,req,"planned",check_role,intent="definition",enabled=False,verified=bound)==old
        assert apply(ranked,req,"planned",check_role,intent="definition",enabled=True,verified=bound,snapshots={0:digest})==(0,"s","planned")
        assert apply(ranked,req,"planned",check_role,intent="definition",enabled=True,verified=bound,snapshots={0:"0"*64}) is None
        for intent in ("observed","sample-size","unknown"):
            assert apply(ranked,req,"planned",check_role,intent=intent,enabled=True,verified=bound,snapshots={0:digest})==old
    variant,variant_digest=fixture("<p>The primary endpoint is the rate of RCB 0 or 1 at time of surgery.</p>")
    assert set(propositions(variant,variant_digest))=={"s"}
    for bad,tail in (
        ('<p>The primary endpoint is pCR at surgery.</p>',''),
        ('<p>The primary endpoint is the rate of RCB 0 at time of surgery.</p>',''),
        ('<p>The primary endpoint is the rate of RCB 0 or 1 at time of surgery or later.</p>',''),
        ('<p>The primary endpoint is RCB 0 at surgery.</p>',''),
        ('<p>The primary endpoint is RCB 0 or 1. Patients are assessed at surgery.</p>',''),
        ('<p>For sample size we assumed RCB 0 or 1 at surgery.</p>',''),
        ('<p>We discussed RCB 0 or 1 at surgery.</p>',''),
        ('<p>The primary endpoint is not RCB 0 or 1 at surgery.</p>',''),
        ('<p>'+claim+'</p><p>'+claim+'</p>',''),
        ('<p>'+claim+'</p><p>The primary endpoint is pCR at surgery.</p>',''),
        ('<p xmlns="urn:fake">'+claim+'</p>',''),
        ('<p><bold xmlns="urn:fake">'+claim+'</bold></p>',''),
        ('<p>'+claim+'</p>','<back><ref id="s"/></back>'),
    ):
        candidate,hashval=fixture(bad,tail)
        assert propositions(candidate,hashval)=={}
    print("synthetic: definition-only proposition repairs mixed section in both arms; legacy unchanged; 13 safe rejects",flush=True)

if __name__=="__main__":
    main()
