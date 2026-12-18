"""Offline reviewed-field selection; never infer or fetch evidence."""
from dataclasses import dataclass, fields, replace
import re

HEX=re.compile(r"[a-f0-9]{64}")
ANCHOR=re.compile(r"[A-Za-z_][A-Za-z0-9._:-]{0,127}")
VOCAB={
    "report_role":{"protocol","results","update"},
    "claim_type":{"planned","observed","definition","historical"},
    "purpose":{"primary","secondary","eligibility"},
    "modality":{"pathologic","radiologic","event_followup"},
    "origin":{"irradiation","surgery","randomization","enrollment"},
    "assessment":{"surgery","imaging","followup_visit"},
    "analysis_set":{"itt","per_protocol","safety","modified_itt"},
}
SLUG=re.compile(r"[a-z0-9_]{1,48}")

@dataclass(frozen=True)
class Scope:
    report_role: str|None=None
    claim_type: str|None=None
    purpose: str|None=None
    endpoint: str|None=None
    modality: str|None=None
    duration: tuple[int,str]|None=None
    origin: str|None=None
    assessment: str|None=None
    analysis_set: str|None=None
    subgroup: str|None=None

@dataclass(frozen=True)
class Evidence:
    source: str
    sha: str
    anchor: str
    span_sha: str
    scope: Scope

def valid(scope):
    for f in fields(scope):
        value=getattr(scope,f.name)
        if value is None:
            continue
        if f.name=="duration":
            if not (isinstance(value,tuple) and len(value)==2 and type(value[0]) is int
                    and 1<=value[0]<=1200 and value[1] in ("days","months","years")):
                return False
        elif not isinstance(value,str):
            return False
        elif f.name in VOCAB and value not in VOCAB[f.name]:
            return False
        elif f.name not in VOCAB and (not SLUG.fullmatch(value) or value in {"unknown","unspecified"}):
            return False
    return True

def interval(value):
    count,unit=value
    if unit=="years":
        return count*12,"months"
    return value

def matches(want, actual):
    if not valid(want) or not valid(actual):
        return False
    # Without a known report role, observed claims are not verified. A protocol
    # or historical reference does not satisfy a request for a study finding.
    if want.claim_type=="observed" and actual.report_role not in {"results","update"}:
        return False
    if want.endpoint is not None and actual.purpose in {None,"eligibility"}:
        return False
    for f in fields(want):
        a,b=getattr(want,f.name),getattr(actual,f.name)
        if a is None:
            continue
        if b is None:
            return False
        if f.name=="duration":
            if interval(a)!=interval(b):
                return False
        elif a!=b:
            return False
    return True

def selection(want,ordered, trusted, *, k=3):
    """Fixed reranking prefix; any competing accepted unit yields abstention.

    trusted is an offline review manifest keyed (source, digest, anchor)
    with the single reviewed local-span digest as value. A different scope
    attached to the same trusted span is not trustworthy: the manifest stores
    the immutable reviewed Evidence record, not a provenance-only allowlist.
    """
    if type(k) is not int or k!=3:
        raise ValueError("fixed budget of 3")
    result=[]
    for unit in ordered[:k]:
        if not (isinstance(unit,Evidence) and HEX.fullmatch(unit.sha)
                and HEX.fullmatch(unit.span_sha) and ANCHOR.fullmatch(unit.anchor)):
            continue
        if trusted.get((unit.source,unit.sha,unit.anchor))!=unit:
            continue
        if matches(want,unit.scope):
            result.append(unit)
    return result[0] if len(result)==1 else None

def test():
    one=Scope("protocol","planned","primary","pcr","pathologic",(1,"years"),
              "irradiation","surgery","itt","all")
    unit=Evidence("trial_report","a"*64,"secA","b"*64,one)
    manifest={(unit.source,unit.sha,unit.anchor):unit}
    ask=Scope(claim_type="planned",purpose="primary",endpoint="pcr",modality="pathologic",
              duration=(12,"months"),origin="irradiation",assessment="surgery",analysis_set="itt",subgroup="all")
    assert selection(ask,[unit],manifest)==unit
    failures=[
        replace(one,report_role="protocol",claim_type="observed"),
        replace(one,claim_type="historical"),
        replace(one,purpose="eligibility"),
        replace(one,purpose="secondary"),
        replace(one,modality="radiologic"),
        replace(one,duration=(365,"days")),
        replace(one,origin=None),
        replace(one,origin="surgery"),
        replace(one,assessment="imaging"),
        replace(one,analysis_set="per_protocol"),
        replace(one,analysis_set=None),
        replace(one,subgroup="pdl1_positive"),
        replace(one,subgroup=None),
    ]
    for wrong in failures:
        alt=replace(unit,scope=wrong)
        assert selection(ask,[alt],{(alt.source,alt.sha,alt.anchor):alt}) is None
    tampered=replace(unit,scope=replace(one,duration=(12,"months")))
    assert matches(ask,tampered.scope) and not selection(ask,[tampered],manifest)
    assert not selection(ask,[replace(unit,sha="c"*64)],manifest)
    assert not selection(ask,[replace(unit,span_sha="")],manifest)
    assert not selection(ask,[replace(unit,span_sha="d"*64)],manifest)
    assert not selection(ask,[unit,unit],manifest)
    assert not selection(ask,[None,None,None,unit],manifest)
    protocol_observed=replace(one,claim_type="observed")
    assert not matches(Scope(claim_type="observed"),protocol_observed)
    assert matches(Scope(claim_type="observed"),replace(protocol_observed,report_role="results"))
    assert not matches(Scope(claim_type="observed"),replace(protocol_observed,report_role=None))
    assert not matches(Scope(endpoint="pcr"),replace(one,purpose="eligibility"))
    # Isolated counterexample, not a baseline comparison: collapsing assessment
    # into the origin would wrongly match a surgery clock.
    post_op=replace(ask,origin="surgery")
    assert not matches(post_op,one) and matches(replace(post_op,origin=None),one)
    print("synthetic: verified match, fixed top3, distinct duration/origin/assessment and subgroup/analysis set, 13 typed near-misses rejected, provenance and ties rejected",flush=True)

if __name__=="__main__":
    test()
