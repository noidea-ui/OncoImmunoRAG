"""Offline candidate indicators only, not a field review or extractor authority."""
import re
from jats_verified_anchors import ns, local

NUM=r"(?:[1-9][0-9]?|one|two|three|four|five|six|ten)"
CAL=r"(?:months?|years?|mos?\.?|yrs?\.?)"
EVENT=r"(?P<event>(?:preoperative\s+)?irradiation|surgery|randomi[sz]ation|enrollment)"
RELATION=re.compile(rf"\b(?P<n>{NUM})(?:\s*[-–]\s*|\s+)(?P<unit>{CAL})\s+(?:after|from|following|since)\s+(?:the\s+)?{EVENT}\b",re.I)
DURATION=re.compile(rf"\b{NUM}(?:\s*[-–]\s*|\s+){CAL}(?=\s|[,.;)]|$)",re.I)
VETO=re.compile(r"\b(?:before|prior to|not|never|no (?:earlier|later|less|more) than|no longer|either|or|between|instead of|rather than|approximately|about|up to)\b|\b[1-9][0-9]*\s*[-–—/]\s*[1-9]",re.I)
COMPARATOR=re.compile(r"\b(?:within|less than|more than|at least|at most|under|over|maximum|minimum|half|quarter)\b|[<>≤≥±≈~]|(?<=\d)[.,](?=\d)", re.I)
CITATION=re.compile(r"(?:\[\s*)?\d+(?:\s*[,;–-]\s*\d+)*(?:\s*\])?")
WORDS=dict(one=1,two=2,three=3,four=4,five=5,six=6,ten=10)
INLINE={"p","bold","italic","sup","sub","named-content","underline"}

def relation(clause):
    """Recognize only single, explicit exact calendar duration-origin relation."""
    if VETO.search(clause) or COMPARATOR.search(clause):
        return None
    durations=list(DURATION.finditer(clause))
    found=list(RELATION.finditer(clause))
    if len(found)!=1 or len(durations)!=1 or found[0].start()!=durations[0].start():
        return None
    n=found[0]["n"].lower()
    unit=found[0]["unit"].lower()
    event=found[0]["event"].lower()
    if event.endswith("irradiation"):
        event="irradiation"
    return {"duration":(int(n) if n.isdigit() else WORDS[n],"years" if unit.startswith("y") else "months"),
            "origin":"randomization" if event=="randomisation" else event}

def pieces(paragraph,namespace,enabled):
    """No citation text emitted; split at same-namespace bibliographic xref.

    Offsets are relative to flattened original paragraph text, before removing
    citation runs. Unsafe markup rejects the whole paragraph in either mode.
    """
    segments=[]
    buffer=[]
    pos=start=0
    def add(text):
        nonlocal pos
        txt=text or ""
        buffer.append(txt)
        pos+=len(txt)
    def visit(node):
        nonlocal pos,start
        if ns(node.tag)!=namespace:
            raise ValueError("foreign")
        kind=local(node.tag)
        if enabled and kind=="xref" and node.get("ref-type")=="bibr" and not list(node):
            marker=(node.text or "").strip()
            if not CITATION.fullmatch(marker) or marker.startswith("[") != marker.endswith("]"):
                raise ValueError("nonneutral citation")
            segments.append((start,"".join(buffer)))
            buffer.clear()
            pos+=len(node.text or "")
            start=pos
            return
        if kind not in INLINE:
            raise ValueError("unsafe")
        add(node.text)
        for child in node:
            visit(child)
            add(child.tail)
    try:
        visit(paragraph)
    except ValueError:
        return None
    segments.append((start,"".join(buffer)))
    return segments
