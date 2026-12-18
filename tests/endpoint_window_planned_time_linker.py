"""Provisional fixture-only syntactic link; no clinical certainty and no GET."""
from hashlib import sha256
import re
from jats_verified_anchors import ids, inventory, local, ns, own_nodes, parse
from endpoint_window_local_units import scan
from endpoint_window_typed_temporal import interpret, main as temporal_tests, number, unit
from endpoint_window_calendar import NUM, CAL

endpoint=r"(?:pcr|patholog(?:ic|ical) complete response|idfs|invasive disease[ -]free survival|radiologic response)"
FULL=re.compile(rf"the (?P<purpose>primary|secondary) endpoint,? (?P<endpoint>{endpoint}),? will be assessed (?P<time>[^;:!?]+)",re.I)
QUALIFIER=re.compile(r"\b(?:after|from|following|since)\s+(?:the\s+)?(?P<q>preoperative|postoperative)\s+irradiation\b",re.I)
ENDPOINTS={"pcr":"pcr","pathologic complete response":"pcr","pathological complete response":"pcr",
           "idfs":"idfs","invasive disease-free survival":"idfs","invasive disease free survival":"idfs",
           "radiologic response":"radiologic_response"}

def sentence_link(text,*,definition_mode=False):
    if not isinstance(text,str) or len(text)>400:
        return None
    s=" ".join(text.lower().split())
    if not s.endswith("."):
        return None
    m=FULL.fullmatch(s[:-1])
    if not m:
        return None
    raw=m["time"]
    qualifier=QUALIFIER.search(raw)
    q=qualifier["q"] if qualifier else None
    # The earlier grammar normalizes irradiation; maintain original qualifier
    # explicitly, including the supported postoperative spelling.
    simplified=raw if q!="postoperative" else re.sub(r"\bpostoperative\s+irradiation\b","irradiation",raw)
    point_prefix=simplified.startswith("at ") and not (definition_mode and simplified.startswith("at most "))
    timing=interpret(simplified[3:] if point_prefix else simplified)
    if not timing or point_prefix and timing.kind!="exact_point":
        return None
    if timing.kind not in {"exact_point","upper_window","range","horizon_unknown_origin"}:
        return None
    if timing.origin is None and timing.kind!="horizon_unknown_origin":
        return None
    return {"purpose":m["purpose"],"endpoint":ENDPOINTS[m["endpoint"]],
            "kind":timing.kind,"origin":timing.origin,"origin_qualifier":q,
            "origin_status":"explicit" if timing.origin else "not_stated_in_syntax",
            "unit":timing.unit,"lower":timing.lower,"upper":timing.upper,
            "lower_inclusive":timing.lower_inclusive,"upper_inclusive":timing.upper_inclusive}

DEFINITION=re.compile(rf"the (?P<purpose>primary|secondary) endpoint is the (?:proportion|rate) of (?:participants|patients) (?:with|achieving) (?P<endpoint>{endpoint}) (?P<time>[^;:!?]+)",re.I)
ENDPOINT_HORIZON=re.compile(rf"the (?P<purpose>primary|secondary) endpoint is (?P<n>{NUM})-(?P<unit>{CAL}) (?P<endpoint>{endpoint})",re.I)

def definition_link(text):
    if not isinstance(text,str) or len(text)>400:
        return None
    s=" ".join(text.lower().split())
    if not s.endswith("."):
        return None
    if horizon:=ENDPOINT_HORIZON.fullmatch(s[:-1]):
        return {"purpose":horizon["purpose"],"endpoint":ENDPOINTS[horizon["endpoint"]],
                "kind":"endpoint_horizon","origin":None,"origin_qualifier":None,
                "origin_status":"not_stated_in_syntax","unit":unit(horizon["unit"]),
                "lower":None,"upper":number(horizon["n"]),"lower_inclusive":None,"upper_inclusive":None,
                "category":"planned_definition"}
    m=DEFINITION.fullmatch(s[:-1])
    if not m:
        return None
    # Reuse the already bounded temporal and qualifier grammar; no inference
    # of report role, participant analysis set, or clinical observation.
    typed=sentence_link("The "+m["purpose"]+" endpoint "+m["endpoint"]+" will be assessed "+m["time"]+".",definition_mode=True)
    if not typed or typed["kind"] not in {"exact_point","upper_window","range"}:
        return None
    return {**typed,"category":"planned_definition"}

