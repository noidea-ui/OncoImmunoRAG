"""Paired candidate inventory, not accuracy or evidence approval."""
from collections import Counter
import json
from urllib.request import build_opener,Request
from urllib.error import URLError
from xml.etree import ElementTree
from endpoint_window_jats_inventory import HOST,LIMIT,NoRedirect,PINS,verify
from endpoint_window_local_units import SHAS,scan
from endpoint_window_calendar_synthetic import main as synthetic

LIMIT_ROWS=12
MIN_AXES=3

def summarize(rows,drop):
    shortlist=[r for r in rows if len(r["axes"])>=MIN_AXES]
    axes=Counter(axis for row in rows for axis in row["axes"])
    return {"units":len(rows),"dropped_markup_paragraphs":drop,
            "unsafe_units":sum(r["unsafe"] for r in rows),
            "axis_counts":dict(sorted(axes.items())),
            "pre_cap":len(shortlist),"truncated":max(0,len(shortlist)-LIMIT_ROWS),
            "shortlist":[{"source_sha256":r["source_sha256"],"parent":r["parent"],
                          "ordinal":r["ordinal"],"offset":r["offset"],
                          "span_digest_prefix":r["span_sha256"][:16],"axes":sorted(r["axes"])}
                         for r in shortlist[:LIMIT_ROWS]]}

def main():
    synthetic()
    opts=dict(source_count=2,minimum_axes=MIN_AXES,cap=LIMIT_ROWS)
    opener=build_opener(NoRedirect())
    ready=0
    for pin,digest in zip(PINS,SHAS):
        pmc=pin[0]; message={"pmcid":pmc,"version":1}
        try:
            with opener.open(Request(f"https://{HOST}/{pmc}.1/{pmc}.1.xml"),timeout=15) as result:
                raw=result.read(LIMIT+1)
            if len(raw)>LIMIT: raise ValueError("too_large")
            checked=verify(raw,pin)
            if not checked["article_pmcid_present"]: raise ValueError("missing_pmcid")
            off,off_drop=scan(raw,digest)
            on,on_drop=scan(raw,digest,with_calendar=True)
            message.update(status="same_snapshot_pair",source_sha256=digest,off=summarize(off,off_drop),
                           on=summarize(on,on_drop))
            ready+=1
        except URLError as exc:
            message.update(status="source_unavailable",http=getattr(exc,"code",None))
        except (ValueError,ElementTree.ParseError,OSError) as exc:
            message.update(status="bounded_unknown",reason_class=type(exc).__name__)
        print(json.dumps(message,sort_keys=True),flush=True)
    print(json.dumps({**opts,"completed_pairs":ready},sort_keys=True),flush=True)

if __name__=="__main__":
    main()
