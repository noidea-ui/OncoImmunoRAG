from endpoint_window_definition_fixture import CASES,REJECT
from endpoint_window_planned_time_linker import fixture,linker,main as prior

def main():
    prior()
    for para,endpoint,kind,origin,bounds,q in CASES:
        raw,digest=fixture('<p>'+para+'</p>')
        assert linker(raw,digest,with_definitions=True)==[]
        assert linker(raw,digest,enabled=True)==[]
        out=linker(raw,digest,enabled=True,with_definitions=True)
        assert len(out)==1,para
        r=out[0]
        assert (r["endpoint"],r["kind"],r["origin"],(r["lower"],r["upper"]),r["origin_qualifier"])==(endpoint,kind,origin,bounds,q)
        assert r["category"]=="planned_definition" and r["status"]=="provisional_syntax"
        assert ("analysis_set" not in r and "report_role" not in r and "population" not in r)
        if para.find("within")>=0:
            assert r["upper_inclusive"] is None
        if para.find("at most")>=0:
            assert r["upper_inclusive"] is True
        if origin is None:
            assert r["origin_status"]=="not_stated_in_syntax" and r["lower"] is None
    for para in REJECT:
        assert linker(*fixture('<p>'+para+'</p>'),enabled=True,with_definitions=True)==[],para
    formerly=fixture('<p>The primary endpoint pCR will be assessed within one year after preoperative irradiation.</p>')
    assert linker(*formerly,enabled=True)==linker(*formerly,enabled=True,with_definitions=True)
    print(f"synthetic: actual JATS definition grammar {len(CASES)} positives {len(REJECT)} rejects; old OFF and prior linker unchanged",flush=True)

if __name__=="__main__":
    main()
