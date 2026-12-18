"""Offline workbench adapter fixture; no web UI, persistence, uploads or network."""
from dataclasses import dataclass, replace
from types import MappingProxyType
from endpoint_window_reviewed_spans import (Field, Receipt, NAMES, axes, key, valid_fields,
                                             select, synthetic as prior)
from endpoint_window_typed_scope import ANCHOR, HEX

@dataclass(frozen=True)
class Location:
    source: str
    sha: str
    parent: str
    span: str
    ordinal: int
    start: int
    end: int

def location_key(loc):
    return loc.source,loc.sha,loc.parent,loc.span

def valid_location(loc):
    return (type(loc) is Location and isinstance(loc.source,str) and bool(loc.source)
            and all(isinstance(s,str) for s in (loc.sha,loc.parent,loc.span))
            and HEX.fullmatch(loc.sha) and HEX.fullmatch(loc.span) and ANCHOR.fullmatch(loc.parent)
            and all(type(n) is int for n in (loc.ordinal,loc.start,loc.end))
            and loc.ordinal>0 and 0<=loc.start<loc.end)

@dataclass(frozen=True)
class IndependentReview:
    location: Location
    receipt: Receipt

@dataclass(frozen=True)
class Request:
    source: str
    sha: str
    version: str
    wanted: tuple

@dataclass(frozen=True)
class ParserSnapshot:
    source: str
    sha: str
    version: str
    state: str
    items: tuple

class Queue:
    """Independent review manifest supplied only by trusted runtime dependency.

    Constructor injection models that dependency in these fixtures. No caller
    action approves a pending location, no guessed links are produced.
    """
    def __init__(self, *, independent_manifest=None, enabled=False, trusted_parser=None):
        manifest={}
        for entry in independent_manifest or ():
            if (not isinstance(entry,IndependentReview) or not valid_location(entry.location)
                or not isinstance(entry.receipt,Receipt)
                or location_key(entry.location)!=key(entry.receipt)
                or key(entry.receipt) in manifest):
                raise ValueError("invalid or duplicate trusted review")
            manifest[key(entry.receipt)]=entry
        self._manifest=MappingProxyType(manifest)
        self._enabled=enabled
        self._fresh=None
        self._request=None
        self._terminal=False
        self._inside_parser=False
        self._interrupted=False
        self._trusted_parser=trusted_parser
        self._items=()
        self._state="idle"

    def reset(self,source,sha,want,*,version):
        if self._inside_parser:
            self._interrupted=True
            return None
        if not (isinstance(source,str) and source and isinstance(sha,str)
                and HEX.fullmatch(sha) and isinstance(version,str) and version
                and valid_fields(want,request=True)):
            return None
        self._request=Request(source,sha,version,want)
        self._fresh=object()
        self._terminal=False
        self._items=()
        self._state="idle"
        return self._fresh

    def receive(self,generation,parser_input):
        # Generation token is server-created, used by instance identity only.
        if self._inside_parser:
            self._interrupted=True
            return False
        if (not self._enabled or self._terminal or self._fresh is None or generation is not self._fresh
                or not callable(self._trusted_parser)):
            return False
        request=self._request
        self._inside_parser=True
        self._interrupted=False
        try:
            snapshot=self._trusted_parser(parser_input)
        except Exception:
            return False
        finally:
            self._inside_parser=False
        if (self._interrupted or generation is not self._fresh or type(snapshot) is not ParserSnapshot or
                (snapshot.source,snapshot.sha,snapshot.version)!=(request.source,request.sha,request.version)
                or snapshot.state not in ("parsed","parse_failed") or type(snapshot.items) is not tuple):
            return False
        self._terminal=True
        if snapshot.state=="parse_failed":
            self._items=()
            self._state="parse_failed"
            return True
        self._items=tuple(loc for loc in snapshot.items[:3] if valid_location(loc)
                          and (loc.source,loc.sha)==(request.source,request.sha))
        self._state="navigation_only" if self._items else "no_candidates"
        return True

    def pending(self):
        return self._state, self._items

    def reviewed(self):
        if not self._enabled or self._state!="navigation_only":
            return {"status":self._state}
        projected=[]
        seen={}
        for loc in self._items:
            loc_key=location_key(loc)
            if loc_key in seen and seen[loc_key]!=loc:
                return {"status":"conflict"}
            seen[loc_key]=loc
            trusted=self._manifest.get(loc_key)
            projected.append(trusted.receipt if trusted and loc==trusted.location else None)
        if not any(projected):
            return {"status":"no_independent_review"}
        registry={k:v.receipt for k,v in self._manifest.items()}
        result=select(self._request.wanted,projected,registry,enabled=True)
        wanted=dict(zip(NAMES,self._request.wanted))
        if result["status"]=="exact" and any(wanted[name].state!="require" for name in ("report_role","claim_type","endpoint","purpose")):
            return {"status":"navigation_only"}
        return result

    def exact_export(self,legacy_payload):
        selection=self.reviewed()
        if not self._enabled or selection["status"]!="exact":
            return legacy_payload
        # The only added scope comes from the immutable trusted manifest.
        return legacy_payload,selection["reviewed_receipt"]

