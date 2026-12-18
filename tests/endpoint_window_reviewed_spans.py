"""Offline reviewed field records; not an extractor or evidence source."""
from dataclasses import dataclass, fields, replace
from endpoint_window_typed_scope import ANCHOR, HEX, Scope, interval, selection, valid, test

NAMES=tuple(f.name for f in fields(Scope))
ACTUAL_STATES={"known","reviewed_unknown","unannotated","conflict"}
REQUEST_STATES={"any","require","report_unknown"}

@dataclass(frozen=True)
class Field:
    state: str
    value: object=None

@dataclass(frozen=True)
class Receipt:
    source: str
    sha: str
    parent: str
    span: str
    fields: tuple

def key(r):
    return r.source,r.sha,r.parent,r.span

def valid_fields(raw, request=False):
    if not isinstance(raw,tuple) or len(raw)!=len(NAMES):
        return False
    states=REQUEST_STATES if request else ACTUAL_STATES
    valued="require" if request else "known"
    for name,value in zip(NAMES,raw):
        if not isinstance(value,Field) or not isinstance(value.state,str) or value.state not in states:
            return False
        has_value=value.value is not None
        if has_value!=(value.state==valued):
            return False
        if has_value and not valid(Scope(**{name:value.value})):
            return False
    return True

def axes(default,**overrides):
    if set(overrides)-set(NAMES):
        raise ValueError("unrecognized axis")
    return tuple(overrides.get(name,Field(default)) for name in NAMES)

def accepted(want,r):
    if not valid_fields(r.fields):
        return None
    requested=dict(zip(NAMES,want))
    actual=dict(zip(NAMES,r.fields))
    if requested["claim_type"]==Field("require","observed") and actual["report_role"] not in {
            Field("known","results"),Field("known","update")}:
        return None
    if requested["endpoint"].state=="require" and actual["purpose"] not in {
            Field("known","primary"),Field("known","secondary")}:
        return None
    unknown=[]
    for name,q,a in zip(NAMES,want,r.fields):
        if a.state=="conflict":
            return None
        if q.state=="any":
            continue
        if q.state=="report_unknown":
            if a.state!="reviewed_unknown":
                return None
            unknown.append(name)
            continue
        if a.state!="known":
            return None
        x,y=(interval(q.value),interval(a.value)) if name=="duration" else (q.value,a.value)
        if x!=y:
            return None
    return tuple(unknown)

def select(want,ordered,trusted,*,enabled=False):
    if not enabled:
        return selection(want,ordered,trusted)
    if not valid_fields(want,True):
        return {"status":"invalid_request"}
    seen={}
    chosen=[]
    for r in ordered[:3]:
        if not (isinstance(r,Receipt) and isinstance(r.source,str) and r.source
                and all(isinstance(v,str) for v in (r.sha,r.parent,r.span))
                and HEX.fullmatch(r.sha) and HEX.fullmatch(r.span) and ANCHOR.fullmatch(r.parent)):
            continue
        identity=key(r)
        if identity in seen:
            if seen[identity]!=r:
                return {"status":"conflict"}
            continue
        seen[identity]=r
        if trusted.get(identity)!=r:
            continue
        unknown=accepted(want,r)
        if unknown is not None:
            chosen.append((r,unknown))
    if len(chosen)!=1:
        return {"status":"ambiguous" if chosen else "abstain"}
    r,unknown=chosen[0]
    return {"status":"reviewed_unknown" if unknown else "exact", "reviewed_receipt":r,
            "reported_unknown_fields":unknown}

def synthetic():
    test()
    k=lambda v:Field("known",v)
    q=lambda v:Field("require",v)
    scope=axes("unannotated",report_role=k("protocol"),claim_type=k("planned"),purpose=k("secondary"),
               endpoint=k("idfs"),duration=k((5,"years")),origin=Field("reviewed_unknown"),
               analysis_set=k("itt"),subgroup=k("pdl1_positive"))
    a=Receipt("report","a"*64,"secA","b"*64,scope)
    b=replace(a,span="c"*64,fields=axes("unannotated",report_role=k("protocol"),claim_type=k("planned"),
             purpose=k("primary"),endpoint=k("idfs"),duration=k((60,"months")),
             origin=k("randomization"),analysis_set=k("itt"),subgroup=k("all")))
    trusted={key(a):a,key(b):b}
    want=axes("any",purpose=q("secondary"),endpoint=q("idfs"),duration=q((60,"months")),
              analysis_set=q("itt"),subgroup=q("pdl1_positive"))
    assert select(want,[a,b],trusted,enabled=True)["reviewed_receipt"]==a
    req_unknown=axes("any",endpoint=q("idfs"),origin=Field("report_unknown"))
    found=select(req_unknown,[a,b],trusted,enabled=True)
    assert found["status"]=="reviewed_unknown" and found["reviewed_receipt"]==a
    assert found["reported_unknown_fields"]==("origin",)
    assert select(axes("any",endpoint=q("idfs"),origin=q("surgery")),[a,b],trusted,enabled=True)["status"]=="abstain"
    assert select(axes("any",endpoint=q("idfs")),[a,b],trusted,enabled=True)["status"]=="ambiguous"
    assert select(want,[a,a,b],trusted,enabled=True)["reviewed_receipt"]==a
    assert select(want,[b,b,b,a],trusted,enabled=True)["status"]=="abstain"
    for name,change in (("origin",Field("unannotated")),("origin",Field("conflict")),
                        ("subgroup",k("pdl1_negative")),("claim_type",k("historical")),
                        ("duration",k((1825,"days"))),("analysis_set",k("per_protocol"))):
        i=NAMES.index(name)
        alt=replace(a,fields=scope[:i]+(change,)+scope[i+1:])
        assert select(want,[a,alt],trusted,enabled=True)["status"]=="conflict"
        if name=="origin":
            assert select(req_unknown,[alt],{key(alt):alt},enabled=True)["status"]=="abstain"
    i=NAMES.index("claim_type")
    alt=replace(a,fields=scope[:i]+(k("observed"),)+scope[i+1:])
    assert select(axes("any",claim_type=q("observed")),[alt],{key(alt):alt},enabled=True)["status"]=="abstain"
    assert select(axes("any",origin=Field("require")),[a],trusted,enabled=True)["status"]=="invalid_request"
    assert select(axes("any",origin=Field("report_unknown","surgery")),[a],trusted,enabled=True)["status"]=="invalid_request"
    assert select(axes("any",origin=Field(["report_unknown"])),[a],trusted,enabled=True)["status"]=="invalid_request"
    assert select(Scope(),[],{}) is None
    print("synthetic: two reviewed spans in one parent, explicit unknown, dedup without refill, typed scope and provenance conflict guards",flush=True)

if __name__=="__main__":
    synthetic()
