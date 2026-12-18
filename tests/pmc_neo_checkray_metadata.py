"""Bounded public PMC metadata preflight. No article assets are requested."""
import json
import re
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit
from urllib.request import build_opener, Request
from pmc_cloud_metadata_preflight import (HOST, NoRedirect, NEO_CHECKRAY_FIXTURES,
                                          InvalidMetadata, decode, asset, test, test_transport)


def safe_asset(data, key, prefix, extension):
    if asset(data, key, prefix, extension) != 'declared_md5':
        return None
    url = urlsplit(data[key])
    if not re.fullmatch(r"/PMC\d+\.1/[A-Za-z0-9._-]+", url.path):
        return None
    return {"path": url.path, "md5": parse_qs(url.query)["md5"][0].lower()}


def flag(value):
    if type(value) is bool:
        return 'yes' if value else 'no'
    return value.lower() if isinstance(value, str) and value.lower() in {'yes', 'no'} else 'unknown'


def main(fixtures=NEO_CHECKRAY_FIXTURES):
    test()
    test_transport()
    assert safe_asset({"pdf_url": "s3://pmc-oa-opendata/PMC1.1/a.pdf?md5=" + "a"*32}, "pdf_url", "PMC1.1", ".pdf") == {"path": "/PMC1.1/a.pdf", "md5": "a"*32}
    opener = build_opener(NoRedirect())
    for row in fixtures:
        pmc = row[0]
        metadata_path = f"/metadata/{pmc}.1.json"
        status = {"pmcid": pmc, "candidate_version": 1, "metadata_path": metadata_path}
        try:
            request = Request(f"https://{HOST}{metadata_path}", headers={
                "Accept": "application/json, application/octet-stream, binary/octet-stream"})
            with opener.open(request,timeout=12) as res:
                mime = res.headers.get_content_type().lower()
                status.update(http=res.status, mime=mime if re.fullmatch(r"[a-z0-9._+-]{1,70}/[a-z0-9._+-]{1,70}", mime) else "unrecognized")
                raw = res.read(65537)
            status["bytes_read_capped"] = len(raw)
            status.update(decode(row, mime, raw), result="valid_metadata")
            data = json.loads(raw)
            for outkey, sourcekey in (("open_access", "is_pmc_openaccess"), ("manuscript", "is_manuscript"), ("retracted", "is_retracted")):
                status[outkey] = flag(data.get(sourcekey))
            if status["cc_by_code"] and status["open_access"] == "yes" and status["manuscript"] == status["retracted"] == "no":
                for outkey, sourcekey, ext in (("jats_pin", "xml_url", ".xml"), ("pdf_pin", "pdf_url", ".pdf")):
                    status[outkey] = safe_asset(data, sourcekey, pmc+".1", ext)
        except HTTPError as exc:
            status.update(http=exc.code, result="http_error_no_redirect")
        except TimeoutError:
            status.update(result="timeout")
        except URLError as exc:
            status.update(result="timeout" if isinstance(exc.reason, TimeoutError) else "network_error")
        except InvalidMetadata as exc:
            status.update(result=str(exc))
        except OSError:
            status.update(result="read_error")
        print(json.dumps(status, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
