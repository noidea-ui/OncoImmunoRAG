"""Lexical development replay: no key or case-ID feature in ranking."""
from collections import Counter
import math
import re
from jats_verified_anchors import ids, inventory, local, ns, own_nodes, STOP
from pmc_neo_jats_snapshot import parse

K = 3
# Fixed bilingual query vocabulary. Apply equally to raw documents and queries.
ALIASES = (
    (r"病理完全缓解|pathologic(?:al)? complete response", "pcr"),
    (r"残余癌负荷|residual cancer burden", "rcb"),
    (r"意向治疗|intention.to.treat|intent.to.treat", "itt"),
    (r"手术时|at (?:the time of )?surgery|at (?:the time of )?surgical resection", "surgery"),
    (r"术前且未手术|before surgery|prior to surgery", "presurgery"),
    (r"pd.l1\s*阴性|pd.l1[\s−-]*negative", "pdlneg"),
    (r"pd.l1\s*阳性|pd.l1[\s−-]*positive", "pdlpos"),
    (r"样本量|sample size", "sample_size"),
    (r"主要终点|primary objective and endpoint|primary end\s?point", "primary_endpoint"),
)

def tokens(text):
    text=text.casefold()
    for pattern,value in ALIASES:
        text=re.sub(pattern, " "+value+" ",text)
    return re.findall(r"[a-z0-9_]+",text)

def scopes(text):
    tags=set(tokens(text))
    pop=tags & {"itt","pdlneg","pdlpos"}
    if re.search(r"per[ -]protocol",text,re.I):
        pop.add("per_protocol")
    out=tags & {"pcr","rcb"}
    window=tags & {"surgery","presurgery"}
    return pop,out,window

def text_of(node):
    return " ".join(node.itertext()).strip()

# A marker must start a local block or follow an explicit clause separator.
# The identifier constructed here is an internal tuple, not a clickable link.
PANEL = re.compile(r"(?:^|(?<=[.;]))\s*(?:\(([a-z])\)|([a-z])[,.)])\s+", re.I)
RANGE = re.compile(r"\b[a-z]\s*[–—-]\s*[a-z]\b", re.I)

def panel_clauses(caption,namespace):
    blocks=[n for n in caption if ns(n.tag)==namespace and local(n.tag)=="p"]
    if not blocks:
        return []
    found={}
    for block in blocks:
        if any(ns(n.tag)!=namespace or local(n.tag) in STOP for n in block.iter()):
            return []
        text=text_of(block)
        marks=list(PANEL.finditer(text))
        for pos,match in enumerate(marks):
            letter=(match[1] or match[2]).lower()
            clause=text[match.end():marks[pos+1].start() if pos+1<len(marks) else len(text)].strip()
            if letter in found or RANGE.search(clause):
                return []
            found[letter]=clause
    return list(found.items())

def panel_units(node,namespace,sha,doc,key,role):
    caps=[n for n in node if local(n.tag)=="caption" and ns(n.tag)==namespace]
    if len(caps)!=1:
        return []
    units=[]
    for letter,clause in panel_clauses(caps[0], namespace):
        fields=scopes(clause)
        if any(len(values)!=1 for values in fields):
            continue
        if fields[1]=={"rcb"} and not re.search(r"\b(?:RCB|residual cancer burden)\s*(?:class(?:es)?\s*)?0\s*(?:[/–—-]|\bor\b)\s*1\b",clause,re.I):
            continue
        if re.search(r"\b(?:not reported|not measured|missing|expected|assumed|planned|hypothetical)\b",clause,re.I):
            continue
        if fields[0] == {"per_protocol"} or fields[2] != {"surgery"}:
            continue
        units.append(dict(doc=doc,id=key,panel=letter,snapshot_sha=sha,text=clause,terms=Counter(tokens(clause)),
                          fields=fields,role=role,part=None))
    return units

