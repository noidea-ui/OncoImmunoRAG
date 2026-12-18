"""PMC Cloud version 1 metadata checks; never download referenced objects.

https://pmc.ncbi.nlm.nih.gov/tools/pmcaws/
https://pmc-oa-opendata.s3.amazonaws.com/README.txt
"""
from hashlib import sha256
import json
import re
import sys
from urllib.error import URLError
from urllib.parse import urlsplit, parse_qs
from urllib.request import build_opener, HTTPRedirectHandler, Request

HOST="pmc-oa-opendata.s3.amazonaws.com"
BY="https://creativecommons.org/licenses/by/4.0/"
FIXTURES=(("PMC13126119","41501995","10.1093/jncics/pkaf127"),
          ("PMC6820606","31542806","10.1007/s00280-019-03954-8"))

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None

def flag(value):
    return value.lower() if isinstance(value,str) and value.lower() in {"yes","no"} else "unknown"

def asset(data,key,prefix,ext):
    raw=data.get(key)
    if not raw:
        return "not_declared"
    if not isinstance(raw,str):
        return "invalid"
    try:
        u=urlsplit(raw)
        digest=parse_qs(u.query).get("md5",[])
    except ValueError:
        return "invalid"
    bucket_ok=(u.scheme,u.netloc) in {("s3","pmc-oa-opendata"),("https",HOST)}
    path_ok=u.path.startswith("/"+prefix+"/") and u.path.count("/")==2 and u.path.lower().endswith(ext)
    return "declared_md5" if bucket_ok and path_ok and not u.fragment and len(digest)==1 and re.fullmatch(r"[a-fA-F0-9]{32}",digest[0]) else "invalid"

def evaluate(row,raw):
    pmc,pmid,doi=row
    data=json.loads(raw)
    if not isinstance(data,dict):
        raise ValueError("metadata object")
    v=data.get("version")
    identity=(data.get("pmcid")==pmc and str(data.get("pmid"))==pmid
              and isinstance(v,(str,int)) and not isinstance(v,bool) and str(v)=="1"
              and str(data.get("doi","")).lower()==doi)
    license=data.get("license_code")
    # PMC Cloud publishes codes, not per-article license statements.
    cc_by=isinstance(license,str) and license.lower().replace(" ","-") in {"cc-by","cc-by-4.0","by"}
    exact_url=data.get("license_url")==BY
    manuscript=flag(data.get("is_manuscript"))
    retracted=flag(data.get("is_retracted"))
    prefix=pmc+".1"
    return dict(pmcid=pmc,pmid=pmid,doi=doi,requested_version=1,identity_matches=identity,
                cc_by_code=cc_by,exact_article_license_url_confirmed=exact_url,
                manuscript=manuscript,open_access=flag(data.get("is_pmc_openaccess")),retracted=retracted,
                jats=asset(data,"xml_url",prefix,".xml"),pdf=asset(data,"pdf_url",prefix,".pdf"),
                metadata_sha256=sha256(raw).hexdigest(),
                scope="public_metadata_only_family_and_holdout_not_certified")

def test():
    row=FIXTURES[0]
    pmc,pmid,doi=row
    raw=dict(pmcid=pmc,pmid=pmid,doi=doi,version=1,license_code="CC BY",
             is_manuscript="no",xml_url=f"s3://pmc-oa-opendata/{pmc}.1/{pmc}.1.xml?md5="+"0"*32,
             pdf_url="https://example.org/a.pdf?md5="+"0"*32)
    result=evaluate(row,json.dumps(raw).encode())
    assert result["identity_matches"] and result["cc_by_code"]
    assert not result["exact_article_license_url_confirmed"] and result["retracted"]=="unknown"
    assert result["jats"]=="declared_md5" and result["pdf"]=="invalid"
    assert not evaluate(row,json.dumps(dict(raw,version=2)).encode())["identity_matches"]
    print("synthetic: identity, exact license uncertainty, asset boundaries, missing status passed")

def main():
    test()
    if sys.argv[1:]!=["--live"]:
        return
    opener=build_opener(NoRedirect())
    for row in FIXTURES:
        try:
            request=Request(f"https://{HOST}/metadata/{row[0]}.1.json",headers={"Accept":"application/json"})
            with opener.open(request,timeout=12) as res:
                if res.headers.get_content_type()!="application/json":
                    raise ValueError("type")
                raw=res.read(65537)
            if len(raw)>65536:
                raise ValueError("size")
            out=evaluate(row,raw)
        except (URLError,TimeoutError,ValueError) as err:
            out=dict(pmcid=row[0],requested_version=1,result="unknown_metadata_unavailable",
                     http=getattr(err,"code",None))
        print(json.dumps(out,sort_keys=True))

if __name__=="__main__":
    main()
