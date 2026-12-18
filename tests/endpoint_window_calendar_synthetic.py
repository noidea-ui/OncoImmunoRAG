from hashlib import sha256
from endpoint_window_calendar import relation
from endpoint_window_local_units import scan, synthetic as prior

def fixture(parts):
    raw=('<article xmlns="urn:jats"><body><sec id="s">'+parts+'</sec></body></article>').encode()
    return raw,sha256(raw).hexdigest()

def main():
    prior()
    assert relation("Outcome assessed 1-yr after preoperative irradiation.")=={"duration":(1,"years"),"origin":"irradiation"}
    assert relation("Outcome 12 months from randomisation.")=={"duration":(12,"months"),"origin":"randomization"}
    for bad in (
       "Outcome before surgery at one year.", "12th month after surgery.",
       "Follow-up had 12 visits after surgery.", "We assess at surgery after one year of follow-up.",
       "No later than one year after surgery.", "One year after surgery or if withdrawn.", "pCR is either at one year after irradiation or at surgery.",
       "1-2 years after surgery.", "Between 1 and 2 years after surgery.",
       "One year after surgery and 12 months from irradiation.", "Not 1 year after surgery.",
       "We assess at one year and after surgery.", "365 days from surgery.",
       "1.5 years after surgery.", "one and a half years after surgery.",
       "within one year after irradiation.", "less than one year after surgery.",
       "at least one year after surgery.", "≥1 year after surgery.",
       "±1 year after surgery.", "1,000 years after surgery.",
    ):
        assert relation(bad) is None,bad
    quote='<xref ref-type="bibr">[1]</xref>'
    raw,digest=fixture('<p>pCR at one year and after surgery.</p><p>Not '+quote+
         'pCR 1-yr after surgery.</p><p>pCR 1 year '+quote+' after surgery.</p>'+
         '<p>pCR 1-yr after irradiation. '+quote+' pCR 12 months from randomization.</p>'+
         '<p>pCR 1-yr after irradiation.<xref ref-type="fig">[2]</xref></p>'+
         '<p>pCR 1-yr after irradiation.<xref xmlns="urn:foreign" ref-type="bibr">[2]</xref></p>')
    off,drop_off=scan(raw,digest)
    on,drop_on=scan(raw,digest,with_calendar=True)
    assert len(off)==1 and drop_off==5 and "origin" in off[0]["axes"]
    assert drop_on==2 and [row["ordinal"] for row in on]==[1,4,4]
    assert "origin" not in on[0]["axes"] and "duration" not in on[0]["axes"]
    assert [row["axes"].get("origin") for row in on[1:]]==["irradiation","randomization"]
    assert on[1]["offset"][1]<on[2]["offset"][0] and on[1]["span_sha256"]!=on[2]["span_sha256"]
    raw,digest=fixture("<p>At one year after irradiation, the primary endpoint is quality of life; pCR will be assessed at surgery.</p>")
    separated,_=scan(raw,digest,with_calendar=True)
    assert len(separated)==2 and separated[0]["axes"]["origin"]=="irradiation" and "outcome" not in separated[0]["axes"]
    assert separated[1]["axes"]["outcome"]=="pcr" and "origin" not in separated[1]["axes"]
    raw,digest=fixture('<p>pCR at 1.5 years after surgery.</p><p>pCR within one year after irradiation.</p>'
       '<p>Participants will have surgery one year after irradiation; pCR will be assessed.</p>'
       '<p>pCR one year after surgery.<xref ref-type="bibr">not reported</xref></p>'
       '<p>pCR one year after surgery.<xref ref-type="bibr"/></p>')
    uncertain,dropped=scan(raw,digest,with_calendar=True)
    assert dropped==2 and len(uncertain)==4
    assert all("duration" not in row["axes"] for row in uncertain[:2])
    assert uncertain[2]["axes"].get("origin")=="irradiation" and "outcome" not in uncertain[2]["axes"]
    assert uncertain[3]["axes"].get("outcome")=="pcr" and "origin" not in uncertain[3]["axes"]
    print("synthetic: explicit calendar pair, 21 relation rejects, semicolon separation, citation barriers incl lost negation, legacy OFF unchanged",flush=True)

if __name__=="__main__":
    main()
