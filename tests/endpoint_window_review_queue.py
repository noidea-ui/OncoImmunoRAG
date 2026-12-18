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
        self._trusted_parser=trusted_parser
        self._items=()
        self._state="idle"

    def reset(self,source,sha,want,*,version):
        if not (isinstance(source,str) and source and isinstance(sha,str)
                and HEX.fullmatch(sha) and isinstance(version,str) and version
                and valid_fields(want,request=True)):
            return None
        self._request=Request(source,sha,version,want)
        self._fresh=object()
        self._items=()
        self._state="idle"
        return self._fresh

    def receive(self,generation,parser_input):
        # Generation token is server-created, used by instance identity only.
        if (not self._enabled or self._fresh is None or generation is not self._fresh
                or not callable(self._trusted_parser)):
            return False
        request=self._request
        snapshot=self._trusted_parser(parser_input)
        if (generation is not self._fresh or type(snapshot) is not ParserSnapshot or
                (snapshot.source,snapshot.sha,snapshot.version)!=(request.source,request.sha,request.version)
                or snapshot.state not in ("parsed","parse_failed") or type(snapshot.items) is not tuple):
            return False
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
        return select(self._request.wanted,projected,registry,enabled=True)

    def exact_export(self,legacy_payload):
        selection=self.reviewed()
        if not self._enabled or selection["status"]!="exact":
            return legacy_payload
        wanted=dict(zip(NAMES,self._request.wanted))
        if any(wanted[name].state!="require" for name in ("report_role","claim_type","endpoint")):
            return legacy_payload
        # The only added scope comes from the immutable trusted manifest.
        return legacy_payload,selection["reviewed_receipt"]

def test():
    prior()
    k=lambda v:Field("known",v)
    a=Location("synthetic-v1","a"*64,"secA","b"*64,1,0,15)
    b=replace(a,span="c"*64,start=16,end=33)
    ra=Receipt(*location_key(a),axes("unannotated",endpoint=k("pcr"),purpose=k("primary"),origin=k("surgery")))
    rb=Receipt(*location_key(b),axes("unannotated",endpoint=k("pcr"),purpose=k("primary"),origin=Field("reviewed_unknown")))
    independent=(IndependentReview(a,ra),IndependentReview(b,rb))
    exact=axes("any",endpoint=Field("require","pcr"),origin=Field("require","surgery"))
    unknown=axes("any",endpoint=Field("require","pcr"),origin=Field("report_unknown"))
    baseline=b"frozen legacy export"
    q=Queue(enabled=True)
    g=q.reset(a.source,a.sha,exact)
    assert q.receive(g,[a,b],parse_ok=True)
    assert q.pending()==("navigation_only",(a,b)) and q.reviewed()["status"]=="no_independent_review"
    assert q.exact_export(baseline) is baseline
    trusted=Queue(independent_manifest=independent,enabled=True)
    g=trusted.reset(a.source,a.sha,exact)
    assert trusted.receive(g,[a,b],parse_ok=True)
    assert trusted.exact_export(baseline)==(baseline,ra)
    n=trusted.reset(a.source,a.sha,unknown)
    assert trusted.pending()==("idle",()) and not trusted.receive(g,[a],parse_ok=True)
    assert trusted.receive(n,[a,b],parse_ok=True)
    result=trusted.reviewed()
    assert result["status"]=="reviewed_unknown" and result["reviewed_receipt"]==rb
    assert trusted.exact_export(baseline) is baseline
    wrong=trusted.reset(a.source,a.sha,exact)
    assert trusted.receive(wrong,[replace(a,start=1),b],parse_ok=True)
    assert trusted.reviewed()["status"]=="abstain" and trusted.exact_export(baseline) is baseline
    assert trusted.receive(wrong,[a,replace(a,start=1),b],parse_ok=True)
    assert trusted.reviewed()["status"]=="conflict" and trusted.exact_export(baseline) is baseline
    assert trusted.receive(wrong,[a],parse_ok=False)
    assert trusted.pending()==("parse_failed",()) and trusted.reviewed()["status"]=="parse_failed"
    changed=trusted.reset("synthetic-v2","d"*64,exact)
    assert trusted.receive(changed,[a,b],parse_ok=True) and trusted.pending()==("no_candidates",())
    off=Queue(independent_manifest=independent)
    assert not off.receive(off.reset(a.source,a.sha,exact),[a],parse_ok=True)
    assert off.exact_export(baseline) is baseline
    print("synthetic: two same-parent spans, standby vs trusted receipt, tamper/stale/source isolation, parse failure distinct, exact export preservation",flush=True)

if __name__=="__main__":
    test()
