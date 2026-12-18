"""Offline lexical temporal candidate; never associates any endpoint or claim."""
from dataclasses import astuple, dataclass
import re
from endpoint_window_calendar import NUM, CAL, WORDS, relation
from endpoint_window_calendar_synthetic import main as prior
from endpoint_window_typed_temporal_fixture import CASES

ORIGIN=r"(?:preoperative\s+irradiation|irradiation|surgery|randomi[sz]ation|enrollment)"
CONN=r"(?:from|after|following|since)\s+(?:the\s+)?"
SPAN=rf"(?P<n>{NUM})(?:\s*[-–]\s*|\s+)(?P<unit>{CAL})"
UPPER=re.compile(rf"(?P<marker>within|no later than|at most|less than)\s+{SPAN}(?:\s+{CONN}(?P<origin>{ORIGIN}))?",re.I)
RANGE=re.compile(rf"(?:between\s+(?P<low1>{NUM})\s+and\s+|from\s+(?P<low2>{NUM})\s+to\s+){SPAN}\s+{CONN}(?P<origin>{ORIGIN})(?:\s+(?P<incl>inclusive))?",re.I)
HORIZON=re.compile(rf"{SPAN}\s+(?:horizon|of follow-up|follow-up horizon)",re.I)
HISTORY=re.compile(rf"{SPAN}\s+before\s+(?:the\s+)?(?P<origin>{ORIGIN})",re.I)
COUNT=re.compile(rf"(?P<n>{NUM})\s+follow-up visits",re.I)
AGE=re.compile(rf"aged\s+(?P<n>{NUM})\s+years",re.I)
ASSESS=re.compile(r"assessed at (surgery|imaging|follow-up visit)",re.I)
SCHEDULE=re.compile(r"surgery scheduled for (.+)",re.I)

@dataclass(frozen=True)
class Timing:
    kind:str
    lower:int|None
    upper:int|None
    unit:str|None
    origin:str|None
    lower_inclusive:bool|None
    upper_inclusive:bool|None
    context:str="unspecified"

def number(value):
    return int(value) if value.isascii() and value.isdigit() else WORDS[value]

def unit(value):
    return "years" if value.startswith("y") else "months"

def event(value):
    if value is None:
        return None
    if value.endswith("irradiation"):
        return "irradiation"
    return "randomization" if value=="randomisation" else value

def interpret(fragment):
    """Match an isolated entire phrase; absence stays unparsed, not reviewed unknown."""
    if not isinstance(fragment,str) or len(fragment)>256:
        return None
    s=" ".join(fragment.casefold().split()).removesuffix(".")
    for kind,pattern in (("range",RANGE),("upper_window",UPPER),("horizon_unknown_origin",HORIZON),("history",HISTORY)):
        m=pattern.fullmatch(s)
        if not m:
            continue
        n=number(m["n"]); u=unit(m["unit"])
        ev=event(m.groupdict().get("origin"))
        if kind=="range":
            if bool(m["low1"]) and m["incl"]:
                return None  # inclusive marker only supported in explicit from/to grammar
            low=number(m["low1"] or m["low2"])
            if low>=n:
                return None
            incl=True if m["incl"] else None
            return Timing(kind,low,n,u,ev,incl,incl)
        if kind=="upper_window":
            incl={"within":None,"no later than":True,"at most":True,"less than":False}[m["marker"]]
            return Timing(kind,None,n,u,ev,None,incl)
        if kind=="history":
            return Timing(kind,n,n,u,ev,True,True,"before")
        return Timing(kind,None,n,u,None,None,None)
    if m:=COUNT.fullmatch(s):
        n=number(m["n"])
        return Timing("followup_count",n,n,None,None,True,True,"visits")
    if m:=AGE.fullmatch(s):
        n=number(m["n"])
        return Timing("age",n,n,"years",None,True,True,"participant.age")
    if m:=ASSESS.fullmatch(s):
        return Timing("assessment_event",None,None,None,None,None,None,m[1])
    scheduling=SCHEDULE.fullmatch(s)
    tentative=scheduling[1] if scheduling else s
    if re.fullmatch(rf"{SPAN}\s+{CONN}(?P<origin>{ORIGIN})",tentative):
        exact=relation(tentative)
        if exact:
            n,u=exact["duration"]
            return Timing("scheduling" if scheduling else "exact_point",n,n,u,exact["origin"],True,True,
                          "surgery" if scheduling else "unspecified")
    return None

def main():
    prior()
    for phrase,expected in CASES:
        result=interpret(phrase)
        assert (astuple(result) if result else None)==expected,phrase
    assert interpret("toxicity is assessed at six months; the primary endpoint is pCR") is None
    assert interpret("pCR one year after irradiation") is None
    print(f"synthetic typed timing: {len(CASES)} frozen cases plus two endpoint-link rejections; no change to legacy scanner",flush=True)

if __name__=="__main__":
    main()
