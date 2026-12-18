"""Generic local unit inventory, not reviewed evidence, no source text logging."""
from collections import Counter
import hashlib
import json
import re
from urllib.request import build_opener, Request
from urllib.error import URLError
from xml.etree import ElementTree
from endpoint_window_jats_inventory import HOST,LIMIT,NoRedirect,PINS,parse,verify,synthetic as prior
from jats_verified_anchors import ids, inventory, local, ns, own_nodes

from endpoint_window_calendar import pieces, relation

SHAS=("21c8286cd97764616440b35b2ebaaef566009eea88c512653d1baf0d2afd2488",
      "07f1ef338a37c820a4db60022c3f07dcd21365f20e8addc3d98a0cb0b3c19eb7")
INLINE={"p","bold","italic","sup","sub","named-content","underline"}
BREAK=re.compile(r";\s*|(?<=[.!?])\s+(?=[A-Z(])")
BLOCK=re.compile(r"\b(?:not (?:reported|measured|defined|assessed|available)|no data|unknown|uncertain|hypothesi[sz]ed|previous study|previous trial|historical)\b",re.I)
AXES={
 "outcome":{"pcr":r"\b(?:pcr|patholog(?:ic|ical) complete response)\b",
            "idfs":r"\b(?:idfs|invasive disease[ -]free survival)\b",
            "radiologic_response":r"\b(?:radiologic(?:al)?|mri|imaging)\s+(?:tumou?r\s+)?response\b"},
 "claim_type":{"planned":r"\b(?:will be (?:measured|assessed|evaluated|estimated)|planned (?:endpoint|analysis)|the (?:primary|secondary) (?:end\s?point|outcome) is)\b",
               "observed":r"\b(?:was observed|were observed|we observed|was recorded|were recorded)\b"},
 "purpose":{"primary":r"\bprimary\s+(?:end\s?point|outcome|objective)\b",
            "secondary":r"\bsecondary\s+(?:end\s?point|outcome|objective)\b",
            "eligibility":r"\b(?:inclusion criterion|eligible patients|eligible participants)\b"},
 "origin":{"irradiation":r"\b(?:after|from|since|following)\s+(?:the\s+)?(?:preoperative\s+)?irradiation\b",
           "surgery":r"\b(?:after|from|since|following)\s+(?:the\s+)?surgery\b",
           "randomization":r"\b(?:after|from|since|following)\s+(?:the\s+)?randomi[sz]ation\b"},
 "assessment":{"surgery":r"\b(?:assessed|evaluated|measured)\s+at\s+(?:(?:the\s+)?time of\s+)?surgery\b"},
 "analysis_set":{"itt":r"\b(?:itt|intention.to.treat|intent.to.treat)\b",
                 "per_protocol":r"\bper[ -]protocol\b"},
 "subgroup":{"pdl1_positive":r"\bpd[ -]l1[ -]+positive\b","pdl1_negative":r"\bpd[ -]l1[ -]+negative\b"},
 "role":{"protocol":r"\b(?:this (?:study|trial) protocol|protocol for this trial)\b",
         "results":r"\b(?:this report presents the results|we report the trial results)\b"},
}
DURATION=re.compile(r"\b(?:within|at|for|over)\s+(?:up to\s+)?(\d{1,2}|one|two|three|four|five|six|ten)[ -]+(day|month|year)s?\b",re.I)

def signals(clause):
    if BLOCK.search(clause):
        return {},True
    labels={}
    mixed=False
    for axis,options in AXES.items():
        found=[key for key,pattern in options.items() if re.search(pattern,clause,re.I)]
        if len(found)>1:
            mixed=True
        elif len(found)==1:
            labels[axis]=found[0]
    duration={tuple(y.lower() for y in hit) for hit in DURATION.findall(clause)}
    if len(duration)>1:
        mixed=True
    if len(duration)==1:
        # Keep duration presence distinct, never publish its numeric value.
        labels["duration"]="explicit"
    return ({},True) if mixed else (labels,False)