def linker(raw,digest,*,enabled=False,with_definitions=False):
    if not enabled:
        return []
    checked=inventory(raw,digest)
    root=parse(raw); namespace=ns(root.tag)
    bodies=[n for n in root if local(n.tag)=="body" and ns(n.tag)==namespace]
    if len(bodies)!=1:
        return []
    anchors={a["id"] for a in checked["anchors"] if a["kind"]=="sec"}
    rows,_=scan(raw,digest)
    records={(r["parent"],r["ordinal"]):r for r in rows if r["offset"][0]==0}
    out=[]
    for sec in own_nodes(bodies[0], namespace):
        allowed=ids(sec)&anchors
        if local(sec.tag)!="sec" or len(allowed)!=1:
            continue
        key=next(iter(allowed))
        paragraphs=[p for p in sec if local(p.tag)=="p" and ns(p.tag)==namespace]
        for i,p in enumerate(paragraphs,1):
            record=records.get((key,i))
            if record is None or record["unsafe"]:
                continue
            text="".join(p.itertext())
            # No partial sentence, adjacent competing clause or citation
            # salvage: the supported template covers the entire original p.
            if record["offset"]!=[0,len(text)]:
                continue
            link=sentence_link(text)
            if not link and with_definitions:
                link=definition_link(text)
            if link:
                out.append({"source_sha256":digest,"parent":key,"ordinal":i,"offset":record["offset"],
                            "span_sha256":record["span_sha256"],"status":"provisional_syntax",**link})
    return out

def fixture(body):
    raw=('<article xmlns="urn:jats"><body><sec id="s">'+body+'</sec></body></article>').encode()
    return raw,sha256(raw).hexdigest()

def main():
    temporal_tests()
    positives=[
        ('The primary endpoint pCR will be assessed within one year after preoperative irradiation.',"preoperative","upper_window"),
        ('The secondary endpoint iDFS will be assessed 12 months from postoperative irradiation.',"postoperative","exact_point"),
        ('The primary endpoint pCR will be assessed one year after irradiation.',None,"exact_point"),
        ('The primary endpoint pCR will be assessed at one year after irradiation.',None,"exact_point"),
        ('The primary endpoint iDFS will be assessed five years of follow-up.',None,"horizon_unknown_origin"),
    ]
    for paragraph,qualifier,kind in positives:
        raw,digest=fixture('<p>'+paragraph+'</p>')
        assert linker(raw,digest)==[]
        result=linker(raw,digest,enabled=True)
        assert len(result)==1 and result[0]["origin_qualifier"]==qualifier and result[0]["kind"]==kind
        assert result[0]["origin_status"]==("not_stated_in_syntax" if kind=="horizon_unknown_origin" else "explicit")
        assert result[0]["offset"]==[0,len(paragraph)] and len(result[0]["span_sha256"])==64
    negatives=[
        'The primary endpoint pCR; assessments will run within one year after irradiation.',
        'The primary endpoint pCR and iDFS will be assessed within one year after irradiation.',
        'The primary endpoint pCR will not be assessed within one year after irradiation.',
        'The primary endpoint pCR would be assessed within one year after irradiation.',
        'The primary endpoint pCR will be assessed within one year after irradiation if indicated.',
        'The primary endpoint pCR will be assessed within one year after irradiation.<xref ref-type="bibr">[1]</xref>',
        'The primary endpoint pCR was observed within one year after irradiation.',
        'Surgery is scheduled one year after irradiation; the primary endpoint is pCR.',
        'The primary endpoint pCR will be assessed aged 18 years.',
        'The primary endpoint pCR will be assessed one year before surgery.',
        'The primary endpoint pCR will be assessed over one year of follow-up.',
        'The primary endpoint pCR will be assessed one year after irradiation or surgery.',
        'The primary endpoint pCR will be assessed within one year.',
        'The primary endpoint pCR will be assessed one year after irradiation. It may also be assessed at surgery.',
        '<bold xmlns="urn:fake">The primary endpoint pCR will be assessed within one year after irradiation.</bold>',
    ]
    for p in negatives:
        raw,digest=fixture('<p>'+p+'</p>')
        assert linker(raw,digest,enabled=True)==[],p
    print("synthetic: actual JATS scan + opt-in full planned link, 5 positives and 15 near-miss rejections",flush=True)

if __name__=="__main__":
    main()
