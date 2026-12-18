"""PMC Cloud version 1 metadata checks; never download referenced objects.

https://pmc.ncbi.nlm.nih.gov/tools/pmcaws/
https://pmc-oa-opendata.s3.amazonaws.com/README.txt
"""
from hashlib import sha256
import json
import re
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit, parse_qs
from urllib.request import build_opener, HTTPRedirectHandler, Request

HOST="pmc-oa-opendata.s3.amazonaws.com"
BY="https://creativecommons.org/licenses/by/4.0/"
# Fixed .1 candidates only. Role and NCT are study-design context, not
# identity or version facts verified by the provider metadata decoder.
NEO_CHECKRAY_CONTEXT = ("NCT03875573", "protocol", "primary results")
NEO_CHECKRAY_FIXTURES = (
    ("PMC8343924","34362344","10.1186/s12885-021-08601-1"),
    ("PMC13375581","42350643","10.1038/s41591-026-04453-z"),
)
FIXTURES=(("PMC10897541","38280376","10.1016/j.xcrm.2024.101393"),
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

class InvalidMetadata(ValueError):
    pass

def distinct_fields(pairs):
    out={}
    for key,value in pairs:
        if key in out:
            raise InvalidMetadata("duplicate_key")
        out[key]=value
    return out

def decode(row,mime,raw):
    if not (mime in {"application/json","application/octet-stream","binary/octet-stream"}
            or re.fullmatch(r"application/[a-z0-9._-]+\+json",mime)):
        raise InvalidMetadata("unexpected_content_type")
    if len(raw)>65536:
        raise InvalidMetadata("too_large")
    try:
        data=json.loads(raw.decode("utf-8"),object_pairs_hook=distinct_fields,
                        parse_constant=lambda _: (_ for _ in ()).throw(InvalidMetadata("invalid_json")))
    except (UnicodeError,json.JSONDecodeError,RecursionError) as err:
        raise InvalidMetadata("invalid_json") from err
    if not isinstance(data,dict) or not {"pmcid","version","pmid","doi"}.issubset(data):
        raise InvalidMetadata("invalid_schema")
    out=evaluate(row,raw)
    if not out["identity_matches"]:
        raise InvalidMetadata("wrong_identity")
    return out

def test_transport():
    row=FIXTURES[0]
    pmc,pmid,doi=row
    data=dict(pmcid=pmc,pmid=pmid,doi=doi,version=1)
    raw=json.dumps(data).encode()
    for media in ("application/json","application/octet-stream","binary/octet-stream","application/vnd.pmc+json"):
        assert decode(row,media,raw)["identity_matches"]
    scenarios=[
      ("text/html",b"<html>","unexpected_content_type"),
      ("application/octet-stream",b"<html>","invalid_json"),
      ("binary/octet-stream",b"<html>","invalid_json"),
      ("binary/octet-stream",b"\xff","invalid_json"),
      ("binary/octet-stream",b"{}","invalid_schema"),
      ("application/json",b"{","invalid_json"),
      ("application/json",b" " * 65537,"too_large"),
      ("application/json",b"{}","invalid_schema"),
      ("application/json",b'{"version":1,"version":2}',"duplicate_key"),
      ("application/json",json.dumps(dict(data,version=2)).encode(),"wrong_identity"),
      ("application/json",b'{"version":NaN}',"invalid_json"),
    ]
    for media,body,error in scenarios:
        try:
            decode(row,media,body)
        except InvalidMetadata as exc:
            assert str(exc)==error
        else:
            raise AssertionError(error)
    print("synthetic transport: 4 accepted types, 11 fail-closed cases")

def main():
    test()
    test_transport()
    if sys.argv[1:]!=["--live"]:
        return
    opener=build_opener(NoRedirect())
    for row in FIXTURES:
        info=dict(pmcid=row[0],requested_version=1)
        try:
            request=Request(f"https://{HOST}/metadata/{row[0]}.1.json",headers={
                "Accept":"application/json, application/octet-stream, binary/octet-stream"})
            with opener.open(request,timeout=12) as res:
                mime=res.headers.get_content_type().lower()
                info.update(http=res.status, mime=mime if re.fullmatch(
                    r"[a-z0-9._+-]{1,70}/[a-z0-9._+-]{1,70}",mime) else "unrecognized")
                raw=res.read(65537)
            info["bytes_read_capped"]=len(raw)
            info.update(decode(row,mime,raw),result="valid_metadata")
        except HTTPError as err:
            info.update(http=err.code,result="http_error_no_redirect")
        except TimeoutError:
            info.update(result="timeout")
        except URLError as err:
            info.update(result="timeout" if isinstance(err.reason,TimeoutError) else "network_error")
        except InvalidMetadata as err:
            info.update(result=str(err))
        except OSError:
            info.update(result="read_error")
        print(json.dumps(info,sort_keys=True))

if __name__=="__main__":
    main()