def scan(raw,digest,*,with_calendar=False):
    root=parse(raw); namespace=ns(root.tag)
    structural=inventory(raw,digest)
    eligible={x["id"] for x in structural["anchors"] if x["kind"]=="sec"}
    bodies=[n for n in root if local(n.tag)=="body" and ns(n.tag)==namespace]
    out=[]
    dropped=0
    for sec in own_nodes(bodies[0], namespace) if len(bodies)==1 else ():
        keys=ids(sec)&eligible
        if local(sec.tag)!="sec" or len(keys)!=1:
            continue
        key=next(iter(keys))
        paragraphs=[p for p in sec if local(p.tag)=="p" and ns(p.tag)==namespace]
        for ordinal,p in enumerate(paragraphs,1):
            runs=pieces(p,namespace,with_calendar)
            if runs is None:
                dropped+=1
                continue
            for index,(offset,text) in enumerate(runs):
                a=0
                bounds=[(m.start(),m.end()) for m in BREAK.finditer(text)]+[(len(text),len(text))]
                for clause_index,(b,c) in enumerate(bounds):
                    start=a
                    a=c
                    # A split inside an otherwise unfinished sentence never
                    # authorizes either adjacent fragment.
                    if index and clause_index==0 and not runs[index-1][1].rstrip().endswith((".","!","?")):
                        continue
                    if index+1<len(runs) and clause_index==len(bounds)-1 and not text.rstrip().endswith((".","!","?")):
                        continue
                    normal=" ".join(text[start:b].split())
                    if not normal:
                        continue
                    labels,unsafe=signals(normal)
                    if with_calendar:
                        # The stricter path never carries independent lexical
                        # duration/origin hits into its composed relation.
                        labels.pop("duration",None)
                        labels.pop("origin",None)
                        composed=relation(normal) if not unsafe else None
                        if composed:
                            labels.update(composed)
                    out.append({"parent":key,"ordinal":ordinal,"offset":[offset+start,offset+b],
                                "span_sha256":hashlib.sha256(normal.encode()).hexdigest(),
                                "source_sha256":digest,"axes":labels,"unsafe":unsafe})
    return out,dropped

def synthetic():
    prior()
    raw=b'<article xmlns="urn:jats"><body><sec id="s"><p>The primary endpoint is pCR within one year from irradiation. Assessment is at surgery.</p><p>iDFS and pCR were observed.</p><p>pCR was not reported.</p><p>pCR <xref ref-type="bibr">citation</xref></p><p><bold xmlns="urn:fake">pCR</bold></p></sec><sec id="dup"><p>pCR at one year.</p></sec></body><back><ref id="dup"/></back></article>'
    rows,drop=scan(raw,hashlib.sha256(raw).hexdigest())
    assert len(rows)==4 and drop==2 and all(r["parent"]=="s" for r in rows)
    first,second,third,fourth=rows
    assert first["axes"]=={"outcome":"pcr","claim_type":"planned","purpose":"primary","origin":"irradiation","duration":"explicit"}
    assert "origin" not in second["axes"] and "outcome" not in second["axes"]
    assert third["unsafe"] and fourth["unsafe"] and not third["axes"] and not fourth["axes"]
    assert first["span_sha256"]!=second["span_sha256"] and first["offset"][1]<second["offset"][0]
    print("synthetic: actual JATS unit path, direct span fields, mixed/negated/citation/foreign exclusion",flush=True)

def main():
    synthetic()
    opener=build_opener(NoRedirect())
    for pin,digest in zip(PINS,SHAS):
        pmc=pin[0]; message={"pmcid":pmc,"version":1}
        try:
            with opener.open(Request(f"https://{HOST}/{pmc}.1/{pmc}.1.xml"),timeout=15) as result:
                raw=result.read(LIMIT+1)
            if len(raw)>LIMIT: raise ValueError("too_large")
            checked=verify(raw,pin)
            if not checked["article_pmcid_present"]: raise ValueError("missing_pmcid")
            rows,dropped=scan(raw,digest)
            axes=Counter(axis for row in rows for axis in row["axes"])
            # Deterministic document order; shortlist is not filtered by any
            # benchmark query, only by generic presence of several local fields.
            shortlist=[row for row in rows if len(row["axes"])>=3][:12]
            message.update(status="bounded_candidates_only",source_sha256=digest,unit_count=len(rows),
                           dropped_markup_paragraphs=dropped,unsafe_units=sum(r["unsafe"] for r in rows),
                           counts_by_axis=dict(sorted(axes.items())),shortlist=shortlist)
        except URLError as exc:
            message.update(status="source_unavailable",http=getattr(exc,"code",None))
        except (ValueError,ElementTree.ParseError,OSError) as exc:
            message.update(status="bounded_unknown",reason_class=type(exc).__name__)
        print(json.dumps(message,sort_keys=True),flush=True)

if __name__=="__main__":
    main()