def units(raw,sha,doc,*,with_panels=False):
    root=parse(raw); namespace=ns(root.tag)
    bodies=[n for n in root if local(n.tag)=="body" and ns(n.tag)==namespace]
    if len(bodies)!=1:
        return []
    valid={a["id"]:a["kind"] for a in inventory(raw,sha)["anchors"]}
    out=[]
    classes={}
    def walk(parent,inherited):
        for node in parent:
            kind=local(node.tag)
            if ns(node.tag)!=namespace or kind in STOP:
                continue
            klass=inherited
            titles=[n for n in node if local(n.tag)=="title" and ns(n.tag)==namespace]
            title=text_of(titles[0]).casefold() if len(titles)==1 else ""
            if kind=="sec":
                if title in {"results","efficacy"}: klass="observed"
                elif title in {"methods","materials and methods","primary objective and endpoint",
                               "study objectives","sample size","statistical analysis","objectives"}:
                    klass="planned"
                elif title in {"discussion","background","introduction","conclusions"}: klass="unknown"
            keys=[key for key in ids(node) if valid.get(key)==kind]
            if len(keys)==1:
                key=keys[0]
                blocks=[n for n in node if ns(n.tag)==namespace and local(n.tag) in
                        ({"title","p"} if kind=="sec" else {"label","caption","table"})]
                text=" ".join(text_of(block) for block in blocks)
                if text:
                    # No panel inference; a whole figure mixing scopes cannot establish a panel.
                    part="sample_size" if title=="sample size" else "primary_endpoint" if title=="primary objective and endpoint" else None
                    out.append(dict(doc=doc,id=key,text=text,terms=Counter(tokens(text)),
                                    fields=scopes(text),role=klass,part=part))
                if with_panels and kind=="fig":
                    out.extend(panel_units(node,namespace,sha,doc,key,klass))
            walk(node,klass)
    walk(bodies[0],"unknown")
    return out

def unit_key(unit):
    return (unit["snapshot_sha"],unit["id"],unit["panel"]) if "panel" in unit else unit["id"]

def rank(pool,query):
    q=set(tokens(query)); n=len(pool)
    if not q or not n:return []
    lengths=[sum(d["terms"].values()) for d in pool]
    avg=max(sum(lengths)/n,1)
    df={t:sum(t in d["terms"] for d in pool) for t in q}
    scored=[]
    for d, length in zip(pool,lengths):
        weight=0.
        for term in sorted(q):
            freq=d["terms"][term]
            if freq:
                weight+=math.log(1+(n-df[term]+.5)/(df[term]+.5))*freq*2.2/(freq+1.2*(.25+.75*length/avg))
        if weight>0:
            scored.append((weight,d))
    return sorted(scored,key=lambda x:(-x[0],x[1]["doc"],repr(unit_key(x[1]))))[:K]

def choose(ranked,requirements,role,check_role):
    eligible=[]
    for score,unit in ranked:
        if any(want and unit["fields"][i]!=set(want) for i,want in enumerate(requirements)):
            continue
        if check_role and unit["role"]!=role:
            continue
        eligible.append((score,unit))
    if not eligible or len(eligible)>1 and abs(eligible[0][0]-eligible[1][0])<1e-12:
        return None
    return (eligible[0][1]["doc"],unit_key(eligible[0][1]),eligible[0][1]["role"])

def test():
    fixtures=[dict(doc="p",id="z",terms=Counter(tokens("ITT RCB at surgery")), fields=scopes("ITT RCB at surgery"), role="planned"),
              dict(doc="r",id="x",terms=Counter(tokens("ITT RCB at surgery ITT")), fields=scopes("ITT RCB at surgery"),role="observed")]
    ranked=rank(fixtures,"意向治疗 RCB 手术时")
    req=(("itt",),("rcb",),("surgery",))
    assert len(ranked)==2 and choose(ranked,req,"observed",False)==choose(ranked,req,"observed",True)
    prior=rank(fixtures[:1],"ITT RCB")
    assert choose(prior,req,"observed",False) and choose(prior,req,"observed",True) is None
    assert choose(prior,(("itt",),("pcr",),("surgery",)),"observed",False) is None
    dup=[(1,fixtures[0]),(1,fixtures[1])]
    assert choose(dup,req,"observed",False) is None
    print("synthetic: paired ranking, shared scope, role-only difference, tie abstention",flush=True)
