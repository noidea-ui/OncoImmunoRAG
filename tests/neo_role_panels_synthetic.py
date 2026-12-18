from hashlib import sha256
from neo_role_rank import scopes, units, rank, choose, test

def build(parts, parent="", duplicate="", cls="Results", with_panels=True):
    xml=f'<article><body><sec id="sec"><title>{cls}</title><fig id="group"><caption><title>{parent}</title>{parts}</caption></fig></sec></body>{duplicate}</article>'
    raw=xml.encode()
    digest=sha256(raw).hexdigest()
    return digest,units(raw,digest,0,with_panels=with_panels)

def main():
    test()
    parts='<p>a, ITT RCB 0/1 at surgery. b, ITT pCR at surgery. c, PD-L1 negative pCR at surgery.</p>'
    digest,on=build(parts)
    _,off=build(parts,with_panels=False)
    assert on[:len(off)]==off
    added=on[len(off):]
    assert [x["panel"] for x in added]==["a","b","c"] and all(x["id"]=="group" and x["snapshot_sha"]==digest for x in added)
    actual=rank(on,"PD-L1 陰性 pCR 手术时".replace("陰","阴"))
    assert choose(actual,(("pdlneg",),("pcr",),("surgery",)),"observed",True)==(0,(digest,"group","c"),"observed")
    assert choose(actual,(("pdlpos",),("pcr",),("surgery",)),"observed",True) is None
    invalid=[
        ('<p>a–d ITT pCR at surgery</p>', '', ''),
        ('<p>a, pCR at surgery</p>', 'ITT', ''),
        ('<p>a, ITT pCR</p>', 'at surgery', ''),
        ('<p>a, ITT pCR and RCB at surgery</p>', '', ''),
        ('<p>a, ITT and per-protocol pCR at surgery</p>', '', ''),
        ('<p>a, ITT pCR at surgery. a, ITT RCB at surgery.</p>', '', ''),
        ('<p>(a) ITT pCR at surgery</p>', '', '<back><ref id="group"/></back>'),
        ('<p>a, ITT pCR at surgery</p>'.replace('ITT','<ghost xmlns="urn:fake">ITT</ghost>'), '', ''),
        ('<p>a, ITT pCR before surgery</p>', '', ''),
        ('<p>a, ITT RCB at surgery</p>', '', ''),
        ('<p>a, ITT RCB 0 at surgery</p>', '', ''),
        ('<p>a, ITT RCB 0/1 at surgery not reported</p>', '', ''),
        ('<p>a, expected ITT pCR at surgery</p>', '', ''),
    ]
    for p,h,d in invalid:
        assert not any("panel" in x for x in build(p,h,d)[1])
    print("synthetic: original candidates unchanged; three compound panel ids; local scope, thirteen rejection cases, ranked cohort checks",flush=True)

if __name__=="__main__":
    main()