def test():
    prior()
    k=lambda v:Field("known",v)
    r=lambda v:Field("require",v)
    a=Location("synthetic-v1","a"*64,"secA","b"*64,1,0,15)
    b=replace(a,span="c"*64,start=16,end=33)
    ra=Receipt(*location_key(a),axes("unannotated",report_role=k("protocol"),claim_type=k("planned"),
                                    endpoint=k("pcr"),purpose=k("primary"),origin=k("surgery")))
    rb=Receipt(*location_key(b),axes("unannotated",report_role=k("protocol"),claim_type=k("planned"),
                                    endpoint=k("pcr"),purpose=k("primary"),origin=Field("reviewed_unknown")))
    independent=(IndependentReview(a,ra),IndependentReview(b,rb))
    exact=axes("any",report_role=r("protocol"),claim_type=r("planned"),endpoint=r("pcr"),purpose=r("primary"),origin=r("surgery"))
    unknown=axes("any",report_role=r("protocol"),claim_type=r("planned"),endpoint=r("pcr"),purpose=r("primary"),origin=Field("report_unknown"))
    baseline=b"frozen legacy export"
    good=ParserSnapshot(a.source,a.sha,"v1","parsed",(a,b))
    source2=ParserSnapshot("synthetic-v2","d"*64,"v2","parsed",(a,b))
    packets={"good":good,"wrong-version":replace(good,version="v2"),"new-source":source2,
             "failure":replace(good,state="parse_failed",items=()),
             "tamper":replace(good,items=(replace(a,start=1),b)),
             "conflict":replace(good,items=(a,replace(a,start=1),b))}
    def parser(token):
        return packets.get(token) if isinstance(token,str) else None
    q=Queue(enabled=True,trusted_parser=parser)
    assert not q.receive(None,"good")
    g=q.reset(a.source,a.sha,exact,version="v1")
    assert q.receive(g,"good")
    assert q.pending()==("navigation_only",(a,b)) and q.reviewed()["status"]=="no_independent_review"
    assert q.exact_export(baseline) is baseline
    trusted=Queue(independent_manifest=independent,enabled=True,trusted_parser=parser)
    t=trusted.reset(a.source,a.sha,exact,version="v1")
    assert not trusted.receive(t,"wrong-version") and not trusted.receive(t,packets["failure"])
    assert trusted.pending()==("idle",())
    assert trusted.receive(t,"good") and trusted.exact_export(baseline)==(baseline,ra)
    assert not trusted.receive(t,"good") and trusted.exact_export(baseline)==(baseline,ra)
    assert not trusted.receive(t,"failure") and trusted.exact_export(baseline)==(baseline,ra)
    for wrong in (True,1,1.0,False,None,g,object()):
        assert not trusted.receive(wrong,"failure")
    assert not trusted.receive(t,"wrong-version") and not trusted.receive(t,packets["failure"])
    assert trusted.reset(a.source,a.sha,list(exact),version="v1") is None
    assert trusted.exact_export(baseline)==(baseline,ra)
    for missing in ("report_role","claim_type","endpoint","purpose"):
        ask=tuple(Field("any") if field==missing else exact[i] for i,field in enumerate(NAMES))
        loose=trusted.reset(a.source,a.sha,ask,version="v1")
        assert trusted.receive(loose,"good") and trusted.reviewed()["status"]=="navigation_only"
        assert trusted.exact_export(baseline) is baseline
    n=trusted.reset(a.source,a.sha,unknown,version="v1")
    assert trusted.pending()==("idle",()) and not trusted.receive(t,"good")
    assert trusted.receive(n,"good")
    result=trusted.reviewed()
    assert result["status"]=="reviewed_unknown" and result["reviewed_receipt"]==rb
    assert trusted.exact_export(baseline) is baseline
    newer=trusted.reset(a.source,a.sha,exact,version="v1")
    assert trusted.receive(newer,"tamper")
    assert trusted.reviewed()["status"]=="abstain" and trusted.exact_export(baseline) is baseline
    assert not trusted.receive(newer,"conflict")
    assert trusted.reviewed()["status"]=="abstain"
    newer=trusted.reset(a.source,a.sha,exact,version="v1")
    assert trusted.receive(newer,"conflict")
    assert trusted.reviewed()["status"]=="conflict" and trusted.exact_export(baseline) is baseline
    assert not trusted.receive(newer,"failure")
    assert trusted.reviewed()["status"]=="conflict"
    newer=trusted.reset(a.source,a.sha,exact,version="v1")
    assert trusted.receive(newer,"failure")
    assert trusted.pending()==("parse_failed",()) and trusted.reviewed()["status"]=="parse_failed"
    assert not trusted.receive(newer,"good") and trusted.reviewed()["status"]=="parse_failed"
    def recursive_parser(_):
        assert reentrant.reset(a.source,a.sha,exact,version="v1") is None
        assert not reentrant.receive(rt,"good")
        return good
    reentrant=Queue(enabled=True, trusted_parser=recursive_parser)
    rt=reentrant.reset(a.source,a.sha,exact,version="v1")
    assert not reentrant.receive(rt,"good") and reentrant.pending()==("idle",())
    changed=trusted.reset(source2.source,source2.sha,exact,version="v2")
    assert trusted.receive(changed,"new-source") and trusted.pending()==("no_candidates",())
    off=Queue(independent_manifest=independent,trusted_parser=parser)
    assert not off.receive(off.reset(a.source,a.sha,exact,version="v1"),"good")
    assert off.exact_export(baseline) is baseline
    print("synthetic: opaque instance-bound tokens, source/version/status trust, active-state preservation with one terminal result and reentrancy veto, explicit exact scope",flush=True)

if __name__=="__main__":
    test()
